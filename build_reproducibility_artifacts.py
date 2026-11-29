"""Build portable analysis inputs from the local Fairway measurement archive."""

from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from analyze_fairway import read_export
from analyze_feasibility import config_from_disk, load_block
from fairway_paired_gpu import atomic_bytes, digest, json_bytes


PROFILE = ("gpu", "compute_capability", "gpu_memory_mib", "driver", "cuda", "torch", "vllm",
           "python", "machine", "scheduler_sha256", "triton", "nvidia-cuda-runtime-cu12",
           "nvidia-cudnn-cu12", "xformers")
PRIVATE = re.compile(rb'GPU-[0-9a-f]{8}|/(?:home|content|Users)/|[A-Za-z0-9._+-]+@(?:gmail|outlook|yahoo)\.|'
                     rb'colab\.research\.google\.com/drive|"(?:gpu_uuid|started_at_utc|origin_wall)"', re.I)


def load(path: Path) -> dict:
    return json.loads(path.read_bytes())


def privacy_check(name: str, data: bytes) -> None:
    if PRIVATE.search(data):
        raise ValueError(f"Private runtime metadata in {name}")


def write(path: Path, data: bytes) -> None:
    privacy_check(str(path.name), data)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_bytes(path, data)


def write_zip(path: Path, members: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    output = io.BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as bundle:
        for name, data in sorted(members.items()):
            privacy_check(name, name.encode() + b"\n" + data)
            info = ZipInfo(name)
            bundle.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    atomic_bytes(path, output.getvalue())


def runtimes(values: dict) -> tuple[dict, dict]:
    remap, sanitized = {}, {}
    allocations = sorted(values.items(), key=lambda item: item[1]["started_at_utc"])
    for index, (original, runtime) in enumerate(allocations, 1):
        if digest(json_bytes(runtime)) != original:
            raise ValueError("Source GPU runtime fingerprint mismatch")
        profile = {key: runtime["profile"][key] for key in PROFILE if key in runtime["profile"]}
        portable = dict(profile=profile, allocation=index)
        identifier = digest(json_bytes(portable))
        remap[original] = identifier
        sanitized[identifier] = portable
    return remap, sanitized


def summary_csv(raw: bytes, remap: dict) -> bytes:
    reader = csv.DictReader(io.StringIO(raw.decode()))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames)
    writer.writeheader()
    for row in reader:
        writer.writerow(dict(row, runtime_id=remap[row["runtime_id"]]))
    return output.getvalue().encode()


def timed_study(source: Path, out: Path) -> None:
    manifest = load(source / "manifest.json")
    remap, sanitized = runtimes(manifest["runtimes"])
    write(out / "manifest.json", json_bytes(dict(manifest, runtimes=sanitized)))
    write(out / "summary.csv", summary_csv((source / "summary.csv").read_bytes(), remap))
    archives = sorted(source.glob("fairway-*-block-*.zip"))
    if not manifest["complete"] or len(archives) != len(manifest["expected_blocks"]):
        raise ValueError(f"Incomplete study {source.name}")
    for path in archives:
        read_export(path)
        with ZipFile(path) as bundle:
            members = {name: bundle.read(name) for name in bundle.namelist()}
        header = json.loads(members["manifest.json"])
        header["runtimes"] = {remap[original]: sanitized[remap[original]] for original in header["runtimes"]}
        members["manifest.json"] = json_bytes(header)
        members["summary.csv"] = summary_csv(members["summary.csv"], remap)
        for name in [name for name in members if name.endswith("/checkpoint.json")]:
            checkpoint = json.loads(members[name])
            summary_name = name.replace("checkpoint.json", "summary.json")
            summary = json.loads(members[summary_name])
            checkpoint["runtime_id"] = summary["runtime_id"] = remap[checkpoint["runtime_id"]]
            members[summary_name] = json_bytes(summary)
            checkpoint["files"]["summary.json"] = digest(members[summary_name])
            members[name] = json_bytes(checkpoint)
        output = out / path.name
        write_zip(output, members)
        read_export(output)


def relative_runs(block: dict) -> None:
    for run in block["runs"].values():
        run.pop("origin_wall", None)


def feasibility_t4(source: Path, out: Path) -> None:
    config = config_from_disk()
    manifest = load(source / "manifest.json")
    remap, sanitized = runtimes(manifest["runtimes"])
    archives = []
    for row in manifest["completed_blocks"]:
        path = source / row["export"]
        block = load_block(path, config, False)
        with ZipFile(path) as bundle:
            header = json.loads(bundle.read("manifest.json"))
        if digest(path.read_bytes()) != row["archive_sha256"]:
            raise ValueError(f"Source export checksum mismatch for {path.name}")
        relative_runs(block)
        output = out / path.name
        raw_block = json_bytes(block)
        identifier = remap[header["runtime_id"]]
        header.update(runtime_id=identifier, runtime=sanitized[identifier], block_sha256=digest(raw_block))
        write_zip(output, {"block.json": raw_block, "manifest.json": json_bytes(header)})
        load_block(output, config, False)
        archives.append(dict(row, runtime_id=identifier, archive_sha256=digest(output.read_bytes())))

    partial = manifest["partial_block"].copy()
    path = source / partial["export"]
    if digest(path.read_bytes()) != partial["sha256"]:
        raise ValueError("Source partial export checksum mismatch")
    block = load_block(path, config, True)
    header = block["binding"]
    identifier = remap[header["runtime_id"]]
    header.update(runtime_id=identifier, runtime=sanitized[identifier])
    relative_runs(block)
    partial["raw_checkpoint"] = f"partial-{partial['block']:02d}.json"
    output = out / path.name
    write_zip(output, {partial["raw_checkpoint"]: json_bytes(block)})
    load_block(output, config, True)
    partial["sha256"] = digest(output.read_bytes())

    status = {key: manifest[key] for key in ("config_sha256", "conservatively_capped", "first_unverified_block",
              "max_usable_minutes", "missing_blocks", "protocol", "status", "unstarted_blocks")}
    status.update(completed_blocks=archives, partial_block=partial, runtimes=sanitized,
                  acquisition="Free Colab Tesla T4", stop_reason="Frozen 120-minute free GPU allocation limit")
    write(out / "manifest.json", json_bytes(status))


def copy(source: Path, out: Path, names: tuple[str, ...]) -> None:
    for name in names:
        write(out / name, (source / name).read_bytes())


def simulator(source: Path, out: Path, root: Path) -> None:
    original = load(source / "manifest.json")
    members = {}
    for name, sha in original["output_sha256"].items():
        relative = f"cases/{name}/block.json"
        data = (source / relative).read_bytes()
        if digest(data) != sha:
            raise ValueError(f"Source data mismatch in {source.name} {relative}")
        members[relative] = data
    for study, info in original["saved_development"].items():
        info["manifest_sha256"] = digest((root / study / "manifest.json").read_bytes())
    manifest = json_bytes(original)
    write(out / "manifest.json", manifest)
    members["manifest.json"] = manifest
    write_zip(out / "blocks.zip", members)


def build(source: Path, out: Path) -> None:
    timing_tables = ("paired-analysis.md", "ordering-check.csv", "queue-residence.csv",
                     "running-work-by-age.csv", "head-exposure-by-request.csv")
    for study in ("t4-paired", "t4-pilot-timing"):
        timed_study(source / study, out / study)
        copy(source / study, out / study, timing_tables)
    copy(source / "t4-paired", out / "t4-paired", ("fcfs-matched-requests.csv", "wait-components.png"))

    pilot = "t4-mooncake/colab-t4-mooncake-results.zip"
    read_export(source / pilot)
    with ZipFile(source / pilot) as bundle:
        write_zip(out / pilot, {name: bundle.read(name) for name in bundle.namelist()
                               if name.startswith("results/") and name.endswith((".csv", "manifest.json"))})
    read_export(out / pilot)
    copy(source / "t4-mooncake", out / "t4-mooncake", ("manifest.json", "summary.csv"))
    copy(source / "weight-sweep", out / "weight-sweep",
         ("cpu-flood.csv", "cpu-summary.csv", "gpu-manifest.json", "gpu-summary.csv", "gpu-steps.csv"))

    copy(source / "feasibility", out / "feasibility", ("window-features.json",))
    feasibility_t4(source / "feasibility/t4", out / "feasibility/t4")
    for label in ("development", "holdout"):
        name = f"feasibility/simulator-{label}"
        simulator(source / name, out / name, out)
    copy(source / "feasibility/simulator-development", out / "feasibility/simulator-development",
         ("archived-t4-agreement.csv",))
    for label in ("development", "holdout", "t4", "t4-partial-08"):
        name = f"feasibility/analysis-{label}"
        copy(source / name, out / name, ("paired-analysis.md", "blocks.csv", "pairs.csv", "policies.csv", "requests.csv"))

    files = sorted(path for path in out.rglob("*") if path.is_file() and path.name not in ("SHA256SUMS", "README.md"))
    inventory = "".join(f"{digest(path.read_bytes())}  {path.relative_to(out).as_posix()}\n" for path in files)
    write(out / "SHA256SUMS", inventory.encode())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("results"))
    parser.add_argument("--out", type=Path, default=Path("artifacts"))
    args = parser.parse_args()
    source, destination = args.source.resolve(), args.out.resolve()
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        parser.error("The portable artifact destination must be outside the source archive")
    build(args.source, args.out)


if __name__ == "__main__":
    main()
