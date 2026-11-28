"""Replay scaled Mooncake arrivals on one CUDA GPU with a fixed prefill budget."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import fsum, isclose, isfinite
from pathlib import Path
from statistics import median
from time import perf_counter, sleep, time

from fairway_gpu import (DEFAULT_MODEL, DEFAULT_REVISION, GUARD_AFTER, PINNED_VLLM,
                         Experiment, WaitingStep, make_scheduler)
from fairway_lab import TRACE_SHA256, TRACE_URL, p99, verified_trace, write_csv

BLOCK_TOKENS = 512
CASES = (("fcfs", 4), ("k-lpm-8", 4), ("fairway", 4), ("fairway", 6),
         ("fairway", 8), ("fairway-guard", 4))
WAIT_COMPONENTS = ("ingest_lag_ms", "pre_head_ms", "head_running_budget_ms", "head_bypass_ms", "other_wait_ms")
HEAD_WAIT_COMPONENTS = {"running_used_budget": "head_running_budget_ms", "bypassed": "head_bypass_ms"}


@dataclass(frozen=True)
class Request:
    request_id: str
    offset_s: float
    raw_tokens: int
    token_ids: list[int]
    clipped: bool


def read_windows(content: bytes, offsets: tuple[int, ...], size: int, warmup: int,
                 divisor: int, cap: int) -> dict[int, list[Request]]:
    rows = sorted((json.loads(line) for line in content.splitlines()), key=lambda row: row["timestamp"])
    if not offsets or len(set(offsets)) != len(offsets) or size < 2 or warmup < 0:
        raise ValueError("Use distinct offsets, at least two measured requests, and nonnegative warmup")
    if divisor < 1 or BLOCK_TOKENS % (16 * divisor) or cap < 16:
        raise ValueError("Scaled trace blocks must be multiples of the engine's 16-token blocks")
    for offset in offsets:
        if offset < 0 or offset + size + warmup > len(rows):
            raise ValueError(f"Window at offset {offset} is out of range")

    block_size = BLOCK_TOKENS // divisor
    windows = {}
    for offset in offsets:
        origin = rows[offset + warmup]["timestamp"]
        block_tokens: dict[tuple[int, ...], list[int]] = {}
        requests = []
        for row_index in range(offset, offset + size + warmup):
            row = rows[row_index]
            scaled = max(1, row["input_length"] // divisor)
            desired = min(scaled, cap)
            token_ids = []
            path = []
            for raw_block in row["hash_ids"][:(desired - 1) // block_size]:
                path.append(raw_block)
                key = tuple(path)
                if key not in block_tokens:
                    rng = random.Random("prefix:" + ",".join(map(str, key)))
                    block_tokens[key] = [rng.randrange(1000, 150_000) for _ in range(block_size)]
                token_ids.extend(block_tokens[key])
            rng = random.Random(f"suffix:{row_index}")
            token_ids.extend(rng.randrange(1000, 150_000) for _ in range(desired - len(token_ids)))
            requests.append(Request(f"trace_{row_index:05d}", (row["timestamp"] - origin) / 1000,
                                    row["input_length"], token_ids, scaled > cap))
        windows[offset] = requests
    return windows


def request_wait_intervals(request_id: str, target: float, enqueued: float, dispatched: float,
                           steps: list[WaitingStep], engine_id: str,
                           origin: float) -> tuple[dict[str, float], list[dict]]:
    """Partition the request's target-to-dispatch interval into adjacent measured spans."""
    intervals: list[dict] = []
    elapsed: dict[str, list[float]] = defaultdict(list)
    cursor = target

    def record(end: float, step: int | None, component: str, reason: str) -> None:
        nonlocal cursor
        if not isfinite(end) or end < cursor:
            raise RuntimeError(f"Inconsistent {reason} boundary for {request_id} at scheduler step {step}")
        if end > cursor:
            elapsed_ms = 1000 * (end - cursor)
            intervals.append(dict(request_id=request_id, scheduler_step=step, component=component,
                                  reason=reason, start_s=cursor, end_s=end, elapsed_ms=elapsed_ms))
            elapsed[component].append(elapsed_ms)
        cursor = end

    record(enqueued, None, "ingest_lag_ms", "target_to_scheduler_enqueue")
    for step in steps:
        record(step.scheduler_started_at - origin, step.scheduler_step, "other_wait_ms", "between_scheduler_calls")
        record(step.dispatched_at - origin, step.scheduler_step, "other_wait_ms", "scheduler_decision")
        if engine_id in step.admitted_ids:
            break
        remaining_head = next(r for r in step.waiting_ids if r not in step.admitted_ids)
        if engine_id != remaining_head:
            component, reason = "pre_head_ms", "older_request_still_waiting"
        else:
            reason = step.event if engine_id == step.waiting_ids[0] else "became_head_at_dispatch"
            component = HEAD_WAIT_COMPONENTS.get(reason, "other_wait_ms")
        if step.batch_ended_at is None:
            raise RuntimeError(f"Unfinished batch at scheduler step {step.scheduler_step}")
        record(step.batch_ended_at - origin, step.scheduler_step, component, reason)
    else:
        raise RuntimeError(f"Missing first dispatch for {request_id}")

    totals = {component: fsum(elapsed[component]) for component in WAIT_COMPONENTS}
    if cursor != dispatched or not isclose(fsum(totals.values()), 1000 * (dispatched - target),
                                           rel_tol=0, abs_tol=1e-6):
        raise RuntimeError(f"First-dispatch waiting time does not reconcile for {request_id}")
    return totals, intervals


def replay(llm, params, experiment: Experiment, requests: list[Request], warmup: int,
           policy: str, weight: int, time_scale: float, timeout: float):
    from vllm.inputs import TokensPrompt

    engine = llm.llm_engine
    if not experiment.record_waiting:
        raise ValueError("Trace replay requires scheduler waiting-time instrumentation")
    experiment.collecting = False
    if not llm.reset_prefix_cache():
        raise RuntimeError("Could not reset the prefix cache between cases")

    def submit(request: Request, arrival_time: float) -> None:
        engine.add_request(request.request_id, TokensPrompt(prompt_token_ids=request.token_ids),
                           params, arrival_time=arrival_time)

    for request in requests[:warmup]:
        submit(request, time())
    warmup_started = perf_counter()
    while engine.has_unfinished_requests():
        if perf_counter() - warmup_started > timeout:
            raise TimeoutError("The GPU case exceeded its warmup time limit")
        engine.step()

    measured = requests[warmup:]
    if not measured or len({request.request_id for request in measured}) != len(measured):
        raise ValueError("Trace replay requires nonempty measured requests with unique IDs")
    targets = [request.offset_s * time_scale for request in measured]
    if not all(isfinite(target) and target >= 0 for target in targets) or targets != sorted(targets):
        raise ValueError("Measured arrival offsets must be finite, nonnegative, and ordered")
    engine_ids: dict[str, str] = {}
    enqueued: dict[str, float] = {}
    first_token: dict[str, float] = {}
    experiment.begin(policy, weight)
    origin_wall, origin = time(), perf_counter()
    index = 0
    while index < len(measured) or engine.has_unfinished_requests():
        now = perf_counter()
        if now - origin > timeout:
            raise TimeoutError(f"{policy} weight {weight} exceeded the per-case time limit")
        while index < len(measured):
            request = measured[index]
            offset = targets[index]
            if offset > now - origin:
                break
            submit(request, origin_wall + offset)
            if len(experiment.enqueue_events) != index + 1:
                raise RuntimeError(f"Expected one synchronous scheduler enqueue for {request.request_id}")
            engine_id, enqueued_at = experiment.enqueue_events[index]
            engine_ids[request.request_id] = engine_id
            enqueued[request.request_id] = enqueued_at - origin
            index += 1
        if not engine.has_unfinished_requests():
            if index < len(measured):
                sleep(max(0, origin + targets[index] - perf_counter()))
            continue
        step_count = experiment.step
        mark = len(experiment.waiting_steps)
        outputs = engine.step()
        ended_at = perf_counter()
        if experiment.step - step_count > 1 or len(experiment.waiting_steps) - mark > 1:
            raise RuntimeError("Expected at most one scheduler decision per synchronous engine step")
        if mark < len(experiment.waiting_steps):
            step = experiment.waiting_steps[mark]
            if not step.scheduler_started_at <= step.dispatched_at <= ended_at:
                raise RuntimeError(f"Inconsistent timing for scheduler step {step.scheduler_step}")
            step.batch_ended_at = ended_at
        if ended_at - origin > timeout:
            raise TimeoutError(f"{policy} weight {weight} exceeded the per-case time limit")
        for output in outputs:
            if output.outputs and output.outputs[0].token_ids:
                first_token.setdefault(output.request_id, ended_at - origin)

    experiment.collecting = False
    external_ids = {engine_id: request_id for request_id, engine_id in engine_ids.items()}
    if len(external_ids) != len(measured) or set(first_token) != set(engine_ids):
        raise RuntimeError("Replay did not enqueue and return one first token for each measured request")
    admissions = {event["request_id"]: event for event in experiment.events}
    if len(admissions) != len(experiment.events) or admissions.keys() != external_ids.keys():
        raise RuntimeError("Replay did not admit each measured request exactly once")

    steps_by_request: dict[str, list[WaitingStep]] = defaultdict(list)
    dispatches: dict[str, float] = {}
    blocked: Counter[tuple[str, str]] = Counter()
    for step in experiment.waiting_steps:
        head_id = step.waiting_ids[0]
        remaining_head = next((r for r in step.waiting_ids if r not in step.admitted_ids), None)
        for engine_id in step.waiting_ids:
            steps_by_request[engine_id].append(step)
        for engine_id in step.admitted_ids:
            dispatches[engine_id] = step.dispatched_at - origin
            if admissions[engine_id]["scheduler_step"] != step.scheduler_step:
                raise RuntimeError(f"Admission and dispatch disagree for {engine_id}")
            admissions[engine_id]["external_request_id"] = external_ids[engine_id]
            admissions[engine_id]["first_dispatch_s"] = dispatches[engine_id]
        blocked[head_id, step.event] += 1
        experiment.head_events.append(dict(
            scheduler_step=step.scheduler_step, request_id=external_ids[head_id], event=step.event,
            budget_before_waiting=step.budget_before_waiting, total_scheduled_tokens=step.total_scheduled_tokens,
            scheduler_token_budget=step.scheduler_token_budget,
            running_scheduled_tokens=step.scheduler_token_budget - step.budget_before_waiting,
            running_slots_before_waiting=step.running_slots_before_waiting, max_running_slots=step.max_running_slots,
            scheduler_start_s=step.scheduler_started_at - origin, dispatch_s=step.dispatched_at - origin,
            engine_step_end_s=step.batch_ended_at - origin,
            next_head_request_id=external_ids[remaining_head] if remaining_head is not None else None,
            waiting_request_ids=json.dumps([external_ids[r] for r in step.waiting_ids]),
            admitted_request_ids=json.dumps([external_ids[r] for r in step.admitted_ids]),
        ))
    if dispatches.keys() != admissions.keys():
        raise RuntimeError("Missing scheduler dispatch timestamps for measured admissions")

    record = []
    for request, target in zip(measured, targets):
        request_id = request.request_id
        engine_id = engine_ids[request_id]
        event = admissions[engine_id]
        start = dispatches[engine_id]
        finish = first_token[request_id]
        if not target <= enqueued[request_id] <= start <= finish:
            raise RuntimeError(f"Inconsistent request timing for {request_id}")
        if event["head_bypasses"] != blocked[engine_id, "bypassed"]:
            raise RuntimeError(f"Admission and head-step bypass counts disagree for {request_id}")
        components, intervals = request_wait_intervals(request_id, target, enqueued[request_id], start,
                                                       steps_by_request[engine_id], engine_id, origin)
        experiment.wait_intervals.extend(intervals)
        record.append(dict(
            request_id=request_id, raw_prompt_tokens=request.raw_tokens, prompt_tokens=len(request.token_ids),
            clipped=request.clipped, target_s=target, enqueued_s=enqueued[request_id],
            first_dispatch_s=start, first_token_s=finish,
            start_ms=1000 * (start - target), ttft_ms=1000 * (finish - target),
            **components,
            head_bypasses=event["head_bypasses"],
            head_running_full_steps=blocked[engine_id, "running_used_budget"],
            head_running_full_slots=blocked[engine_id, "running_used_slots"],
            head_other_blocks=blocked[engine_id, "other_block"],
            cached_tokens=event["cached_tokens"], first_chunk_tokens=event["first_chunk_tokens"],
            first_step=event["scheduler_step"], reserved=event["reserved"],
        ))
    return record


def summarize(rows: list[dict], budget: int) -> dict:
    short = [r["ttft_ms"] for r in rows if r["prompt_tokens"] < 4 * budget]
    long = [r for r in rows if r["prompt_tokens"] >= 4 * budget]
    long_start = [r["start_ms"] for r in long]
    hit = [r["ttft_ms"] for r in rows if r["cached_tokens"] > 0]
    return dict(
        requests=len(rows), clipped=sum(r["clipped"] for r in rows),
        short_requests=len(short), long_requests=len(long), hit_requests=len(hit),
        p99_ttft_ms=p99([r["ttft_ms"] for r in rows]),
        long_p99_start_ms=p99(long_start), long_max_start_ms=max(long_start, default=None),
        short_median_ttft_ms=median(short) if short else None,
        hit_median_ttft_ms=median(hit) if hit else None,
        max_head_bypasses=max(r["head_bypasses"] for r in rows),
        head_bypasses=sum(r["head_bypasses"] for r in rows),
        running_full_head_steps=sum(r["head_running_full_steps"] for r in rows),
        running_full_slot_steps=sum(r["head_running_full_slots"] for r in rows),
        other_blocked_head_steps=sum(r["head_other_blocks"] for r in rows),
        guard_starts=sum(r["reserved"] for r in rows),
        p99_ingest_lag_ms=p99([r["ingest_lag_ms"] for r in rows]),
        cached_token_fraction=sum(r["cached_tokens"] for r in rows) / sum(r["prompt_tokens"] for r in rows),
        long_total_start_ms=fsum(long_start),
        **{f"long_total_{component}": fsum(r[component] for r in long) for component in WAIT_COMPONENTS},
        **{f"long_p99_{component}": p99([r[component] for r in long]) for component in WAIT_COMPONENTS},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, default=Path("toolagent_trace.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("results/t4-mooncake"))
    parser.add_argument("--offsets", nargs="+", type=int, default=(0, 8000, 16000))
    parser.add_argument("--size", type=int, default=48)
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--length-divisor", type=int, default=4)
    parser.add_argument("--max-prompt", type=int, default=10_240)
    parser.add_argument("--budget", type=int, default=512)
    parser.add_argument("--time-scales", type=float, nargs="+", default=(1.0,))
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    if args.budget < 64 or args.timeout <= 0 or min(args.time_scales) <= 0:
        parser.error("Budget must be at least 64, and time scales and timeout must be positive")

    windows = read_windows(verified_trace(args.trace), tuple(args.offsets), args.size, args.warmup,
                           args.length_divisor, args.max_prompt)
    experiment = Experiment()
    experiment.record_waiting = True
    experiment.budget = args.budget
    experiment.reserve_tokens = 64
    scheduler = make_scheduler(experiment)
    import torch
    from vllm import LLM, SamplingParams

    if not torch.cuda.is_available():
        raise RuntimeError("A CUDA runtime is required")
    llm = LLM(
        model=DEFAULT_MODEL, revision=DEFAULT_REVISION, dtype="float16",
        scheduler_cls=scheduler, skip_tokenizer_init=True, enforce_eager=True,
        enable_prefix_caching=True, enable_chunked_prefill=True,
        max_num_batched_tokens=args.budget, block_size=16, max_num_seqs=16,
        max_model_len=args.max_prompt + 1, gpu_memory_utilization=0.75,
        scheduling_policy="fcfs", async_scheduling=False, disable_log_stats=True,
        attention_backend="TRITON_ATTN",
    )
    params = SamplingParams(temperature=0, max_tokens=1, ignore_eos=True, detokenize=False)
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = dict(
        gpu=torch.cuda.get_device_name(0), cuda=torch.version.cuda, torch=torch.__version__,
        vllm=PINNED_VLLM, model=DEFAULT_MODEL, model_revision=DEFAULT_REVISION,
        trace=TRACE_URL, trace_sha256=TRACE_SHA256, offsets=args.offsets, requests_per_window=args.size,
        warmup_per_policy=args.warmup, length_divisor=args.length_divisor,
        max_prompt_tokens=args.max_prompt, budget=args.budget, time_scales=args.time_scales,
        long_prompt_threshold=4 * args.budget, guard_after=GUARD_AFTER,
        reserve_tokens=experiment.reserve_tokens, policies=CASES, complete=False,
        mode="fixed wall-clock offsets, ingress at step boundaries, one output token",
        wait_timing="scheduler enqueue and native dispatch on a monotonic clock",
        wait_components=WAIT_COMPONENTS,
    )
    manifest_path = args.out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    all_summary = []
    for scale_index, scale in enumerate(args.time_scales):
        for window_index, (offset, requests) in enumerate(windows.items()):
            rotation = (scale_index + 2 * window_index) % len(CASES)
            for policy, weight in CASES[rotation:] + CASES[:rotation]:
                print(f"START offset={offset} scale={scale:g} policy={policy} weight={weight}", flush=True)
                records = replay(llm, params, experiment, requests, args.warmup, policy, weight, scale,
                                 args.timeout)
                suffix = f"{offset}-{scale:g}-{policy}-{weight}"
                write_csv(args.out / f"requests-{suffix}.csv", records)
                write_csv(args.out / f"wait-intervals-{suffix}.csv", experiment.wait_intervals)
                if experiment.head_events:
                    write_csv(args.out / f"head-steps-{suffix}.csv", experiment.head_events)
                row = dict(offset=offset, time_scale=scale, policy=policy, weight=weight,
                           **summarize(records, args.budget))
                all_summary.append(row)
                write_csv(args.out / "summary.csv", all_summary)
                print("RESULT " + json.dumps(row), flush=True)
    manifest["complete"] = True
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("T4_TRACE_REPLAY_COMPLETE", flush=True)


if __name__ == "__main__":
    main()
