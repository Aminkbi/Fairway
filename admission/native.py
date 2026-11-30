"""Paired, single-action admissions on the vLLM 0.16.0 synchronous engine."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from platform import platform
from time import perf_counter, sleep

from fairway_admission_probe import first_allocation, kv_fingerprint
from fairway_gpu import Experiment, make_scheduler
from fairway_lab import TRACE_SHA256
from fairway_paired_gpu import atomic_bytes, json_bytes
from fairway_trace_gpu import read_windows

BUDGET = 256
SLOTS = 12
BLOCK = 16
TRACE_WINDOWS = (12320, 13664, 17080, 18648)
MODEL_REVISION = "7ae557604adf67be50417f59c2c2f167def9a775"
MODEL_SHA256 = "fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe"
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"


@dataclass(frozen=True)
class Input:
    id: str
    step: int
    prompt: list[int]
    output: int


def workload(seed: int, trace: bytes | None) -> list[Input]:
    rng = random.Random(seed)
    pattern = [0] * 4 + [8] * 4 + [24] * 4 + [40] * 4 + [56] * 4 + [72] * 4
    if trace is not None:
        offset = TRACE_WINDOWS[seed]
        rows = sorted(map(json.loads, trace.splitlines()), key=lambda row: row["timestamp"])
        requests = read_windows(trace, (offset,), len(pattern), 0, 4, 1472)[offset]
        # Preserve order, prompt lengths and prefix structure after the specified scaling.
        # Use fixed step bursts to make arrival membership invariant to wall-clock jitter.
        return [Input(r.request_id, step, r.token_ids,
                      max(4, min(64, rows[offset + i]["output_length"] // 4)))
                for i, (r, step) in enumerate(zip(requests, pattern, strict=True))]
    prefixes = [[rng.randrange(1000, 150000) for _ in range(512)] for _ in range(3)]
    inputs = []
    for i, step in enumerate(pattern):
        n = (768, 96, 384, 128)[i % 4] + rng.randrange(4) * BLOCK
        shared = 0 if i % 4 < 2 else min(n - BLOCK, 256)
        prompt = prefixes[rng.randrange(len(prefixes))][:shared]
        prompt += [rng.randrange(1000, 150000) for _ in range(n - shared)]
        inputs.append(Input(str(i), step, prompt, rng.choice((8, 16, 32, 64))))
    return inputs


def make_trial_scheduler(state):
    base = make_scheduler(Experiment())

    class TrialScheduler(base):
        def add_request(self, request):
            super().add_request(request)
            if state["collect"]:
                state["last_internal_id"] = request.request_id

        def _fairway_prepare_waiting(self, budget):
            if not state["collect"]:
                return
            row = state["row"]
            slots = self.max_num_running_reqs - len(self.running)
            manager = self.kv_cache_manager
            queue = list(self.waiting)
            stable = state["ids"].__getitem__
            row.update(waiting=[stable(r.request_id) for r in queue],
                       running=[stable(r.request_id) for r in self.running],
                       residual=budget, slots=slots, free=manager.block_pool.get_num_free_blocks())
            # Full allocator fingerprint up to the one-action branch, including the
            # currently-evictable cache and active tables after running-stage grants.
            if state["step"] <= state["hash_through"]:
                row["cache"] = kv_fingerprint(manager, self.running, stable)
            if state["step"] > state["hash_through"] or slots < 1 or budget < 1 or len(queue) < 2:
                return
            first, second, *rest = queue
            if any(r.num_preemptions or r.num_computed_tokens for r in (first, second)):
                return
            alternatives = []
            for request in (first, second):
                blocks, cached = manager.get_computed_blocks(request)
                grant, required, reason = first_allocation(
                    self, request, cached, blocks, budget, slots, row["free"])
                alternatives.append([stable(request.request_id), request.num_prompt_tokens - cached,
                                     cached, grant, required, reason])
            row["options"] = alternatives
            older, shorter = alternatives
            if (older[1] <= shorter[1] or older[5] != "feasible" or shorter[5] != "feasible"
                    or (slots > 1 and older[1] + shorter[1] <= budget)):
                return
            row["eligible"] = True
            if state["swap"] == state["step"]:
                self.waiting.clear()
                for request in (second, first, *rest):
                    self.waiting.add_request(request)

        def _fairway_cap(self, request_id, demand):
            return demand

        def schedule(self):
            result = super().schedule()
            if state["collect"]:
                stable = state["ids"].__getitem__
                state["row"].update(allocations=[(stable(rid), n)
                                                 for rid, n in result.num_scheduled_tokens.items()],
                                    admitted=[stable(r.req_id) for r in result.scheduled_new_reqs],
                                    preempted=sorted(stable(rid) for rid in result.preempted_req_ids))
            return result

    return TrialScheduler


def replay(llm, state, inputs, swap, hash_through, deadline, wall_step_ms=None):
    from vllm import SamplingParams
    from vllm.inputs import TokensPrompt

    state["collect"] = False
    engine = llm.llm_engine
    if not llm.reset_prefix_cache():
        raise RuntimeError("Native prefix cache reset failed")
    engine.add_request("warm", TokensPrompt(prompt_token_ids=list(range(1000, 1128))),
                       SamplingParams(max_tokens=4, temperature=0, detokenize=False, ignore_eos=True))
    while engine.has_unfinished_requests():
        engine.step()
    state.update(collect=True, ids={})
    pending = list(reversed(inputs))
    metrics = {r.id: {"tokens": [], "dispatch": None, "completion": None} for r in inputs}
    rows = []
    epoch = perf_counter()
    step = 0
    branch_launch = None

    def offered_time(request):
        if branch_launch is None or request.step <= hash_through:
            return None
        return branch_launch + (request.step - hash_through) * (wall_step_ms / 1000)

    while pending or engine.has_unfinished_requests():
        if perf_counter() >= deadline or step >= 5000:
            raise TimeoutError(f"Replay stopped at step {step}")
        entered = []
        while pending:
            offered = offered_time(pending[-1])
            if (pending[-1].step != step if offered is None else offered > perf_counter() - epoch):
                break
            request = pending.pop()
            state["last_internal_id"] = None
            engine.add_request(request.id, TokensPrompt(prompt_token_ids=request.prompt), SamplingParams(
                max_tokens=request.output, temperature=0, detokenize=False, ignore_eos=True))
            internal = state["last_internal_id"]
            if internal is None:
                raise RuntimeError("The in-process scheduler did not observe the offered request")
            state["ids"][internal] = request.id
            entered.append(request.id)
            enqueued = perf_counter() - epoch
            metrics[request.id].update(arrival=enqueued if offered is None else offered,
                                       arrival_step=step, enqueued=enqueued, release_step=request.step,
                                       prompt_len=len(request.prompt), output_len=request.output)
        if engine.has_unfinished_requests():
            row = {"step": step, "ingress": entered}
            state.update(collect=True, row=row, step=step, swap=swap, hash_through=hash_through)
            launched = perf_counter() - epoch
            if wall_step_ms is not None and step == hash_through:
                branch_launch = launched
            outputs = engine.step()
            ended = perf_counter() - epoch
            row["batch_s"] = ended - launched
            for rid in row["admitted"]:
                if metrics[rid]["dispatch"] is None:
                    metrics[rid].update(dispatch=launched, dispatch_step=step)
            for output in outputs:
                request = metrics[output.request_id]
                count = len(output.outputs[0].token_ids) if output.outputs else 0
                request["tokens"].extend([ended] * (count - len(request["tokens"])))
                if output.finished:
                    request.update(completion=ended, completion_step=step)
            rows.append(row)
        elif pending and branch_launch is not None:
            sleep(max(0, min(deadline - perf_counter(), offered_time(pending[-1]) - (perf_counter() - epoch))))
        step += 1
    state["collect"] = False
    for record in metrics.values():
        if record["dispatch"] is None or record["completion"] is None or len(record["tokens"]) != record["output_len"]:
            raise RuntimeError("Incomplete native request measurements")
    return {"rows": rows, "requests": metrics, "branch_launch": branch_launch}


def find_branch(replay_data, min_step):
    return next((row["step"] for row in replay_data["rows"] if row.get("eligible")
                 and row["step"] >= min_step and row["step"] < 56), None)


def validate(discovery, control, swap, branch):
    def strip_clock(row):
        return {k: v for k, v in row.items() if k != "batch_s"}

    streams = [{row["step"]: strip_clock(row) for row in arm["rows"]}
               for arm in (discovery, control, swap)]
    for step, original in streams[0].items():
        if step > branch:
            break
        base, treatment = (stream[step] for stream in streams[1:])
        if original != base:
            return "discovery and measured control differ before or at the branch"
        if step < branch:
            if base != treatment:
                return "admissions or normalized allocator state differ before the branch"
            continue
        for name in ("allocations", "admitted"):
            base.pop(name)
            treatment.pop(name)
        if base != treatment:
            return "ingress or normalized allocator state differs at the branch"
    control_row = next(row for row in control["rows"] if row["step"] == branch)
    swap_row = next(row for row in swap["rows"] if row["step"] == branch)
    older, shorter = (candidate[0] for candidate in control_row["options"])
    if control_row["admitted"][:1] != [older] or swap_row["admitted"][:1] != [shorter]:
        return "native scheduler did not grant the intended first positions"
    if control["requests"][shorter]["dispatch_step"] <= branch:
        return "the treatment did not advance the shorter request's first dispatch"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL,
                        help="Pinned Hugging Face repository or local copy of its snapshot")
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks", type=int, required=True)
    parser.add_argument("--seconds", type=float, default=900)
    parser.add_argument("--wall-step-ms", type=float,
                        help="After the matched branch, use this ms per planned step as a fixed release calendar")
    args = parser.parse_args()
    if args.wall_step_ms is not None and not 0 < args.wall_step_ms < 1000:
        parser.error("--wall-step-ms must be between 0 and 1000")
    local_model = Path(args.model).is_dir()
    if local_model:
        with (Path(args.model) / "model.safetensors").open("rb") as weights:
            if hashlib.file_digest(weights, "sha256").hexdigest() != MODEL_SHA256:
                parser.error("local weights do not match the pinned model revision")
    elif args.model != MODEL:
        parser.error("model must be the pinned Hugging Face repository or its local snapshot")
    trace = args.trace.read_bytes()
    if hashlib.sha256(trace).hexdigest() != TRACE_SHA256:
        parser.error("trace does not match the pinned Mooncake input")
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["VLLM_ENABLE_V1_MULTIPROCESSING"] = "0"
    os.environ.setdefault("VLLM_NO_USAGE_STATS", "1")
    import torch
    from vllm import LLM, __version__ as vllm_version

    state = {"collect": False}
    deadline = perf_counter() + args.seconds
    llm = LLM(model=args.model, revision=None if local_model else MODEL_REVISION,
              dtype="float16", scheduler_cls=make_trial_scheduler(state), skip_tokenizer_init=True,
              enforce_eager=True, enable_prefix_caching=True, enable_chunked_prefill=True,
              max_model_len=1536, max_num_batched_tokens=BUDGET, block_size=BLOCK, max_num_seqs=SLOTS,
              num_gpu_blocks_override=args.blocks, gpu_memory_utilization=.50, scheduling_policy="fcfs",
              async_scheduling=False, disable_log_stats=True, attention_backend="TRITON_ATTN",
              generation_config="vllm", seed=0)
    devices = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                                       "--format=csv,noheader"], text=True).strip()
    atomic_bytes(args.out / "run.json", json_bytes(dict(
        blocks=args.blocks, budget=BUDGET, slots=SLOTS, block_size=BLOCK,
        model_revision=MODEL_REVISION, weights_expected_sha256=MODEL_SHA256,
        weights_verified=local_model, vllm=vllm_version, torch=str(torch.__version__),
        cuda=torch.version.cuda, devices=devices, platform=platform(), trace_sha256=TRACE_SHA256,
        wall_step_ms=args.wall_step_ms,
        source_sha256={path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (
            Path(__file__), Path(make_scheduler.__code__.co_filename),
            Path(first_allocation.__code__.co_filename))})))
    for family in ("synthetic", "mooncake"):
        for seed in range(4):
            requests = workload(seed, trace if family == "mooncake" else None)
            # Production timing begins only after an excluded discovery replay.
            discovery = replay(llm, state, requests, None, 55, deadline)
            branch = find_branch(discovery, 8)
            compact_inputs = [dict(id=r.id, step=r.step, prompt_len=len(r.prompt), output=r.output)
                              for r in requests]
            if branch is None:
                atomic_bytes(args.out / f"{family}-{seed}-ineligible.json",
                             json_bytes(dict(family=family, seed=seed, branch=None, inputs=compact_inputs)))
                print(f"INELIGIBLE {family} {seed}", flush=True)
                continue
            for repeat, order in enumerate((("control", "swap"), ("swap", "control"))):
                arms = {}
                arm_start = perf_counter()
                for name in order:
                    arms[name] = replay(llm, state, requests, branch if name == "swap" else None,
                                        branch, deadline, args.wall_step_ms)
                problem = validate(discovery, arms["control"], arms["swap"], branch)
                row = dict(family=family, seed=seed, repeat=repeat, order=order, branch=branch, inputs=compact_inputs,
                           input_sha256=hashlib.sha256(json_bytes([asdict(r) for r in requests])).hexdigest(),
                           problem=problem, arms=arms, elapsed_s=perf_counter() - arm_start)
                atomic_bytes(args.out / f"{family}-{seed}-{repeat}.json", json_bytes(row))
                print(f"RECORDED {family} {seed} {repeat} step={branch} {problem or 'matched'}", flush=True)


if __name__ == "__main__":
    main()
