"""Deterministic, prefill-only replay for a study of Fairway admission delays."""

from __future__ import annotations

import argparse
from collections import OrderedDict, deque
from dataclasses import asdict, dataclass
import csv
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import median
from urllib.request import urlopen

TRACE_COMMIT = "3cca71daccf2a7afb8fe3f0295358f70e3a69fdb"
TRACE_URL = (
    f"https://raw.githubusercontent.com/kvcache-ai/Mooncake/{TRACE_COMMIT}"
    "/FAST25-release/traces/toolagent_trace.jsonl"
)
TRACE_SHA256 = "48a2db1a13d3bc05e6330140c64f604ba366df20d3c9e128b5c35a01c1fa5f71"
POLICIES = ("fcfs", "lpm", "k-lpm-4", "k-lpm-8", "fairway", "fairway-guard")
DEFAULT_WEIGHT = 4


@dataclass(frozen=True, slots=True)
class Admission:
    request_id: str
    arrival: float
    cached: int
    work: int
    patience: float

    def score(self, now: float) -> float:
        return self.cached / self.work + max(0, now - self.arrival) / self.patience


def admission_order(queue: list[Admission], policy: str, now: float,
                    admitted_count: int = 0, weight: int = DEFAULT_WEIGHT) -> list[Admission]:
    """Return the full admission order. Fast-lane ties go to the oldest request."""
    if len(queue) < 2:
        return queue.copy()
    fair = sorted(queue, key=lambda request: request.arrival)
    if policy == "fcfs":
        return fair
    if policy in ("lpm", "k-lpm-4", "k-lpm-8"):
        fast = sorted(fair, key=lambda request: -request.cached)
        if policy == "lpm":
            return fast
        k = int(policy[-1])
        placed = set()
        fast_lane = iter(fast)
        fair_lane = iter(fair)
        order = []
        for index in range(len(queue)):
            lane = fair_lane if (admitted_count + index + 1) % k == 0 else fast_lane
            request = next(request for request in lane if request.request_id not in placed)
            order.append(request)
            placed.add(request.request_id)
        return order
    if policy not in ("fairway", "fairway-guard"):
        raise ValueError(f"Unknown policy {policy!r}")

    fast = sorted(fair, key=lambda request: -request.score(now))
    fast_charge = weight * fast[0].work
    fair_charge = fair[0].work
    fast_lane = iter(fast)
    fair_lane = iter(fair)
    placed = set()
    order = []
    for _ in queue:
        if fast_charge <= fair_charge:
            request = next(request for request in fast_lane if request.request_id not in placed)
            fast_charge += weight * request.work
        else:
            request = next(request for request in fair_lane if request.request_id not in placed)
            fair_charge += request.work
        order.append(request)
        placed.add(request.request_id)
    return order


def reserve_first_chunk(order: list[Admission], oldest: Admission, budget: int,
                        reserve: int) -> tuple[list[Admission], int]:
    """Move the oldest just far enough forward to reserve a first chunk."""
    grant = min(budget, reserve, oldest.work)
    oldest_index = order.index(oldest)
    if grant <= 0 or sum(r.work for r in order[:oldest_index]) <= budget - grant:
        return order, 0
    spend = 0
    for position, request in enumerate(order[:oldest_index]):
        spend += request.work
        if spend > budget - grant:
            return order[:position] + [oldest] + order[position:oldest_index] + order[oldest_index+1:], grant
    raise AssertionError("A reservation should displace at least one earlier pick")


@dataclass(frozen=True, slots=True)
class Prompt:
    request_id: str
    arrival_ms: float
    tokens: int
    prefix_blocks: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Observation:
    request_id: str
    arrival_ms: float
    prompt_tokens: int
    cached_at_start: int
    head_bypasses: int
    first_step: int
    start_wait_ms: float
    ttft_ms: float
    guarded: bool


class PrefixCache:
    """LRU of reusable completed-prefill blocks; active KV is abstracted."""

    def __init__(self, capacity_blocks: int, block_tokens: int):
        self.capacity = capacity_blocks
        self.block_tokens = block_tokens
        self.blocks: OrderedDict[int, None] = OrderedDict()

    def hits(self, prompt: Prompt) -> int:
        count = 0
        for block in prompt.prefix_blocks:
            if block not in self.blocks:
                break
            count += 1
        return count * self.block_tokens

    def touch(self, blocks: tuple[int, ...]) -> None:
        for block in blocks:
            if block in self.blocks:
                self.blocks.move_to_end(block)

    def complete(self, prompt: Prompt) -> None:
        for block in prompt.prefix_blocks:
            self.blocks[block] = None
            self.blocks.move_to_end(block)
            if len(self.blocks) > self.capacity:
                self.blocks.popitem(last=False)


@dataclass(slots=True)
class Active:
    prompt: Prompt
    remaining: int
    cached: int
    first_step: int
    start_ms: float
    bypasses: int
    guarded: bool


@dataclass(frozen=True, slots=True)
class Config:
    budget: int = 2048
    step_ms: float = 100
    block_tokens: int = 512
    cache_blocks: int = 512
    patience_tokens_per_second: float = 10_000
    weight: int = DEFAULT_WEIGHT
    guard_after: int = 4
    reserve_tokens: int = 256

    def __post_init__(self):
        if min(self.budget, self.step_ms, self.block_tokens, self.patience_tokens_per_second,
               self.weight, self.reserve_tokens) <= 0 or min(self.cache_blocks, self.guard_after) < 0:
            raise ValueError("Budget, timing, block size, weight and reserve must be positive")


def simulate(prompts: list[Prompt], policy: str, config: Config = Config(),
             warm_prefix: tuple[int, ...] = ()) -> list[Observation]:
    """Keep running chunks first, then fill the remaining budget in admission order."""
    if policy not in POLICIES:
        raise ValueError(f"Unknown policy {policy!r}")
    if len({r.request_id for r in prompts}) != len(prompts):
        raise ValueError("Request IDs must be unique")
    if any(r.tokens < 1 or len(r.prefix_blocks) * config.block_tokens >= r.tokens for r in prompts):
        raise ValueError("Each prompt must retain at least one uncached token")

    arrivals = deque(sorted(prompts, key=lambda request: request.arrival_ms))
    cache = PrefixCache(config.cache_blocks, config.block_tokens)
    if warm_prefix:
        cache.complete(Prompt("warmup", 0, len(warm_prefix) * config.block_tokens + 1, warm_prefix))

    waiting: dict[str, Prompt] = {}
    bypass_counts: dict[str, int] = {}
    running: list[Active] = []
    observations = []
    admitted_count = 0
    step = 0
    while arrivals or waiting or running:
        if not waiting and not running:
            step = max(step, ceil(arrivals[0].arrival_ms / config.step_ms))
        now = step * config.step_ms
        while arrivals and arrivals[0].arrival_ms <= now + 1e-8:
            prompt = arrivals.popleft()
            waiting[prompt.request_id] = prompt

        budget = config.budget
        for request in running:
            consumed = min(budget, request.remaining)
            request.remaining -= consumed
            budget -= consumed

        if budget and waiting:
            oldest_id = next(iter(waiting))
            candidates = []
            for prompt in waiting.values():
                cached = cache.hits(prompt)
                patience = max(1.0, 3 * prompt.tokens / config.patience_tokens_per_second)
                candidates.append(Admission(prompt.request_id, prompt.arrival_ms / 1000,
                                            cached, prompt.tokens - cached, patience))
            order = admission_order(candidates, policy, now / 1000, admitted_count, config.weight)
            oldest = candidates[0]
            reserved = 0
            if (policy == "fairway-guard" and oldest.work >= config.weight * budget
                    and bypass_counts.get(oldest_id, 0) >= config.guard_after):
                order, reserved = reserve_first_chunk(order, oldest, budget, config.reserve_tokens)

            for candidate in order:
                if not budget:
                    break
                prompt = waiting.pop(candidate.request_id)
                guarded = bool(reserved and candidate.request_id == oldest_id)
                n_tokens = min(budget, candidate.work, reserved if guarded else budget)
                running.append(Active(prompt, candidate.work - n_tokens, candidate.cached, step, now,
                                      bypass_counts.pop(candidate.request_id, 0), guarded))
                cache.touch(prompt.prefix_blocks[:candidate.cached // config.block_tokens])
                budget -= n_tokens
                admitted_count += 1

            if oldest_id in waiting:
                bypass_counts[oldest_id] = bypass_counts.get(oldest_id, 0) + 1

        still_running = []
        for request in running:
            if request.remaining:
                still_running.append(request)
                continue
            prompt = request.prompt
            observations.append(Observation(
                prompt.request_id, prompt.arrival_ms, prompt.tokens, request.cached, request.bypasses,
                request.first_step, max(0, request.start_ms - prompt.arrival_ms),
                (step + 1) * config.step_ms - prompt.arrival_ms, request.guarded,
            ))
            cache.complete(prompt)
        running = still_running
        step += 1

    return observations


def flood_workload(steps: int = 40, step_ms: float = 100, cold_tokens: int = 10_240
                   ) -> tuple[list[Prompt], tuple[int, ...]]:
    warm_prefix = tuple(range(1, 17))
    prompts = [Prompt("cold", 0, cold_tokens)]
    prompts.extend(Prompt(f"hit-{tick}-{index}", tick * step_ms, 8_448, warm_prefix)
                   for tick in range(steps) for index in range(8))
    return prompts, warm_prefix


def self_check() -> list[dict]:
    # Fairway Algorithm 1 and Figure 6, using the paper's 2,048-token budget.
    cold = Admission("M", -1, 0, 6_000, 4)
    hits = [Admission(f"H{i}", 0, 8_192, 300, 1) for i in range(1, 7)]
    order = admission_order([cold, *hits], "fairway", 0)
    assert [r.request_id for r in order] == ["H1", "H2", "H3", "H4", "H5", "M", "H6"]
    assert 2_048 - sum(r.work for r in order[:5]) == 548
    prompts, prefix = flood_workload()
    results = []
    for policy in POLICIES:
        observations = simulate(prompts, policy, warm_prefix=prefix)
        assert len(observations) == len(prompts)
        miss = next(r for r in observations if r.request_id == "cold")
        assert all(r.ttft_ms > r.start_wait_ms >= 0 for r in observations)
        results.append(dict(policy=policy, first_step=miss.first_step,
                            start_wait_ms=miss.start_wait_ms, head_bypasses=miss.head_bypasses,
                            guarded=miss.guarded))
    by_policy = {r["policy"]: r for r in results}
    assert by_policy["fairway"]["head_bypasses"] == 40
    assert by_policy["k-lpm-8"]["first_step"] == by_policy["fcfs"]["first_step"] == 0
    assert by_policy["fairway-guard"]["first_step"] == 4 and by_policy["fairway-guard"]["guarded"]
    short, prefix = flood_workload(cold_tokens=6144)
    assert next(r for r in simulate(short, "fairway", warm_prefix=prefix) if r.request_id == "cold").first_step == 0
    return results


def verified_trace(path: Path) -> bytes:
    if path.exists():
        content = path.read_bytes()
    else:
        with urlopen(TRACE_URL, timeout=45) as response:
            content = response.read()
    if hashlib.sha256(content).hexdigest() != TRACE_SHA256:
        raise ValueError(f"{path} does not match the pinned Mooncake tool-agent trace")
    if not path.exists():
        path.write_bytes(content)
    return content


def trace_prompts(content: bytes, offset: int, limit: int, length_divisor: int,
                  offered_load: float, config: Config) -> tuple[list[Prompt], float]:
    rows = [json.loads(line) for line in content.splitlines()]
    rows.sort(key=lambda row: row["timestamp"])
    selected = rows[offset:offset+limit]
    if len(selected) < 2 or selected[0]["timestamp"] == selected[-1]["timestamp"]:
        raise ValueError("Choose a trace slice with at least two distinct arrival times")
    if config.block_tokens * length_divisor != 512:
        raise ValueError("The trace encodes 512-token blocks before length scaling")
    lengths = [max(1, row["input_length"] // length_divisor) for row in selected]
    start = selected[0]["timestamp"]
    span = selected[-1]["timestamp"] - start
    stretch = sum(lengths) / span / (config.budget / config.step_ms * offered_load)
    prefix_ids: dict[tuple[int, int], int] = {}
    prompts = []
    for seq, (row, length) in enumerate(zip(selected, lengths, strict=True), offset):
        parent = 0
        prefix = []
        for raw_id in row["hash_ids"][:(length - 1) // config.block_tokens]:
            edge = (parent, raw_id)
            if edge not in prefix_ids:
                prefix_ids[edge] = len(prefix_ids) + 1
            parent = prefix_ids[edge]
            prefix.append(parent)
        prompts.append(Prompt(str(seq), (row["timestamp"] - start) * stretch, length, tuple(prefix)))
    return prompts, stretch


def p99(values: list[float]) -> float | None:
    return sorted(values)[ceil(0.99 * len(values)) - 1] if values else None


def summarize(observations: list[Observation], threshold: int, config: Config) -> dict:
    long = [r for r in observations if r.prompt_tokens >= threshold]
    short = [r for r in observations if r.prompt_tokens < threshold]
    long_cold = [r for r in long if r.cached_at_start == 0]
    heavy = [r for r in long if r.prompt_tokens - r.cached_at_start >= threshold]
    origin = min(r.arrival_ms for r in observations)
    span = max(r.arrival_ms + r.ttft_ms for r in observations) - origin
    return dict(
        requests=len(observations), long_requests=len(long), long_cold_at_admission=len(long_cold),
        heavy_at_admission=len(heavy),
        ttft_p50_ms=median(r.ttft_ms for r in observations),
        ttft_p99_ms=p99([r.ttft_ms for r in observations]),
        short_ttft_p50_ms=median(r.ttft_ms for r in short) if short else None,
        long_start_p99_ms=p99([r.start_wait_ms for r in long]),
        long_start_max_ms=max((r.start_wait_ms for r in long), default=None),
        long_cold_head_bypasses=sum(r.head_bypasses for r in long_cold),
        heavy_head_bypasses=sum(r.head_bypasses for r in heavy),
        max_head_bypasses=max(r.head_bypasses for r in observations),
        requests_bypassed_as_oldest=sum(r.head_bypasses > 0 for r in observations),
        guard_starts=sum(r.guarded for r in observations),
        prefix_reuse_fraction=sum(r.cached_at_start for r in observations) / sum(r.prompt_tokens for r in observations),
        replay_requests_per_second=1000 * len(observations) / span,
        simulated_step_ms=config.step_ms,
    )


def write_csv(path: Path, rows) -> None:
    records = iter(rows)
    first = next(records)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(first))
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(records)


def run_trace(path: Path, out: Path, *, offset: int = 0, limit: int = 4000, warmup: int = 128,
              length_divisor: int = 1, loads: tuple[float, ...] = (0.9, 1.3),
              config: Config | None = None, policies: tuple[str, ...] = POLICIES) -> list[dict]:
    if length_divisor < 1 or 512 % length_divisor or offset < 0 or not 0 <= warmup < limit:
        raise ValueError("Check the offset, warmup and length divisor")
    if not loads or min(loads) <= 0 or not policies or set(policies) - set(POLICIES):
        raise ValueError("Specify positive offered loads and supported policies")
    config = config or Config(block_tokens=512 // length_divisor)
    # Evaluate the same cohort across weights, independent of the guard's size threshold.
    long_threshold = DEFAULT_WEIGHT * config.budget
    content = verified_trace(path)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for offered_load in loads:
        prompts, stretch = trace_prompts(content, offset, limit, length_divisor, offered_load, config)
        if len(prompts) <= warmup:
            raise ValueError("Warmup covers the entire selected slice")
        measured = {p.request_id for p in prompts[warmup:]}
        for policy in policies:
            observations = [r for r in simulate(prompts, policy, config) if r.request_id in measured]
            rows.append(dict(policy=policy, weight=config.weight, offered_raw_load=offered_load,
                             arrival_stretch=stretch, **summarize(observations, long_threshold, config)))
            write_csv(out / f"requests-{offered_load:g}-{policy}.csv", (asdict(r) for r in observations))
    write_csv(out / "summary.csv", rows)
    (out / "manifest.json").write_text(json.dumps(dict(
        trace=TRACE_URL, trace_sha256=TRACE_SHA256, offset=offset, limit=limit, warmup=warmup,
        length_divisor=length_divisor, config=asdict(config), long_threshold=long_threshold,
        loads=loads, policies=policies,
    ), indent=2) + "\n", encoding="utf-8")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("self-check", help="Check Figure 6, the synthetic bypass and control policies")
    replay = commands.add_parser("trace", help="Run all policies on a pinned public Mooncake slice")
    replay.add_argument("--trace", type=Path, default=Path("toolagent_trace.jsonl"))
    replay.add_argument("--out", type=Path, default=Path("results/mooncake"))
    replay.add_argument("--offset", type=int, default=0)
    replay.add_argument("--limit", type=int, default=4000)
    replay.add_argument("--warmup", type=int, default=128)
    replay.add_argument("--length-divisor", type=int, default=1)
    replay.add_argument("--load", type=float, nargs="+", default=(0.9, 1.3))
    replay.add_argument("--budget", type=int, default=2048)
    replay.add_argument("--weight", type=int, default=DEFAULT_WEIGHT, help="Fairway fast-lane work multiplier")
    replay.add_argument("--step-ms", type=float, default=100)
    replay.add_argument("--cache-blocks", type=int, default=512)
    replay.add_argument("--guard-after", type=int, default=4)
    replay.add_argument("--reserve", type=int, default=256)
    replay.add_argument("--policy", nargs="+", choices=POLICIES, default=POLICIES)
    args = parser.parse_args()
    if args.command == "self-check":
        print(json.dumps(self_check(), indent=2))
        return
    if args.length_divisor < 1 or 512 % args.length_divisor:
        parser.error("--length-divisor must divide 512")
    run_trace(args.trace, args.out, offset=args.offset, limit=args.limit, warmup=args.warmup,
              length_divisor=args.length_divisor, loads=tuple(args.load), policies=tuple(args.policy),
              config=Config(budget=args.budget, step_ms=args.step_ms, block_tokens=512 // args.length_divisor,
                            cache_blocks=args.cache_blocks, weight=args.weight,
                            guard_after=args.guard_after, reserve_tokens=args.reserve))
    print(args.out / "summary.csv")


if __name__ == "__main__":
    main()
