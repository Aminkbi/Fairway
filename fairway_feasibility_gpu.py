"""Run prefix-matched first-chunk interventions and policy replays on a free T4."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter, sleep, time
from zipfile import ZIP_DEFLATED, ZipFile

from fairway_lab import TRACE_SHA256, TRACE_URL, verified_trace
from fairway_paired_gpu import atomic_bytes, digest, input_digest, json_bytes, require_t4, runtime_info
from fairway_trace_gpu import Request, read_windows

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "fairway_feasibility_config.json"
CONFIG_SHA256 = "89b25f2a0ac52646265a4e043093e933afda5918703cdf24db7b2815dc0ab273"
SOURCES = ("fairway_lab.py", "fairway_gpu.py", "fairway_trace_gpu.py", "fairway_paired_gpu.py",
           "fairway_admission_probe.py", "fairway_feasibility_gpu.py")
POLICIES = {"fairway": "fairway", "four_bypass": "fairway-guard", "feasibility": "fairway-feasible"}


@dataclass
class ReplayClock:
    ingress: dict[int, dict]
    fixed_through: int
    origin_wall: int

    def prefix_event(self, step: int) -> dict | None:
        if step > self.fixed_through:
            return None
        return self.ingress[step]


def config_plan(config: dict, development: bool) -> list[dict]:
    blocks = config["gpu_development"] if development else config["gpu_blocks"]
    if isinstance(blocks, dict):
        blocks = [blocks]
    return blocks


def start_engine(config: dict):
    from vllm import LLM, SamplingParams
    from fairway_admission_probe import ProbeExperiment, make_probe_scheduler

    experiment = ProbeExperiment()
    experiment.record_waiting = True
    experiment.budget = config["budget"]
    experiment.reserve_tokens = config["reserve_tokens"]
    llm = LLM(
        model=config["model"], revision=config["model_revision"], dtype=config["dtype"],
        scheduler_cls=make_probe_scheduler(experiment), skip_tokenizer_init=True, enforce_eager=True,
        enable_prefix_caching=True, enable_chunked_prefill=True,
        max_num_batched_tokens=config["budget"], block_size=config["block_size"],
        max_num_seqs=config["max_num_seqs"], max_model_len=config["max_prompt_tokens"] + 1,
        gpu_memory_utilization=config["gpu_memory_utilization"], scheduling_policy="fcfs",
        async_scheduling=False, disable_log_stats=True, attention_backend=config["attention_backend"],
    )
    return llm, SamplingParams(**config["sampling"]), experiment


def normalize_decisions(rows: list[dict], weight: int) -> list[dict]:
    normalized = []
    for row in rows:
        residual = row["residual_tokens"]
        oversize = bool(residual and row.get("head_uncached_tokens", 0) >= weight * residual)
        eligible = bool(row["bypassed"] and oversize and row["reserve_feasible"])
        normalized.append(dict(row, eligible=eligible,
                               activated=bool(row["reservation"])))
    return normalized


def replay(gpu, config: dict, meta: dict, requests: list[Request], policy: str,
           observe: bool = True, clock: ReplayClock | None = None, inject: dict | None = None,
           *, deadline: float = float("inf")) -> dict:
    from vllm.inputs import TokensPrompt

    llm, params, experiment = gpu
    engine = llm.llm_engine
    experiment.collecting = False
    if not llm.reset_prefix_cache():
        raise RuntimeError("Prefix cache failed to reset before replay")

    def submit(request: Request, arrival_wall: float) -> None:
        engine.add_request(request.request_id, TokensPrompt(prompt_token_ids=request.token_ids),
                           params, arrival_time=arrival_wall)

    timeout = config["case_timeout_seconds"]
    warmup = config["warmup_per_policy"]
    warmup_start = perf_counter()
    warmup_deadline = min(deadline, warmup_start + timeout)
    epoch = time()
    for index, request in enumerate(requests[:warmup]):
        submit(request, epoch - (warmup - index))
    while engine.has_unfinished_requests():
        if perf_counter() > warmup_deadline:
            raise TimeoutError("Native FCFS warmup exceeded the case limit")
        engine.step()

    measured = requests[warmup:]
    targets = [request.offset_s * meta["time_scale"] for request in measured]
    stable_ids = {}
    enqueue_times = {}
    output_times = {}
    ingress = []
    batch_durations = []
    experiment.begin(POLICIES[policy], config.get("weight", 4))
    experiment.record_admission_probe = observe
    experiment.stable_id = stable_ids.__getitem__
    attempted = False
    armed = False

    def intervene(row: dict) -> bool:
        nonlocal attempted, armed
        if row["step"] == inject["step"]:
            attempted = True
            armed = (row["head_id"] == inject["head_id"] and row["reserve_feasible"]
                     and cache_state(row) == cache_state(inject))
            return armed
        return False

    experiment.decision_hook = intervene if inject is not None else None
    origin_wall = clock.origin_wall if clock else int(time())
    origin = perf_counter()
    run_deadline = min(deadline, origin + timeout)
    active_clock = None

    def decision_clock(step: int) -> float:
        event = clock.prefix_event(step) if clock else None
        logical_offset = event["decision_offset_s"] if event else perf_counter() - origin
        active_clock["decision_offset_s"] = logical_offset
        return origin_wall + logical_offset

    experiment.decision_clock = decision_clock
    index = 0
    while index < len(measured) or engine.has_unfinished_requests():
        step = experiment.step
        event = clock.prefix_event(step) if clock else None
        if event:
            sleep(max(0, origin + event["enqueue_start_s"] - perf_counter()))
            end_index = index + len(event["enqueue_ids"])
            if [request.request_id for request in measured[index:end_index]] != event["enqueue_ids"]:
                raise RuntimeError("Fixed ingress does not match the offered requests")
        else:
            now = perf_counter() - origin
            end_index = index
            while end_index < len(measured) and targets[end_index] <= now:
                end_index += 1
        enqueue_start = perf_counter() - origin
        submitted = []
        while index < end_index:
            request = measured[index]
            submit(request, origin_wall + targets[index])
            if len(experiment.enqueue_events) != index + 1:
                raise RuntimeError("The measured enqueue was not synchronous")
            engine_id, enqueued_at = experiment.enqueue_events[index]
            stable_ids[engine_id] = request.request_id
            enqueue_times[request.request_id] = enqueued_at - origin
            submitted.append(request.request_id)
            index += 1
        if not engine.has_unfinished_requests():
            if event:
                raise RuntimeError("Fixed ingress expected work on an idle engine")
            if index < len(measured):
                sleep(max(0, origin + targets[index] - perf_counter()))
            continue
        launch = perf_counter() - origin
        if perf_counter() > run_deadline:
            raise TimeoutError(f"{policy} exceeded its case limit before step {step}")
        active_clock = dict(step=step, enqueue_ids=submitted, enqueue_start_s=enqueue_start, launch_s=launch,
                            decision_offset_s=event["decision_offset_s"] if event else launch)
        mark = len(experiment.waiting_steps)
        outputs = engine.step()
        ended = perf_counter() - origin
        if experiment.step != step + 1:
            raise RuntimeError("Expected one scheduler decision per step within the case limit")
        if len(experiment.waiting_steps) != mark:
            experiment.waiting_steps[-1].batch_ended_at = origin + ended
        ingress.append(active_clock)
        batch_durations.append(ended - launch)
        for output in outputs:
            if output.outputs and output.outputs[0].token_ids:
                output_times.setdefault(output.request_id, ended)
    experiment.collecting = False

    steps = {step.scheduler_step: step.dispatched_at - origin for step in experiment.waiting_steps}
    admissions = {stable_ids[event["request_id"]]: event for event in experiment.events}
    if len(admissions) != len(experiment.events) or len(admissions) != len(measured):
        raise RuntimeError("Each measured request must appear exactly once among native admissions")
    records = []
    for request, target in zip(measured, targets, strict=True):
        rid = request.request_id
        admission = admissions[rid]
        first_step = admission["scheduler_step"]
        dispatched = steps[first_step]
        finished = output_times[rid]
        if not target <= enqueue_times[rid] <= dispatched <= finished:
            raise RuntimeError(f"Invalid request timing for {rid}")
        records.append(dict(request_id=rid, prompt_tokens=len(request.token_ids),
                            raw_prompt_tokens=request.raw_tokens, clipped=request.clipped, target_s=target,
                            enqueued_s=enqueue_times[rid], first_dispatch_s=dispatched, first_token_s=finished,
                            start_ms=1000 * (dispatched - target), ttft_ms=1000 * (finished - target),
                            first_step=first_step, first_chunk_tokens=admission["first_chunk_tokens"],
                            cached_tokens=admission["cached_tokens"], reserved=admission["reserved"]))
    traces = [dict(row, ingress=event, batch_s=elapsed) for row, event, elapsed in zip(
        experiment.scheduler_trace, ingress, batch_durations, strict=True)]
    return dict(policy=policy, probe_enabled=observe, requests=records,
                decisions=normalize_decisions(experiment.admission_decisions, config.get("weight", 4)),
                scheduler_trace=traces, injection_attempted=attempted, injection_armed=armed, origin_wall=origin_wall)


def cache_state(row: dict) -> tuple:
    keys = ("head_id", "waiting_ids", "running_ids", "default_order", "residual_tokens", "free_slots",
            "free_kv_blocks", "head_uncached_tokens", "prior_bypasses", "cache_sha256")
    return tuple(row.get(key) for key in keys)


def ingress_state(row: dict) -> tuple:
    ingress = row["ingress"]
    return ingress["step"], ingress["enqueue_ids"], ingress["decision_offset_s"]


def allocation_state(row: dict) -> tuple:
    return row["allocations"], row["admitted"]


def choose_targets(decisions: list[dict]) -> list[dict]:
    selected = {}
    for row in decisions:
        if row["eligible"]:
            prior = row["prior_bypasses"]
            selected.setdefault(0 if prior == 0 else 1 if prior < 4 else 4, row)
    return [selected[key] for key in sorted(selected)]


def fixed_clock(run: dict, through: int | None = None) -> ReplayClock:
    events = {row["ingress"]["step"]: row["ingress"] for row in run["scheduler_trace"]}
    return ReplayClock(events, max(events) if through is None else through, run["origin_wall"])


def check_observation(discovery: dict, unprobed: dict) -> dict:
    lhs, rhs = discovery["scheduler_trace"], unprobed["scheduler_trace"]
    for step, (observed, ablated) in enumerate(zip(lhs, rhs)):
        matches = all(observed.get(key) == ablated.get(key) for key in
                      ("waiting_ids", "running_ids", "residual_tokens", "free_slots", "default_order"))
        if (not matches or ingress_state(observed) != ingress_state(ablated)
                or allocation_state(observed) != allocation_state(ablated)):
            return dict(matched=False, steps_checked=step, reason="scheduler allocation or order mismatch")
    if len(lhs) != len(rhs):
        return dict(matched=False, steps_checked=min(len(lhs), len(rhs)), reason="step count mismatch")
    # Validate exact no-reservation native grants for head-first decisions that succeeded.
    validations = 0
    for row in discovery["decisions"]:
        admitted = row["admitted"]
        if not (row["default_order"] and row["default_order"][0] == row["head_id"] and admitted):
            continue
        if not row["head_native_feasible"]:
            continue
        if not row.get("validated_first_allocation", False):
            return dict(matched=False, steps_checked=len(lhs), reason="head feasibility disagreed with native grant")
        validations += 1
    return dict(matched=True, steps_checked=len(lhs), native_grant_checks=validations, reason=None)


def check_pair(discovery: dict, control: dict, treatment: dict, target: dict) -> dict:
    step, target_id = target["step"], target["head_id"]
    streams = [run["scheduler_trace"] for run in (discovery, control, treatment)]
    result = dict(matched=False, steps_checked=0, first_divergence_step=None, reason=None)
    if min(map(len, streams)) <= step:
        return dict(result, reason="at least one run did not reach the intended step")
    for position in range(step + 1):
        observed, baseline, intervention = (s[position] for s in streams)
        if not ingress_state(observed) == ingress_state(baseline) == ingress_state(intervention):
            return dict(result, steps_checked=position, reason="predecision offered ingress or logical clock mismatch")
        if not cache_state(observed) == cache_state(baseline) == cache_state(intervention):
            return dict(result, steps_checked=position, reason="predecision scheduler or cache state mismatch")
        if allocation_state(observed) != allocation_state(baseline):
            return dict(result, steps_checked=position, reason="control diverged from discovery before reservation")
        if allocation_state(baseline) != allocation_state(intervention):
            result["first_divergence_step"] = position
            if position != step:
                return dict(result, steps_checked=position, reason="allocation diverged before intended decision")
            break
    result["steps_checked"] = step + 1
    if result["first_divergence_step"] is None:
        return dict(result, reason="no allocation divergence at the intended decision")
    baseline_requests = {row["request_id"]: row for row in control["requests"]}
    treatment_requests = {row["request_id"]: row for row in treatment["requests"]}
    if (not treatment["injection_armed"] or treatment_requests[target_id]["first_step"] != step
            or baseline_requests[target_id]["first_step"] <= step or not treatment_requests[target_id]["reserved"]
            or treatment_requests[target_id]["first_chunk_tokens"] != target["reserve_tokens"]):
        return dict(result, reason="intended head did not get a one-shot first-chunk reservation")
    if sum(row["reserved"] for row in treatment["requests"]) != 1:
        return dict(result, reason="more than one reservation was applied")
    return dict(result, matched=True)


def block_directory(out: Path, meta: dict) -> Path:
    directory = out / f"block-{meta['block']:02d}"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def collect_block(gpu, config: dict, meta: dict, requests: list[Request], checkpoint, deadline: float) -> dict:
    block = dict(meta, platform="t4", runs={}, pairs=[])

    def execute(name: str, policy: str, **options) -> dict:
        print(f"START_BLOCK {meta['block']} {name}", flush=True)
        result = replay(gpu, config, meta, requests, policy, deadline=deadline, **options)
        block["runs"][name] = result
        checkpoint(block)
        activations = sum(row["activated"] for row in result["decisions"])
        print(f"COMPLETE_RUN {meta['block']} {name} steps={len(result['scheduler_trace'])} "
              f"activations={activations}", flush=True)
        return result

    discovery = execute("discovery", "fairway")
    if meta["cohort"] == "development":
        ablated = execute("observation_off", "fairway", observe=False, clock=fixed_clock(discovery))
        validation = check_observation(discovery, ablated)
        block["observation_validation"] = validation
        checkpoint(block)
        print("OBSERVATION_VALIDATION " + json.dumps(validation), flush=True)
        if not validation["matched"] or validation["native_grant_checks"] == 0:
            raise RuntimeError("Observation failed the development validation gate")

    selected = choose_targets(discovery["decisions"])
    block["eligible_count"] = sum(row["eligible"] for row in discovery["decisions"])
    block["selected_steps"] = [row["step"] for row in selected]
    checkpoint(block)
    for target in selected:
        step = target["step"]
        clock = fixed_clock(discovery, step)
        baseline_name, intervention_name = f"step-{step}-control", f"step-{step}-one-shot"
        if meta["repeat"] == 1:
            control = execute(baseline_name, "fairway", clock=clock)
            treatment = execute(intervention_name, "fairway", clock=clock, inject=target)
        else:
            treatment = execute(intervention_name, "fairway", clock=clock, inject=target)
            control = execute(baseline_name, "fairway", clock=clock)
        pair = dict(step=step, target_id=target["head_id"], baseline_run=baseline_name,
                    intervention_run=intervention_name, prior_bypasses=target["prior_bypasses"],
                    guard_would_act=target["guard_would_act"], feasibility_would_act=target["feasibility_would_act"],
                    **check_pair(discovery, control, treatment, target))
        block["pairs"].append(pair)
        checkpoint(block)
        print("ONE_SHOT_PAIR " + json.dumps(pair), flush=True)

    # Policy runs follow the audits and return to ordinary step-boundary ingress.
    order = config["policies"] if meta["repeat"] == 1 else reversed(config["policies"])
    for policy in order:
        execute(policy, policy)
    return block


def export(directory: Path, path: Path, block: dict, binding: dict) -> None:
    block_bytes = json_bytes(block)
    manifest = dict(binding, block_sha256=digest(block_bytes))
    atomic_bytes(directory / "block.json", block_bytes)
    atomic_bytes(directory / "manifest.json", json_bytes(manifest))
    staged = path.with_name("." + path.name)
    with ZipFile(staged, "w", ZIP_DEFLATED) as bundle:
        bundle.write(directory / "block.json", "block.json")
        bundle.write(directory / "manifest.json", "manifest.json")
    staged.replace(path)
    validate_export(path, binding)


def validate_export(path: Path, expected: dict | None = None) -> tuple[dict, dict]:
    with ZipFile(path) as bundle:
        if sorted(bundle.namelist()) != ["block.json", "manifest.json"]:
            raise ValueError(f"Unexpected archive layout in {path}")
        manifest = json.loads(bundle.read("manifest.json"))
        raw = bundle.read("block.json")
    if digest(raw) != manifest["block_sha256"]:
        raise ValueError(f"Corrupt measurements in {path}")
    if digest(json_bytes(manifest["runtime"])) != manifest["runtime_id"]:
        raise ValueError(f"Invalid runtime fingerprint in {path}")
    block = json.loads(raw)
    if any(block[key] != value for key, value in manifest["block"].items()):
        raise ValueError(f"Block identity mismatch in {path}")
    if expected and any(manifest.get(key) != value for key, value in expected.items() if key not in
                        ("runtime", "runtime_id")):
        raise ValueError(f"Incompatible run binding in {path}")
    return block, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--trace", type=Path, default=Path("toolagent_trace.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("results/t4-feasibility"))
    parser.add_argument("--development", action="store_true", help="Run only the locked development block")
    parser.add_argument("--blocks", type=int, nargs="+", help="Run only these locked holdout block numbers")
    parser.add_argument("--plan", action="store_true", help="Print the requested blocks without CUDA")
    parser.add_argument("--preflight", action="store_true", help="Check only for the correct GPU")
    parser.add_argument("--verify", type=Path, nargs="+", help="Verify locally saved block archives without CUDA")
    parser.add_argument("--budget-seconds", type=float, help="Seconds remaining in the locked free-run budget")
    args = parser.parse_args()
    if args.preflight:
        print(json.dumps(require_t4()))
        return
    if args.verify:
        for path in args.verify:
            _, manifest = validate_export(path)
            print(f"VERIFIED {path} block={manifest['block']['block']}")
        return
    config_raw = args.config.read_bytes()
    if digest(config_raw) != CONFIG_SHA256:
        raise ValueError("Configuration differs from the frozen protocol")
    config = json.loads(config_raw)
    if config["trace_sha256"] != TRACE_SHA256 or config["trace_url"] != TRACE_URL:
        raise ValueError("Configuration does not use the verified trace")
    blocks = config_plan(config, args.development)
    if args.blocks and not set(args.blocks) <= {block["block"] for block in blocks}:
        parser.error("Block numbers must belong to the requested locked cohort")
    blocks = [block for block in blocks if not args.blocks or block["block"] in args.blocks]
    if args.plan:
        print(json.dumps(dict(config_sha256=digest(config_raw), blocks=blocks), indent=2))
        return
    if args.budget_seconds is not None and args.budget_seconds <= 0:
        parser.error("--budget-seconds must be positive")
    deadline = perf_counter() + min(config["gpu_max_usable_minutes"] * 60,
                                    args.budget_seconds or float("inf"))
    require_t4()
    os.environ["VLLM_ENABLE_V1_MULTIPROCESSING"] = "0"
    source_sha = {name: digest((ROOT / name).read_bytes()) for name in SOURCES}
    windows = read_windows(verified_trace(args.trace), tuple(sorted({block["offset"] for block in blocks})),
                           config["requests_per_window"], config["warmup_per_policy"],
                           config["length_divisor"], config["max_prompt_tokens"])
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gpu = None
        for meta in blocks:
            requests = windows[meta["offset"]]
            binding = dict(schema_version=1, config=config, config_sha256=digest(config_raw),
                           source_sha256=source_sha, input_sha256=input_digest(requests), block=meta)
            path = args.out / f"fairway-feasibility-block-{meta['block']:02d}.zip"
            if path.exists():
                validate_export(path, binding)
                print(f"EXISTING_EXPORT {path.resolve()}", flush=True)
                continue
            if perf_counter() >= deadline:
                print(f"STOP_TIME_LIMIT first_missing_block={meta['block']}", flush=True)
                break
            if gpu is None:
                runtime = runtime_info(config, require_t4())
                runtime_id = digest(json_bytes(runtime))
                gpu = start_engine(config)
            binding.update(runtime=runtime, runtime_id=runtime_id)
            directory = block_directory(args.out, meta)
            partial = directory / f"partial-{runtime_id[:12]}.json"

            def checkpoint(data: dict) -> None:
                atomic_bytes(partial, json_bytes(dict(binding=binding, **data)))

            try:
                block = collect_block(gpu, config, meta, requests, checkpoint, deadline)
            except TimeoutError:
                if perf_counter() < deadline:
                    raise
                print(f"STOP_TIME_LIMIT first_missing_block={meta['block']}", flush=True)
                break
            export(directory, path, block, binding)
            partial.unlink()
            print(f"EXPORT_READY {path.resolve()}", flush=True)


if __name__ == "__main__":
    main()
