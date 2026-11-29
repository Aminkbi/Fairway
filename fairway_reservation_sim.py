"""Deterministic decision replay for one-shot first-chunk reservations."""

from __future__ import annotations

import argparse
from collections import Counter, OrderedDict, deque
from dataclasses import asdict, dataclass, replace
import hashlib
import json
from math import ceil
from pathlib import Path
import platform

from fairway_lab import TRACE_SHA256, Admission, Prompt, admission_order, reserve_first_chunk, verified_trace
from fairway_paired_gpu import atomic_bytes, input_digest
from fairway_trace_gpu import Request, read_windows


BASELINE = "baseline"
FOUR_BYPASS = "four_bypass"
FEASIBILITY = "feasibility"
BLOCK_TOKENS = 16
ROOT = Path(__file__).resolve().parent


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Config:
    budget: int = 512
    step_ms: float = 368
    max_running: int = 16
    kv_blocks: int = 16_384
    weight: int = 4
    guard_after: int = 4
    reserve_tokens: int = 64
    feasibility_after: int = 1


class KVCache:
    """Model ref-counted full-attention KV blocks and FIFO eviction of free blocks."""

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.next_block = 0
        self.refs: Counter[int] = Counter()
        self.free_cached: OrderedDict[int, None] = OrderedDict()
        self.by_prefix: dict[int, dict[int, None]] = {}
        self.prefix_by_block: dict[int, int] = {}

    @property
    def free(self) -> int:
        return self.capacity - len(self.refs)

    def cached(self, prompt: Prompt) -> tuple[int, ...]:
        blocks = []
        for prefix in prompt.prefix_blocks[:(prompt.tokens - 1) // BLOCK_TOKENS]:
            if prefix not in self.by_prefix:
                break
            blocks.append(next(iter(self.by_prefix[prefix])))
        return tuple(blocks)

    def first_grant(self, work: int, cached: tuple[int, ...], budget: int, slots: int) -> tuple[int, int]:
        grant = min(work, budget)
        needed = ceil(grant / BLOCK_TOKENS) + sum(block not in self.refs for block in cached)
        return (grant if slots > 0 and needed <= self.free else 0), needed

    def allocate(self, prompt: Prompt, blocks: tuple[int, ...], computed: int,
                 chunk: int) -> tuple[int, ...]:
        """Allocate physical blocks and index the full blocks produced by a chunk."""
        extra = ceil((computed + chunk) / BLOCK_TOKENS) - len(blocks)
        if extra > self.free:
            raise RuntimeError("Simulator does not replay KV preemption")
        new = []
        for _ in range(extra):
            if len(self.refs) + len(self.free_cached) == self.capacity:
                evicted, _ = self.free_cached.popitem(last=False)
                prefix = self.prefix_by_block.pop(evicted)
                del self.by_prefix[prefix][evicted]
                if not self.by_prefix[prefix]:
                    del self.by_prefix[prefix]
            block = self.next_block
            self.next_block += 1
            self.refs[block] += 1
            new.append(block)
        blocks += tuple(new)
        # Native allocation indexes new full blocks immediately during the scheduling step.
        for index in range(computed // BLOCK_TOKENS, (computed + chunk) // BLOCK_TOKENS):
            block = blocks[index]
            prefix = prompt.prefix_blocks[index]
            self.prefix_by_block[block] = prefix
            self.by_prefix.setdefault(prefix, {})[block] = None
        return blocks

    def pin(self, blocks: tuple[int, ...]) -> None:
        for block in blocks:
            self.free_cached.pop(block, None)
            self.refs[block] += 1

    def release(self, blocks: tuple[int, ...]) -> None:
        for block in reversed(blocks):
            self.refs[block] -= 1
            if not self.refs[block]:
                del self.refs[block]
                if block in self.prefix_by_block:
                    self.free_cached[block] = None

    def state(self) -> tuple:
        return (self.next_block, sorted(self.refs.items()), list(self.free_cached),
                sorted(self.prefix_by_block.items()), sorted((p, list(b)) for p, b in self.by_prefix.items()))


@dataclass(frozen=True)
class Active:
    prompt: Prompt
    blocks: tuple[int, ...]
    computed: int
    start_ms: float
    first_step: int
    cached_tokens: int
    reserved: bool


def replay(prompts: list[Prompt], warmup: list[Prompt], config: Config, *,
           policy: str = BASELINE, observe: bool = True,
           intervention: tuple[int, str] | None = None) -> dict:
    cache = KVCache(config.kv_blocks)
    if warmup:
        # Warmup has isolated clock and counters, all prompts ready at its first FCFS step.
        schedule([replace(prompt, arrival_ms=0) for prompt in warmup], cache, config, "fcfs", False, None)
    warmup_hash = digest(cache.state())
    result = schedule(prompts, cache, config, policy, observe, intervention)
    result["warmup_hash"] = warmup_hash
    return result


def schedule(prompts: list[Prompt], cache: KVCache, config: Config, policy: str, observe: bool,
             intervention: tuple[int, str] | None) -> dict:
    arrivals = deque(sorted(prompts, key=lambda prompt: (prompt.arrival_ms, prompt.request_id)))
    waiting: dict[str, Prompt] = {}
    running: list[Active] = []
    bypasses: Counter[str] = Counter()
    requests, decisions, history = [], [], []
    now = 0.0
    while arrivals or waiting or running:
        if not waiting and not running:
            now = max(now, arrivals[0].arrival_ms)
        step = len(history)
        while arrivals and arrivals[0].arrival_ms <= now + 1e-8:
            prompt = arrivals.popleft()
            waiting[prompt.request_id] = prompt

        budget = config.budget
        allocations: list[tuple[str, int]] = []
        for index, request in enumerate(running):
            if not budget:
                break
            work = min(budget, request.prompt.tokens - request.computed)
            blocks = cache.allocate(request.prompt, request.blocks, request.computed, work)
            running[index] = replace(request, blocks=blocks, computed=request.computed + work)
            allocations.append((request.prompt.request_id, work))
            budget -= work

        residual = budget
        slots = config.max_running - len(running)
        pre = None
        if policy != "fcfs":
            pre = digest((now, list(waiting), [(r.prompt.request_id, r.computed, r.blocks) for r in running],
                          sorted(bypasses.items()), cache.state(), allocations, residual, slots))
        decision = None
        reserved_id = None
        admitted = []
        if waiting:
            head_id = next(iter(waiting))
            candidates = []
            prefixes = {}
            for prompt in waiting.values():
                cached = prefixes[prompt.request_id] = cache.cached(prompt)
                tokens = len(cached) * BLOCK_TOKENS
                candidates.append(Admission(prompt.request_id, prompt.arrival_ms / 1000, tokens,
                                            prompt.tokens - tokens, max(1, 3 * prompt.tokens / 10_000)))
            order = admission_order(candidates, "fcfs" if policy == "fcfs" else "fairway", now / 1000,
                                    weight=config.weight)
            oldest = candidates[0]
            work = oldest.work
            oversized = residual > 0 and work >= config.weight * residual
            prior = bypasses[head_id]
            first_grant = head_grant = reserve_grant = 0
            first = order[0]
            predicted = None
            guard_order, guard_cap = order, 0
            if observe or policy in (FOUR_BYPASS, FEASIBILITY) or intervention:
                if oversized and prior >= config.guard_after and slots:
                    guard_order, guard_cap = reserve_first_chunk(order, oldest, residual, config.reserve_tokens)
                first_grant, _ = cache.first_grant(first.work, prefixes[first.request_id], residual, slots)
                head_grant, needed = cache.first_grant(work, prefixes[head_id], residual, slots)
                reserve_grant, reserve_needed = cache.first_grant(work, prefixes[head_id],
                                                                  min(residual, config.reserve_tokens), slots)
                if first == oldest or not first_grant:
                    predicted = False
                elif first_grant == residual or slots == 1:
                    predicted = True
                if observe:
                    decision = dict(step=step, head_id=head_id, waiting_ids=list(waiting),
                                    default_order=[candidate.request_id for candidate in order],
                                    prior_bypasses=prior, head_uncached_tokens=work, residual_tokens=residual,
                                    available_slots=slots, free_kv_blocks=cache.free, head_native_grant=head_grant,
                                    head_feasible_tokens=reserve_grant, reserve_feasible=bool(reserve_grant),
                                    head_required_kv_blocks=needed, reserve_required_kv_blocks=reserve_needed,
                                    predicted_bypass=predicted, oversized=oversized, state_hash=pre)
            aware = bool(oversized and reserve_grant and predicted is True and prior >= config.feasibility_after)
            forced_here = intervention == (step, head_id)
            if policy == FOUR_BYPASS and guard_cap:
                order, cap = guard_order, guard_cap
                reserved_id = head_id
            elif reserve_grant and (forced_here or policy == FEASIBILITY and aware):
                order = [oldest] + [candidate for candidate in order if candidate != oldest]
                cap = config.reserve_tokens
                reserved_id = head_id

            for candidate in order:
                if not budget or len(running) == config.max_running:
                    break
                rid = candidate.request_id
                prompt = waiting[rid]
                cached = cache.cached(prompt)
                hit_tokens = len(cached) * BLOCK_TOKENS
                reserved = rid == reserved_id
                available = min(budget, cap) if reserved else budget
                chunk, _ = cache.first_grant(prompt.tokens - hit_tokens, cached, available,
                                             config.max_running - len(running))
                if not chunk:
                    break
                del waiting[rid]
                bypasses.pop(rid, None)
                cache.pin(cached)
                blocks = cache.allocate(prompt, cached, hit_tokens, chunk)
                running.append(Active(prompt, blocks, hit_tokens + chunk, now, step, hit_tokens, reserved))
                admitted.append((rid, chunk))
                allocations.append((rid, chunk))
                budget -= chunk

            bypassed = head_id in waiting and bool(admitted)
            if bypassed:
                bypasses[head_id] += 1
            if decision is not None:
                if policy == BASELINE and intervention is None:
                    if predicted is not None and predicted != bypassed:
                        raise RuntimeError("Certified default preview disagrees with simulated native admission")
                tied_candidates = {candidate.request_id for candidate in candidates[1:]
                                   if candidate.arrival == oldest.arrival}
                tied = [rid for rid, _ in admitted if rid in tied_candidates]
                later = [(rid, chunk) for rid, chunk in admitted if rid != head_id]
                decision.update(admitted=admitted, later_admissions=later,
                                same_timestamp_admissions=tied, bypassed=bypassed,
                                guard_would_act=bool(guard_cap), feasibility_would_act=aware,
                                eligible=bool(bypassed and oversized and reserve_grant),
                                activated=reserved_id is not None and head_id not in waiting,
                                reservation_requested=reserved_id is not None)
                decisions.append(decision)

        if not allocations:
            raise RuntimeError("Simulator stalled, possibly because of the configured KV capacity")
        history.append(dict(step=step, state_hash=pre, allocations=allocations, admitted=admitted))
        end = now + config.step_ms
        ongoing = []
        for request in running:
            prompt = request.prompt
            if request.computed == prompt.tokens:
                requests.append(dict(request_id=prompt.request_id, target_ms=prompt.arrival_ms,
                                     prompt_tokens=prompt.tokens, start_ms=request.start_ms - prompt.arrival_ms,
                                     ttft_ms=end - prompt.arrival_ms, first_step=request.first_step,
                                     cached_tokens=request.cached_tokens, reserved=request.reserved))
                cache.release(request.blocks)
            else:
                ongoing.append(request)
        running = ongoing
        now = end

    return dict(requests=sorted(requests, key=lambda request: request["request_id"]),
                decisions=decisions, history=history)


def window_prompts(requests: list[Request], scale: float) -> list[Prompt]:
    """Build simulator prefix identities from the same full token-ID blocks sent to vLLM."""
    prefix_ids = {}
    prompts = []
    for request in requests:
        parent = 0
        prefixes = []
        for end in range(BLOCK_TOKENS, len(request.token_ids) + 1, BLOCK_TOKENS):
            key = (parent, tuple(request.token_ids[end - BLOCK_TOKENS:end]))
            parent = prefix_ids.setdefault(key, 1 + len(prefix_ids))
            prefixes.append(parent)
        prompts.append(Prompt(request.request_id, request.offset_s * scale * 1000,
                              len(request.token_ids), tuple(prefixes)))
    return prompts


def select_decisions(decisions: list[dict], bins: list[list[int | None]]) -> list[dict]:
    selected = []
    for lower, upper in bins:
        for decision in decisions:
            count = decision["prior_bypasses"]
            if decision["eligible"] and count >= lower and (upper is None or count <= upper):
                selected.append(decision)
                break
    return selected


def verify_pair(baseline: dict, treatment: dict, candidate: dict) -> tuple[bool, str]:
    step = candidate["step"]
    target = candidate["head_id"]
    if baseline["warmup_hash"] != treatment["warmup_hash"]:
        return False, "warmup_cache_mismatch"
    left, right = baseline["history"], treatment["history"]
    if min(len(left), len(right)) <= step:
        return False, "missing_chosen_step"
    if left[:step] != right[:step] or left[step]["state_hash"] != right[step]["state_hash"]:
        return False, "history_or_decision_state_mismatch"
    if left[step]["allocations"] == right[step]["allocations"]:
        return False, "no_divergence_at_chosen_step"
    actions = [row for row in treatment["decisions"] if row["activated"]]
    if len(actions) != 1 or (actions[0]["step"], actions[0]["head_id"]) != (step, target):
        return False, "one_shot_action_mismatch"
    before, after = dict(left[step]["admitted"]), dict(right[step]["admitted"])
    if target in before or after.get(target) != candidate["head_feasible_tokens"]:
        return False, "reserved_chunk_disagrees_with_head_probe"
    return True, "matched"


def run_block(block: dict, prompts: list[Prompt], warmup_count: int, config: Config, bins: list) -> dict:
    warmup, measured = prompts[:warmup_count], prompts[warmup_count:]
    baseline = replay(measured, warmup, config)
    off = replay(measured, warmup, config, observe=False)
    checks = ("warmup_hash", "requests", "history")
    if any(baseline[key] != off[key] for key in checks):
        raise RuntimeError("Observation changed admission, chunks, or measured trajectories")
    runs = {BASELINE: baseline, "observation_off": off}
    pairs = []
    for candidate in select_decisions(baseline["decisions"], bins):
        step, target = candidate["step"], candidate["head_id"]
        name = f"one_shot_{step}"
        treatment = runs[name] = replay(measured, warmup, config, intervention=(step, target))
        matched, reason = verify_pair(baseline, treatment, candidate)
        pairs.append(dict(step=step, target_id=target, baseline_run=BASELINE, intervention_run=name,
                          matched=matched, reason=reason, prior_bypasses=candidate["prior_bypasses"],
                          guard_would_act=candidate["guard_would_act"],
                          feasibility_would_act=candidate["feasibility_would_act"]))
    for policy in (FOUR_BYPASS, FEASIBILITY):
        runs[policy] = replay(measured, warmup, config, policy=policy)
    return dict(platform="simulator", **block, runs=runs, pairs=pairs, observation_matches=True)


def archived_development(config: dict) -> tuple[list[dict], dict]:
    size_fields = ("requests_per_window", "warmup_per_policy", "length_divisor", "max_prompt_tokens",
                   "budget", "trace_sha256", "reserve_tokens", "guard_after", "max_num_seqs", "block_size")
    archive_info = {}
    conditions = set()
    for study in ("t4-paired", "t4-pilot-timing"):
        path = ROOT / "results" / study / "manifest.json"
        raw = path.read_bytes()
        manifest = json.loads(raw)
        if (not manifest["complete"] or len(manifest["completed_cases"]) !=
                len(manifest["expected_blocks"]) * len(manifest["config"]["policies"])):
            raise ValueError(f"Incomplete development measurements in {path}")
        if any(config[key] != manifest["config"][key] for key in size_fields):
            raise ValueError(f"Development input settings differ from {path}")
        conditions.update((block["offset"], block["time_scale"]) for block in manifest["expected_blocks"])
        archive_info[study] = dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),
                                   input_sha256=manifest["input_sha256"],
                                   completed_cases=len(manifest["completed_cases"]))
    configured = [(row["offset"], rate) for row in config["development_windows"] for rate in row["time_scales"]]
    if set(configured) != conditions:
        raise ValueError("Development windows and timescales disagree with the archived experiments")
    return [dict(block=i, cohort="development", offset=offset, time_scale=rate, repeat=1)
            for i, (offset, rate) in enumerate(configured, 1)], archive_info


def save_json(path: Path, value: dict) -> str:
    data = (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    if path.exists() and path.read_bytes() != data:
        raise ValueError(f"Refusing to replace different measurements in {path}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_bytes(path, data)
    return hashlib.sha256(data).hexdigest()


def run_study(config_path: Path, trace: Path, out: Path, development: bool) -> None:
    raw = config_path.read_bytes()
    config = json.loads(raw)
    sim = config["simulator"]
    if config["block_size"] != BLOCK_TOKENS or config["trace_sha256"] != TRACE_SHA256 or sim["repeats"] != 1:
        raise ValueError("This simulator requires the locked block size, trace and deterministic repeat count")
    model = Config(budget=config["budget"], step_ms=sim["step_ms"], max_running=config["max_num_seqs"],
                   kv_blocks=sim["cache_blocks"], weight=config["weight"], guard_after=config["guard_after"],
                   reserve_tokens=config["reserve_tokens"])
    dev_blocks, archive_info = archived_development(config)
    if development:
        blocks = dev_blocks
    else:
        blocks = [row for row in config["gpu_blocks"] if row["repeat"] == 1]
        if {(row["offset"], row["cohort"], row["time_scale"]) for row in blocks} != {
                (row["offset"], row["cohort"], scale) for row in config["holdout_windows"]
                for scale in config["time_scales"]}:
            raise ValueError("Holdout windows disagree with the paired block plan")
    offsets = tuple(dict.fromkeys(block["offset"] for block in blocks))
    windows = read_windows(verified_trace(trace), offsets, config["requests_per_window"],
                           config["warmup_per_policy"], config["length_divisor"], config["max_prompt_tokens"])
    input_sha = {str(offset): input_digest(requests) for offset, requests in windows.items()}
    if development and any(input_sha[offset] != sha for info in archive_info.values()
                           for offset, sha in info["input_sha256"].items()):
        raise ValueError("A development window does not reproduce the archived trace input hash")
    output_sha = {}
    for block in blocks:
        offset, scale, repeat = (block[key] for key in ("offset", "time_scale", "repeat"))
        name = f"{offset}-{scale:g}-r{repeat}"
        data = run_block(block, window_prompts(windows[offset], scale), config["warmup_per_policy"],
                         model, config["one_shot_prior_bypass_bins"])
        output_sha[name] = save_json(out / "cases" / name / "block.json", data)
        baseline = data["runs"][BASELINE]["decisions"]
        print(f"{name} {block['cohort']} decisions={len(baseline)} eligible={sum(r['eligible'] for r in baseline)} "
              f"pairs={len(data['pairs'])} matched={sum(p['matched'] for p in data['pairs'])}", flush=True)

    source = (Path(__file__).name, "fairway_lab.py", "fairway_trace_gpu.py", "fairway_paired_gpu.py")
    save_json(out / "manifest.json", dict(
        platform="simulator", python=platform.python_version(), protocol=config["protocol"],
        development=development, config_sha256=hashlib.sha256(raw).hexdigest(), config=config,
        simulator=asdict(model), saved_development=archive_info, input_sha256=input_sha,
        source_sha256={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in source},
        output_sha256=output_sha, blocks=blocks,
    ))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "fairway_feasibility_config.json")
    parser.add_argument("--trace", type=Path, default=ROOT / "toolagent_trace.jsonl")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    run_study(args.config, args.trace, args.out, args.development)


if __name__ == "__main__":
    main()
