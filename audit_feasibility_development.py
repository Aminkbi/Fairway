"""Compare completed simulator development blocks with archived T4 counts."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import csv
from hashlib import sha256
import json
from pathlib import Path
from zipfile import Path as ZipPath, ZipFile

from fairway_lab import write_csv


ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def verified_read(path: Path | ZipPath, expected: str) -> str:
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != expected:
        raise ValueError(f"Invalid saved payload {path}")
    return payload.decode()


def archived_case(archive: Path | ZipPath, name: str, manifest: dict, input_sha: str, payload: str) -> str:
    case = archive / "cases" / name
    checkpoint = json.loads((case / "checkpoint.json").read_text())
    if (name not in manifest["completed_cases"]
            or checkpoint["input_sha256"] != input_sha
            or checkpoint["config_sha256"] != manifest["config_sha256"]
            or checkpoint["runtime_id"] not in manifest["runtimes"]):
        raise ValueError(f"Case does not belong to the complete archived block {case}")
    return verified_read(case / payload, checkpoint["files"][payload])


def targets(rows: list[dict]) -> str:
    return "|".join(row["head_id"] for row in rows if row["activated"])


def compare(results: Path) -> list[dict]:
    sim_dir = results / "feasibility" / "simulator-development"
    sim_manifest = json.loads((sim_dir / "manifest.json").read_text())
    simulated = {}
    with ExitStack() as stack:
        sim_root = sim_dir if (sim_dir / "cases").is_dir() else ZipPath(
            stack.enter_context(ZipFile(sim_dir / "blocks.zip")))
        for block in sim_manifest["blocks"]:
            offset, scale, repeat = (block[key] for key in ("offset", "time_scale", "repeat"))
            name = f"{offset}-{scale:g}-r{repeat}"
            runs = json.loads(verified_read(sim_root / "cases" / name / "block.json",
                                            sim_manifest["output_sha256"][name]))["runs"]
            simulated[offset, scale] = (repeat, runs)

    rows = []
    for study, reference in sim_manifest["saved_development"].items():
        archive = results / study
        manifest = json.loads(verified_read(archive / "manifest.json", reference["manifest_sha256"]))
        for block in manifest["expected_blocks"]:
            offset, scale, repeat = (block[key] for key in ("offset", "time_scale", "repeat"))
            sim_repeat, runs = simulated[offset, scale]
            input_sha = sim_manifest["input_sha256"][str(offset)]
            name = f"{offset}-{scale:g}-r{repeat}"
            with ExitStack() as stack:
                root = archive if (archive / "cases").is_dir() else ZipPath(stack.enter_context(
                    ZipFile(archive / f"fairway-{study.removeprefix('t4-')}-block-{block['block']:02d}.zip")))
                head_steps = archived_case(root, f"{name}-fairway-4", manifest, input_sha, "head-steps.csv")
                guarded = archived_case(root, f"{name}-fairway-guard-4", manifest, input_sha, "requests.csv")
            gpu_steps = list(csv.DictReader(head_steps.splitlines()))
            gpu_guard_targets = [row["request_id"] for row in csv.DictReader(guarded.splitlines())
                                 if row["reserved"] == "True"]
            sim_steps = runs["baseline"]["decisions"]
            sim_guard = runs["four_bypass"]["decisions"]
            sim_feasible = runs["feasibility"]["decisions"]
            rows.append(dict(
                offset=offset, time_scale=scale, sim_repeat=sim_repeat, archive=study,
                archive_block=block["block"], archive_repeat=repeat,
                sim_head_decisions=len(sim_steps), t4_head_decisions=len(gpu_steps),
                sim_bypass_steps=sum(row["bypassed"] for row in sim_steps),
                t4_bypass_steps=sum(row["event"] == "bypassed" for row in gpu_steps),
                sim_four_bypass_activations=sum(row["activated"] for row in sim_guard),
                t4_four_bypass_activations=len(gpu_guard_targets),
                sim_feasibility_activations=sum(row["activated"] for row in sim_feasible),
                sim_four_bypass_targets=targets(sim_guard), t4_four_bypass_targets="|".join(gpu_guard_targets),
                sim_feasibility_targets=targets(sim_feasible),
                default_head_and_admission_sequence_matches=[
                    (row["head_id"], [rid for rid, _ in row["admitted"]]) for row in sim_steps
                ] == [(row["request_id"], json.loads(row["admitted_request_ids"])) for row in gpu_steps],
            ))
    return sorted(rows, key=lambda row: (row["offset"], -row["time_scale"], row["archive_repeat"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_csv(args.out, compare(args.results))


if __name__ == "__main__":
    main()
