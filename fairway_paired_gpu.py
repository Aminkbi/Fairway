"""Run the locked paired Mooncake experiment on one Tesla T4."""

from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import inspect
import io
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from importlib.metadata import distributions, version
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fairway_gpu import DEFAULT_MODEL, DEFAULT_REVISION, GUARD_AFTER, PINNED_VLLM, Experiment, make_scheduler
from fairway_lab import TRACE_SHA256, TRACE_URL, verified_trace
from fairway_trace_gpu import Request, read_windows, replay, summarize

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "fairway_paired_config.json"
CONFIG_SHA256 = "4dd4f430514ec4db183a792b405a57e7d26ec94115f1636ea51d6ace77129292"
SOURCES = ("fairway_lab.py", "fairway_gpu.py", "fairway_trace_gpu.py", "fairway_paired_gpu.py")
PAYLOADS = ("requests.csv", "head-steps.csv", "admissions.csv", "wait-intervals.csv", "summary.json")
CHECKPOINT = "checkpoint.json"
PACKAGE_KEY = re.compile(r"[-_.]+")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def load_config() -> dict:
    raw = CONFIG_PATH.read_bytes()
    if digest(raw) != CONFIG_SHA256:
        raise ValueError("The paired config differs from the locked protocol")
    config = json.loads(raw)
    bindings = dict(
        model=DEFAULT_MODEL, model_revision=DEFAULT_REVISION, vllm=PINNED_VLLM,
        trace_url=TRACE_URL, trace_sha256=TRACE_SHA256, guard_after=GUARD_AFTER,
    )
    if any(config[key] != value for key, value in bindings.items()):
        raise ValueError("The pilot source does not match the locked paired config")
    return config


@dataclass(frozen=True)
class Case:
    block: int
    offset: int
    time_scale: float
    repeat: int
    policy: str
    weight: int
    order: int

    @property
    def name(self) -> str:
        return f"{self.offset}-{self.time_scale:g}-r{self.repeat}-{self.policy}-{self.weight}"


def make_plan(config: dict) -> list[dict]:
    conditions = [(offset, scale) for offset in config["offsets"] for scale in config["time_scales"]]
    blocks = []
    for repeat, indexes in enumerate((range(len(conditions)), reversed(range(len(conditions)))), 1):
        for index in indexes:
            offset, scale = conditions[index]
            order = config["first_repeat_policy_order"][index]
            blocks.append(dict(
                block=len(blocks) + 1, offset=offset, time_scale=scale, repeat=repeat,
                policy_order=[config["policies"][i] for i in (order if repeat == 1 else reversed(order))],
            ))
    if {block["repeat"] for block in blocks} != set(range(1, config["repeats"] + 1)):
        raise ValueError("The paired block plan does not match the locked repeat count")
    return blocks


def cases_in(block: dict) -> list[Case]:
    return [
        Case(block["block"], block["offset"], block["time_scale"], block["repeat"], policy, weight, order)
        for order, (policy, weight) in enumerate(block["policy_order"], 1)
    ]


def input_digest(requests: list[Request]) -> str:
    sha = hashlib.sha256()
    for request in requests:
        sha.update(json_bytes(asdict(request)))
    return sha.hexdigest()


def atomic_bytes(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def csv_bytes(rows: list[dict]) -> bytes:
    if not rows:
        return b""
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode()


def require_t4() -> dict:
    fields = ("name", "uuid", "driver_version", "memory.total")
    try:
        result = subprocess.run(
            ["nvidia-smi", f"--query-gpu={','.join(fields)}", "--format=csv,noheader,nounits"],
            check=True, capture_output=True, text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("A single Tesla T4 CUDA runtime is required") from exc
    devices = list(csv.reader(result.stdout.splitlines(), skipinitialspace=True))
    if len(devices) != 1 or len(devices[0]) != len(fields) or devices[0][0] != "Tesla T4":
        observed = ", ".join(row[0] for row in devices if row) or "no NVIDIA GPU"
        raise RuntimeError(f"A single Tesla T4 is required. nvidia-smi reports {observed}.")
    return dict(zip(fields, devices[0], strict=True))


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def runtime_info(config: dict, device: dict) -> dict:
    if version("vllm") != config["vllm"]:
        raise RuntimeError(f"Install vllm=={config['vllm']} before the paired run")
    os.environ["VLLM_ENABLE_V1_MULTIPROCESSING"] = "0"
    import torch
    from vllm.v1.core.sched.scheduler import Scheduler

    if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise RuntimeError("PyTorch must see exactly one CUDA device")
    gpu = torch.cuda.get_device_name(0)
    capability = list(torch.cuda.get_device_capability(0))
    if gpu != config["gpu"] or capability != [7, 5]:
        raise RuntimeError(f"PyTorch reports {gpu} with compute capability {capability}")
    packages = dict(sorted(
        (PACKAGE_KEY.sub("-", dist.metadata["Name"]).lower(), dist.version)
        for dist in distributions() if dist.metadata["Name"]
    ))
    profile = dict(
        gpu=gpu, compute_capability=capability, gpu_memory_mib=int(device["memory.total"]),
        driver=device["driver_version"], cuda=torch.version.cuda, torch=str(torch.__version__),
        vllm=packages["vllm"], python=platform.python_version(), machine=platform.machine(),
        scheduler_sha256=digest(inspect.getsource(Scheduler.schedule).encode()),
    )
    for name in ("triton", "nvidia-cuda-runtime-cu12", "nvidia-cudnn-cu12", "xformers"):
        if name in packages:
            profile[name] = packages[name]
    flags = ("CUDA_VISIBLE_DEVICES", "VLLM_ENABLE_V1_MULTIPROCESSING", "VLLM_ATTENTION_BACKEND",
             "VLLM_USE_V1", "VLLM_HASH_SEED", "PYTHONHASHSEED")
    return dict(
        profile=profile, gpu_uuid=device["uuid"], os=platform.platform(), started_at_utc=timestamp(),
        environment={name: os.environ[name] for name in flags if name in os.environ},
        packages=packages,
    )


def start_engine(config: dict):
    from vllm import LLM, SamplingParams

    experiment = Experiment()
    experiment.record_waiting = True
    experiment.budget = config["budget"]
    experiment.reserve_tokens = config["reserve_tokens"]
    engine = LLM(
        model=config["model"], revision=config["model_revision"], dtype=config["dtype"],
        scheduler_cls=make_scheduler(experiment), skip_tokenizer_init=True, enforce_eager=True,
        enable_prefix_caching=True, enable_chunked_prefill=True,
        max_num_batched_tokens=config["budget"], block_size=config["block_size"],
        max_num_seqs=config["max_num_seqs"], max_model_len=config["max_prompt_tokens"] + 1,
        gpu_memory_utilization=config["gpu_memory_utilization"], scheduling_policy="fcfs",
        async_scheduling=False, disable_log_stats=True, attention_backend=config["attention_backend"],
    )
    return engine, SamplingParams(**config["sampling"]), experiment


class Run:
    def __init__(self, out: Path, config: dict, blocks: list[dict], windows: dict[int, list[Request]]):
        self.out = out
        self.warmup = config["warmup_per_policy"]
        self.windows = windows
        self.cases = [case for block in blocks for case in cases_in(block)]
        self.bindings = dict(
            schema_version=1, config=config, config_sha256=CONFIG_SHA256, expected_blocks=blocks,
            source_sha256={name: digest((ROOT / name).read_bytes()) for name in SOURCES},
            input_sha256={str(offset): input_digest(requests) for offset, requests in windows.items()},
        )
        self.runtimes: dict[str, dict] = {}
        self.completed: dict[str, dict] = {}
        self.read_manifest(out / "manifest.json")

    def add_runtime(self, runtime_id: str, runtime: dict) -> None:
        if runtime_id != digest(json_bytes(runtime)) or runtime["profile"]["gpu"] != self.bindings["config"]["gpu"]:
            raise ValueError("Invalid runtime fingerprint")
        if self.runtimes and runtime["profile"] != next(iter(self.runtimes.values()))["profile"]:
            raise ValueError("Runtime profile changed. Use another output directory for a fresh paired run.")
        self.runtimes[runtime_id] = runtime

    def check_manifest(self, manifest: dict) -> None:
        for key, value in self.bindings.items():
            if manifest.get(key) != value:
                raise ValueError(f"Incompatible checkpoint manifest field: {key}")
        for runtime_id, runtime in manifest["runtimes"].items():
            self.add_runtime(runtime_id, runtime)

    def read_manifest(self, path: Path) -> None:
        if path.exists():
            self.check_manifest(json.loads(path.read_bytes()))

    def manifest(self) -> dict:
        runtimes = self.runtimes
        return dict(
            **self.bindings, runtimes=runtimes,
            environment=next(iter(runtimes.values()))["profile"] if runtimes else None,
            complete=len(self.completed) == len(self.cases),
            completed_cases=[case.name for case in self.cases if case.name in self.completed],
        )

    def persist(self) -> None:
        atomic_bytes(self.out / "manifest.json", json_bytes(self.manifest()))
        if self.completed:
            rows = [self.completed[case.name] for case in self.cases if case.name in self.completed]
            atomic_bytes(self.out / "summary.csv", csv_bytes(rows))

    def validate_case(self, case: Case, read) -> tuple[dict, dict[str, bytes]]:
        files = {name: read(name) for name in (*PAYLOADS, CHECKPOINT)}
        checkpoint = json.loads(files[CHECKPOINT])
        summary = json.loads(files["summary.json"])
        runtime_id = checkpoint["runtime_id"]
        expected = dict(
            case=asdict(case), runtime_id=runtime_id, config_sha256=CONFIG_SHA256,
            source_sha256=self.bindings["source_sha256"],
            input_sha256=self.bindings["input_sha256"][str(case.offset)],
            files={name: digest(files[name]) for name in PAYLOADS},
        )
        if checkpoint != expected or runtime_id not in self.runtimes:
            raise ValueError("Checkpoint identity, runtime fingerprint or payload hashes disagree")
        if any(summary.get(key) != value for key, value in asdict(case).items()) or summary.get("runtime_id") != runtime_id:
            raise ValueError("Case summary disagrees with the checkpoint")
        records = list(csv.DictReader(io.StringIO(files["requests.csv"].decode())))
        measured = self.windows[case.offset][self.warmup:]
        if len(records) != len(measured) or summary.get("requests") != len(measured):
            raise ValueError("Checkpoint is missing measured requests")
        for row, request in zip(records, measured, strict=True):
            if (row["request_id"], int(row["raw_prompt_tokens"]), int(row["prompt_tokens"]), row["clipped"],
                    float(row["target_s"])) != (
                    request.request_id, request.raw_tokens, len(request.token_ids), str(request.clipped),
                    request.offset_s * case.time_scale):
                raise ValueError("Checkpoint does not use the locked measured trace inputs")
        return summary, files

    def load_cases(self) -> None:
        known = {case.name for case in self.cases}
        for path in (self.out / "cases").iterdir():
            if path.name.startswith("."):
                continue
            if path.name not in known or not path.is_dir():
                raise ValueError(f"Unexpected checkpoint path: {path}")
        for case in self.cases:
            path = self.out / "cases" / case.name
            if path.exists():
                try:
                    self.completed[case.name], _ = self.validate_case(case, lambda name: (path / name).read_bytes())
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    raise ValueError(f"Invalid checkpoint at {path}: {exc}") from exc

    def install_case(self, case: Case, payloads: dict[str, bytes]) -> None:
        target = self.out / "cases" / case.name
        summary, files = self.validate_case(case, payloads.__getitem__)
        if target.exists():
            if any((target / name).read_bytes() != data for name, data in files.items()):
                raise ValueError(f"Conflicting measurements for {case.name}")
        else:
            with tempfile.TemporaryDirectory(dir=target.parent, prefix=".pending-") as staged:
                path = Path(staged) / case.name
                path.mkdir()
                for name, data in files.items():
                    atomic_bytes(path / name, data)
                path.rename(target)
        self.completed[case.name] = summary
        self.persist()

    def save_case(self, case: Case, runtime_id: str, summary: dict, tables: dict[str, list[dict]]) -> None:
        files = {name: csv_bytes(rows) for name, rows in tables.items()}
        files["summary.json"] = json_bytes(summary)
        files[CHECKPOINT] = json_bytes(dict(
            case=asdict(case), runtime_id=runtime_id, config_sha256=CONFIG_SHA256,
            source_sha256=self.bindings["source_sha256"],
            input_sha256=self.bindings["input_sha256"][str(case.offset)],
            files={name: digest(files[name]) for name in PAYLOADS},
        ))
        self.install_case(case, files)

    def import_block(self, archive: Path) -> None:
        with ZipFile(archive) as bundle:
            manifest = json.loads(bundle.read("manifest.json"))
            self.check_manifest(manifest)
            block = next((block for block in self.bindings["expected_blocks"]
                          if block["block"] == manifest.get("exported_block")), None)
            if block is None:
                raise ValueError(f"{archive} does not identify a known paired block")
            block_cases = cases_in(block)
            expected = {"manifest.json", "summary.csv"} | {
                f"cases/{case.name}/{name}" for case in block_cases for name in (*PAYLOADS, CHECKPOINT)
            }
            names = bundle.namelist()
            if len(names) != len(expected) or set(names) != expected:
                raise ValueError(f"{archive} does not contain the expected block files")
            validated = []
            for case in block_cases:
                _, files = self.validate_case(case, lambda name: bundle.read(f"cases/{case.name}/{name}"))
                path = self.out / "cases" / case.name
                if path.exists() and any((path / name).read_bytes() != data for name, data in files.items()):
                    raise ValueError(f"Conflicting measurements for {case.name} in {archive}")
                validated.append((case, files))
            for case, files in validated:
                self.install_case(case, files)

    def export_block(self, block: dict) -> Path:
        block_cases = cases_in(block)
        path = self.out / f"fairway-paired-block-{block['block']:02d}.zip"
        with tempfile.TemporaryDirectory(dir=self.out, prefix=".export-") as directory:
            staging = Path(directory) / path.name
            with ZipFile(staging, "w", compression=ZIP_DEFLATED) as bundle:
                bundle.writestr("manifest.json", json_bytes(dict(self.manifest(), exported_block=block["block"])))
                bundle.writestr("summary.csv", csv_bytes([self.completed[case.name] for case in block_cases]))
                for case in block_cases:
                    for name in (*PAYLOADS, CHECKPOINT):
                        relative = Path("cases") / case.name / name
                        bundle.write(self.out / relative, relative.as_posix())
            staging.replace(path)
        return path


def run_blocks(run: Run, config: dict, blocks: list[dict], verify_only: bool) -> None:
    gpu_state = None
    for block in blocks:
        cases = cases_in(block)
        missing = [case for case in cases if case.name not in run.completed]
        if verify_only:
            continue
        if missing and gpu_state is None:
            runtime = runtime_info(config, require_t4())
            runtime_id = digest(json_bytes(runtime))
            run.add_runtime(runtime_id, runtime)
            run.persist()
            gpu_state = start_engine(config)
        if missing:
            llm, params, experiment = gpu_state
            for case in missing:
                print(f"START block={case.block} order={case.order} {case.name}", flush=True)
                records = replay(
                    llm, params, experiment, run.windows[case.offset], run.warmup, case.policy,
                    case.weight, case.time_scale, config["case_timeout_seconds"],
                )
                summary = dict(
                    **asdict(case), runtime_id=runtime_id, **summarize(records, config["budget"]),
                )
                run.save_case(case, runtime_id, summary, {
                    "requests.csv": records,
                    "head-steps.csv": experiment.head_events,
                    "admissions.csv": experiment.events,
                    "wait-intervals.csv": experiment.wait_intervals,
                })
                print("RESULT " + json.dumps(summary), flush=True)
        path = run.export_block(block)
        print("EXPORT_READY " + str(path.resolve()), flush=True)
    print(f"{'VERIFIED' if verify_only else 'CHECKPOINTED'} {len(run.completed)}/{len(run.cases)} cases",
          flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, default=Path("toolagent_trace.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("results/t4-paired"))
    parser.add_argument("--blocks", type=int, nargs="+", help="Run only the selected locked block numbers")
    parser.add_argument("--resume-zip", type=Path, nargs="+", default=[], help="Import validated block ZIPs")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="Print the locked run plan without using CUDA")
    mode.add_argument("--preflight", action="store_true", help="Check the T4 allocation without installing dependencies")
    mode.add_argument("--verify-only", action="store_true", help="Validate stored cases and any imported ZIPs without CUDA")
    args = parser.parse_args()
    config = load_config()
    plan = make_plan(config)
    if args.plan:
        print(json.dumps(dict(config=config, config_sha256=CONFIG_SHA256, expected_blocks=plan), indent=2))
        return
    if args.preflight:
        print(json.dumps(require_t4()))
        return
    if args.blocks and not set(args.blocks) <= {block["block"] for block in plan}:
        parser.error("--blocks must contain block numbers from --plan")
    blocks = [block for block in plan if not args.blocks or block["block"] in args.blocks]
    if not args.verify_only:
        require_t4()
    windows = read_windows(
        verified_trace(args.trace), tuple(config["offsets"]), config["requests_per_window"],
        config["warmup_per_policy"], config["length_divisor"], config["max_prompt_tokens"],
    )
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (args.out / "cases").mkdir(exist_ok=True)
        run = Run(args.out, config, plan, windows)
        run.load_cases()
        for archive in args.resume_zip:
            run.import_block(archive)
        run.persist()
        run_blocks(run, config, blocks, args.verify_only)


if __name__ == "__main__":
    main()
