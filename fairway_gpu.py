"""Run the controlled bypass experiment in vLLM 0.16.0 on a single CUDA GPU."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from importlib.metadata import version
import inspect
import json
import os
from pathlib import Path
import random
from statistics import median
from textwrap import dedent
from time import perf_counter, time

from fairway_lab import DEFAULT_WEIGHT, Admission, admission_order, reserve_first_chunk, write_csv

PINNED_VLLM = "0.16.0"
DEFAULT_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
DEFAULT_REVISION = "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"
BUDGET = 2048
GUARD_AFTER = 4
RESERVE = 256
GPU_POLICIES = ("fcfs", "k-lpm-8", "fairway", "fairway-guard")


def instrument_schedule(source: str) -> str:
    """Insert two hooks into the pinned scheduler while keeping native allocation."""
    waiting_loop = (
        "    # Next, schedule the WAITING requests.\n"
        "    if not preempted_reqs:\n"
        "        while self.waiting and token_budget > 0:"
    )
    allocation = (
        "                num_new_tokens = min(num_new_tokens, token_budget)\n"
        "                assert num_new_tokens > 0"
    )
    result = dedent(source)
    if result.count(waiting_loop) != 1 or result.count(allocation) != 1:
        raise RuntimeError("The installed vLLM scheduler does not match the v0.16.0 hook locations")
    result = result.replace(waiting_loop, waiting_loop.replace(
        "        while", "        self._fairway_prepare_waiting(token_budget)\n        while"
    ), 1)
    return result.replace(allocation, allocation.replace(
        "                assert",
        "                num_new_tokens = self._fairway_cap(request_id, num_new_tokens)\n"
        "                assert",
    ), 1)


@dataclass
class WaitingStep:
    scheduler_step: int
    scheduler_started_at: float
    dispatched_at: float
    waiting_ids: tuple[str, ...]
    admitted_ids: tuple[str, ...]
    event: str
    budget_before_waiting: int
    scheduler_token_budget: int
    running_slots_before_waiting: int
    max_running_slots: int
    total_scheduled_tokens: int
    batch_ended_at: float | None = None


class Experiment:
    def __init__(self):
        self.policy = "fcfs"
        self.weight = DEFAULT_WEIGHT
        self.collecting = False
        self.round = -1
        self.step = 0
        self.admission_count = 0
        self.bypasses: Counter[str] = Counter()
        self.events: list[dict] = []
        self.record_waiting = False
        self.budget = BUDGET
        self.reserve_tokens = RESERVE
        self.head_events: list[dict] = []
        self.enqueue_events: list[tuple[str, float]] = []
        self.waiting_steps: list[WaitingStep] = []
        self.wait_intervals: list[dict] = []

    def begin(self, policy: str, weight: int) -> None:
        self.policy = policy
        self.weight = weight
        self.collecting = True
        self.round = -1
        self.step = 0
        self.admission_count = 0
        self.bypasses.clear()
        self.events.clear()
        self.head_events.clear()
        self.enqueue_events.clear()
        self.waiting_steps.clear()
        self.wait_intervals.clear()


def make_scheduler(experiment: Experiment):
    # Run in-process so the notebook can inspect scheduling events directly.
    os.environ["VLLM_ENABLE_V1_MULTIPROCESSING"] = "0"
    if version("vllm") != PINNED_VLLM:
        raise RuntimeError(f"Install vllm=={PINNED_VLLM} for the GPU experiment")
    from vllm.v1.core.sched import scheduler as native

    namespace = vars(native).copy()
    source = instrument_schedule(inspect.getsource(native.Scheduler.schedule))
    exec(compile(source, "<fairway vLLM 0.16.0 scheduler>", "exec"), namespace)
    native_schedule = namespace["schedule"]

    class FairwayScheduler(native.Scheduler):
        def add_request(self, request) -> None:
            super().add_request(request)
            if experiment.collecting and experiment.record_waiting:
                experiment.enqueue_events.append((request.request_id, perf_counter()))

        def _fairway_prepare_waiting(self, budget: int) -> None:
            if not experiment.collecting or not self.waiting:
                return
            self._fairway_budget = budget
            self._fairway_running_slots = len(self.running)
            if not budget or (experiment.record_waiting
                              and self._fairway_running_slots >= self.max_num_running_reqs):
                return
            requests = self._fairway_waiting_snapshot if experiment.record_waiting else list(self.waiting)
            candidates = []
            for request in requests:
                if request.num_computed_tokens or request.num_preemptions:
                    # The controlled experiment forbids preemption and resumed requests.
                    raise RuntimeError("The controlled workload unexpectedly resumed a preempted request")
                _, cached = self.kv_cache_manager.get_computed_blocks(request)
                candidates.append(Admission(
                    request.request_id, request.arrival_time, cached,
                    max(1, request.num_prompt_tokens - cached),
                    max(1, 3 * request.num_prompt_tokens / 10_000),
                ))

            oldest = min(candidates, key=lambda request: request.arrival)
            self._fairway_oldest = oldest.request_id
            order = admission_order(candidates, experiment.policy, time(), experiment.admission_count,
                                    experiment.weight)
            if (experiment.policy == "fairway-guard" and oldest.work >= experiment.weight * budget
                    and experiment.bypasses[oldest.request_id] >= GUARD_AFTER):
                order, cap = reserve_first_chunk(order, oldest, budget, experiment.reserve_tokens)
                if cap:
                    self._fairway_reservation = (oldest.request_id, cap)
            by_id = {request.request_id: request for request in requests}
            self.waiting.clear()
            for candidate in order:
                self.waiting.add_request(by_id[candidate.request_id])

        def _fairway_cap(self, request_id: str, demand: int) -> int:
            if self._fairway_reservation and request_id == self._fairway_reservation[0]:
                return min(demand, self._fairway_reservation[1])
            return demand

        def schedule(self):
            observing = experiment.collecting and experiment.record_waiting
            self._fairway_waiting_snapshot = []
            if observing and self.waiting:
                scheduler_started_at = perf_counter()
                self._fairway_waiting_snapshot = sorted(
                    self.waiting, key=lambda request: (request.arrival_time, request.request_id)
                )
            self._fairway_reservation = None
            self._fairway_oldest = None
            self._fairway_budget = None
            self._fairway_running_slots = None
            result = native_schedule(self)
            if self._fairway_waiting_snapshot:
                dispatched_at = perf_counter()
            if experiment.collecting:
                if observing and result.preempted_req_ids:
                    raise RuntimeError("KV preemption invalidated the controlled trace case")
                oldest = self._fairway_oldest
                admitted = result.scheduled_new_reqs
                admitted_ids = tuple(request.req_id for request in admitted)
                bypassed = oldest is not None and oldest not in admitted_ids and bool(admitted)
                if bypassed:
                    experiment.bypasses[oldest] += 1
                if self._fairway_waiting_snapshot:
                    waiting_ids = tuple(request.request_id for request in self._fairway_waiting_snapshot)
                    if self._fairway_budget is None or self._fairway_running_slots is None:
                        raise RuntimeError("Missing budget and running slots before the waiting scheduler")
                    remaining = {request.request_id for request in self.waiting}
                    if not set(admitted_ids).issubset(waiting_ids) or remaining != set(waiting_ids).difference(admitted_ids):
                        raise RuntimeError("Unexpected waiting queue transition in the controlled trace case")
                    experiment.waiting_steps.append(WaitingStep(
                        scheduler_step=experiment.step, scheduler_started_at=scheduler_started_at,
                        dispatched_at=dispatched_at, waiting_ids=waiting_ids, admitted_ids=admitted_ids,
                        budget_before_waiting=self._fairway_budget,
                        scheduler_token_budget=self.max_num_scheduled_tokens,
                        running_slots_before_waiting=self._fairway_running_slots,
                        max_running_slots=self.max_num_running_reqs,
                        total_scheduled_tokens=result.total_num_scheduled_tokens,
                        event=(
                            "started" if waiting_ids[0] in admitted_ids
                            else "bypassed" if bypassed
                            else "running_used_budget" if self._fairway_budget == 0
                            else "running_used_slots" if self._fairway_running_slots >= self.max_num_running_reqs
                            else "other_block"
                        ),
                    ))
                for request in admitted:
                    request_id = request.req_id
                    experiment.events.append(dict(
                        policy=experiment.policy, weight=experiment.weight, round=experiment.round,
                        scheduler_step=experiment.step,
                        request_id=request_id, cached_tokens=request.num_computed_tokens,
                        first_chunk_tokens=result.num_scheduled_tokens[request_id],
                        budget_before_waiting=self._fairway_budget,
                        head_bypasses=experiment.bypasses.pop(request_id, 0),
                        reserved=bool(self._fairway_reservation and request_id == self._fairway_reservation[0]),
                    ))
                experiment.admission_count += len(admitted)
                experiment.step += 1
            return result

    return FairwayScheduler


def run_gpu(model: str, revision: str | None, rounds: int, output: Path, memory: float,
            backend: str | None, weights: tuple[int, ...] = (DEFAULT_WEIGHT,)) -> list[dict]:
    experiment = Experiment()
    scheduler = make_scheduler(experiment)
    import torch
    from vllm import LLM, SamplingParams
    from vllm.inputs import TokensPrompt

    if not torch.cuda.is_available():
        raise RuntimeError("Select a CUDA GPU runtime in Colab first")
    options = dict(attention_backend=backend) if backend else {}
    llm = LLM(
        model=model, revision=revision, dtype="float16", scheduler_cls=scheduler,
        skip_tokenizer_init=True, enforce_eager=True, enable_prefix_caching=True,
        enable_chunked_prefill=True, max_num_batched_tokens=BUDGET, block_size=16,
        max_num_seqs=16, max_model_len=10_496, gpu_memory_utilization=memory,
        scheduling_policy="fcfs", async_scheduling=False, disable_log_stats=True,
        **options,
    )
    engine = llm.llm_engine
    params = SamplingParams(temperature=0, max_tokens=1, ignore_eos=True, detokenize=False)

    generator = random.Random(20261127)
    shared_prefix = [generator.randrange(1000, 10000) for _ in range(8192)]
    cold_prompt = [generator.randrange(1000, 10000) for _ in range(10240)]
    hit_prompts = [shared_prefix + [generator.randrange(1000, 10000) for _ in range(256)]
                   for _ in range(rounds * 8)]
    warm_prompt = shared_prefix + [generator.randrange(1000, 10000) for _ in range(16)]

    arrival: dict[str, float] = {}
    first_token: dict[str, float] = {}

    def submit(request_id: str, tokens: list[int]) -> None:
        arrival[request_id] = perf_counter()
        engine.add_request(request_id, TokensPrompt(prompt_token_ids=tokens), params)

    def step() -> None:
        for result in engine.step():
            if result.outputs and result.outputs[0].token_ids:
                first_token.setdefault(result.request_id, perf_counter())

    def drain() -> None:
        for _ in range(rounds * 12 + 64):
            if not engine.has_unfinished_requests():
                return
            step()
        raise RuntimeError("The workload did not drain within the expected number of steps")

    output.mkdir(parents=True, exist_ok=True)
    summaries = []
    all_events = []
    cases = [(policy, DEFAULT_WEIGHT) for policy in GPU_POLICIES if not policy.startswith("fairway")]
    cases.extend(("fairway", weight) for weight in weights)
    cases.append(("fairway-guard", DEFAULT_WEIGHT))
    for policy, weight in cases:
        experiment.collecting = False
        if not llm.reset_prefix_cache():
            raise RuntimeError("Could not clear the prefix cache between policy runs")
        arrival.clear()
        first_token.clear()
        submit("warmup", warm_prompt)
        drain()

        experiment.begin(policy, weight)
        submit("cold", cold_prompt)
        for turn in range(rounds):
            experiment.round = turn
            for index in range(8):
                hit_index = turn * 8 + index
                submit(f"hit-{hit_index:04d}", hit_prompts[hit_index])
            step()

        experiment.round = rounds
        drain()
        experiment.collecting = False
        events = experiment.events
        admitted_cold = [e for e in events if e["request_id"] == "cold" or e["request_id"].startswith("cold-")]
        admitted_hits = [e for e in events if e["request_id"].startswith("hit-")]
        if len(admitted_cold) != 1 or len(admitted_hits) != rounds * 8:
            raise RuntimeError("Incomplete admission events; verify the in-process scheduler hook")
        cold = admitted_cold[0]
        if cold["cached_tokens"] != 0 or any(e["cached_tokens"] != 8192 for e in admitted_hits):
            raise RuntimeError("The measured GPU workload did not have the expected cache state")
        if len(first_token) != 2 + rounds * 8:
            raise RuntimeError("The GPU engine did not return one output for each request")
        summaries.append(dict(
            policy=policy, weight=weight, cold_first_step=cold["scheduler_step"],
            cold_bypasses=cold["head_bypasses"],
            cold_first_chunk_tokens=cold["first_chunk_tokens"], cold_reserved=cold["reserved"],
            cold_ttft_ms=1000 * (first_token["cold"] - arrival["cold"]),
            hot_ttft_p50_ms=1000 * median(first_token[r] - arrival[r] for r in arrival if r.startswith("hit-")),
        ))
        all_events.extend(events)
        write_csv(output / "gpu-steps.csv", all_events)
        write_csv(output / "gpu-summary.csv", summaries)

    metadata = dict(
        gpu=torch.cuda.get_device_name(0), cuda=torch.version.cuda, torch=torch.__version__,
        vllm=PINNED_VLLM, model=model, model_revision=revision, offered_rounds=rounds,
        budget=BUDGET, weights=weights, guard_weight=DEFAULT_WEIGHT,
        guard_after=GUARD_AFTER, reserve_tokens=RESERVE, attention_backend=backend,
        mode="in-process, one output token, synchronous batches",
    )
    (output / "gpu-manifest.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return summaries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--revision")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--weights", type=int, nargs="+", default=(DEFAULT_WEIGHT,))
    parser.add_argument("--gpu-memory", type=float, default=0.75)
    parser.add_argument("--attention-backend", default="TRITON_ATTN")
    parser.add_argument("--out", type=Path, default=Path("results/gpu"))
    args = parser.parse_args()
    if args.rounds <= GUARD_AFTER:
        parser.error(f"--rounds must exceed {GUARD_AFTER} to exercise the guard")
    if not 0 < args.gpu_memory < 1:
        parser.error("--gpu-memory must be between zero and one")
    if min(args.weights) < 1 or len(set(args.weights)) != len(args.weights):
        parser.error("--weights must be positive and unique")
    revision = args.revision or (DEFAULT_REVISION if args.model == DEFAULT_MODEL else None)
    results = run_gpu(args.model, revision, args.rounds, args.out, args.gpu_memory,
                      args.attention_backend or None, tuple(args.weights))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
