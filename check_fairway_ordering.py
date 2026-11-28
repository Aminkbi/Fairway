"""Compare Fairway/4 and Guard/4 ordering and quantify ties in exported T4 blocks."""

import argparse
from collections import Counter
import json
from math import fsum
from pathlib import Path
from zipfile import Path as ZipPath, ZipFile

from analyze_fairway import BASELINE, read_csv, read_export, workload
from fairway_lab import write_csv

GUARD = ("fairway-guard", 4)
ADMISSION_FIELDS = ("external_request_id", "scheduler_step", "cached_tokens", "first_chunk_tokens",
                    "budget_before_waiting", "head_bypasses", "reserved")
HEAD_FIELDS = ("scheduler_step", "request_id", "event", "budget_before_waiting", "total_scheduled_tokens",
               "running_slots_before_waiting", "next_head_request_id", "waiting_request_ids",
               "admitted_request_ids")


def signatures(rows, fields):
    return [tuple(row[name] for name in fields) for row in rows]


def tie_exposure(case, head_steps, prefix):
    targets = {rid: float(row["target_s"]) for rid, row in case.requests.items()}
    counts = Counter()
    seconds = {"equal_target_only": [], "contains_strictly_later_target": []}
    for step in head_steps:
        if step["event"] != "bypassed":
            continue
        head = step["request_id"]
        admitted = json.loads(step["admitted_request_ids"])
        if not admitted or any((targets[rid], rid) <= (targets[head], head) for rid in admitted):
            raise ValueError(f"Invalid bypass ordering for {case.key.suffix}/{head}")
        same = sum(targets[rid] == targets[head] for rid in admitted)
        later = len(admitted) - same
        bucket = "contains_strictly_later_target" if later else "equal_target_only"
        counts[bucket] += 1
        counts["equal_target_admissions"] += same
        counts["strictly_later_target_admissions"] += later
        seconds[bucket].append(float(step["engine_step_end_s"]) - float(step["dispatch_s"]))

    return {
        f"{prefix}_bypass_steps": sum(counts[bucket] for bucket in seconds),
        f"{prefix}_bypass_s": fsum(fsum(spans) for spans in seconds.values()),
        **{f"{prefix}_{bucket}_bypass_steps": counts[bucket] for bucket in seconds},
        **{f"{prefix}_{bucket}_bypass_s": fsum(spans) for bucket, spans in seconds.items()},
        **{f"{prefix}_{kind}_admissions": counts[f"{kind}_admissions"]
           for kind in ("equal_target", "strictly_later_target")},
    }


def compare(path):
    manifest, expected, cases = read_export(path)
    protocol = (manifest["config_sha256"], manifest["source_sha256"], manifest["input_sha256"], expected)
    by_treatment = {case.key.treatment: case for case in cases.values()}
    base, guard = (by_treatment[policy] for policy in (BASELINE, GUARD))
    if base.key.block != guard.key.block or workload(base) != workload(guard):
        raise ValueError(f"Fairway/4 and Guard/4 do not share the offered workload in {path}")

    with ZipFile(path) as archive:
        manifests = [name for name in archive.namelist() if name.rsplit("/", 1)[-1] == "manifest.json"]
        root = ZipPath(archive, manifests[0].removesuffix("manifest.json")) / "cases"
        base_admit, guard_admit = (read_csv(root / case.key.suffix / "admissions.csv") for case in (base, guard))
        base_head, guard_head = (read_csv(root / case.key.suffix / "head-steps.csv") for case in (base, guard))

    return protocol, dict(
        block=manifest["exported_block"], offset=base.key.offset, time_scale=base.key.scale, repeat=base.key.repeat,
        same_runtime=base.runtime == guard.runtime,
        same_admission_order=signatures(base_admit, ("external_request_id",))
        == signatures(guard_admit, ("external_request_id",)),
        same_admission_schedule=signatures(base_admit, ADMISSION_FIELDS) == signatures(guard_admit, ADMISSION_FIELDS),
        same_head_schedule=signatures(base_head, HEAD_FIELDS) == signatures(guard_head, HEAD_FIELDS),
        fairway_reserved_starts=base.summary["guards"], guard_reserved_starts=guard.summary["guards"],
        **tie_exposure(base, base_head, "fairway"), **tie_exposure(guard, guard_head, "guard"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+", help="Exported block ZIPs from one protocol")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        protocol, rows = None, {}
        for path in args.archives:
            observed, row = compare(path)
            if protocol is not None and observed != protocol:
                raise ValueError("Supply block exports from one protocol per invocation")
            if row["block"] in rows:
                raise ValueError(f"Repeated block {row['block']}")
            protocol = observed
            rows[row["block"]] = row
        args.out.parent.mkdir(parents=True, exist_ok=True)
        write_csv(args.out, (rows[block] for block in sorted(rows)))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
