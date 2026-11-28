"""Trace the age of already-running work during saturated head waits in single-token replays."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import median
from zipfile import Path as ZipPath, ZipFile

from analyze_fairway import read_export
from audit_fairway_wait import check, read_rows
from fairway_lab import write_csv


def classify_case(case):
    meta = json.loads((case / "summary.json").read_text())
    requests = {r["request_id"]: r for r in read_rows(case / "requests.csv")}
    rank = {rid: (float(r["target_s"]), rid) for rid, r in requests.items()}
    steps = read_rows(case / "head-steps.csv")
    admissions = {}
    times = Counter()
    counts = Counter()
    target_wait = Counter()
    for step in steps:
        head = step["request_id"]
        waiting = json.loads(step["waiting_request_ids"])
        new = json.loads(step["admitted_request_ids"])
        for rid in new:
            admissions[rid] = set(waiting)
        start = float(step["scheduler_start_s"])
        prior = [rid for rid, r in requests.items()
                 if float(r["first_dispatch_s"]) < start < float(r["first_token_s"])]
        check(len(prior) == int(step["running_slots_before_waiting"]), "Running-set occupancy mismatch")
        duration = float(step["engine_step_end_s"]) - float(step["dispatch_s"])
        if step["event"] == "bypassed":
            counts["direct_bypass"] += 1
            times["direct_bypass"] += duration
            if int(step["total_scheduled_tokens"]) < int(step["scheduler_token_budget"]):
                counts["bypass_with_unused_tokens"] += 1
        if step["event"] != "running_used_budget":
            continue
        check(bool(prior) and not new and int(step["running_scheduled_tokens"]) ==
              int(step["scheduler_token_budget"]), "Unverified full-running batch")
        later = [rid for rid in prior if rank[rid] > rank[head]]
        check(all(head in admissions[rid] for rid in later), "Overtaken request missing at prior admission")
        if not later:
            origin = "older_only"
        elif len(later) < len(prior):
            origin = "mixed"
        elif all(rank[rid][0] == rank[head][0] for rid in later):
            origin = "later_only_tied_time"
        elif all(rank[rid][0] > rank[head][0] for rid in later):
            origin = "later_only_strict_time"
        else:
            origin = "later_only_tied_and_strict"
        counts[origin] += 1
        times[origin] += duration
        if origin.startswith("later_only"):
            target_wait[head] += duration
    totals = sum(float(r["head_running_budget_ms"]) / 1000 for r in requests.values())
    sources = ("older_only", "mixed", "later_only_tied_time", "later_only_strict_time", "later_only_tied_and_strict")
    check(isclose(sum(times[k] for k in sources), totals, abs_tol=1e-8), "Partition differs from replay")
    if meta["policy"] == "fcfs":
        check(sum(counts[k] for k in sources[1:]) == counts["direct_bypass"] == 0, "FCFS order mismatch")
    summary = {k: meta[k] for k in ("block", "offset", "time_scale", "repeat", "policy", "weight")}
    for k in (*sources, "direct_bypass"):
        summary[f"{k}_steps"] = counts[k]
        summary[f"{k}_s"] = times[k]
    summary["bypass_with_unused_tokens_steps"] = counts["bypass_with_unused_tokens"]
    return summary, requests, target_wait


def process(archives, out):
    summaries, paired, head_exposure, seen = [], [], [], set()
    protocol = None
    for path in sorted(archives):
        validated, _, _ = read_export(path)
        check(validated["config"]["sampling"]["max_tokens"] == 1, "Single-token completion is required")
        with ZipFile(path) as archive:
            root = ZipPath(archive)
            manifest = json.loads((root / "manifest.json").read_text())
            signature = (manifest["config_sha256"], manifest["source_sha256"], manifest["input_sha256"])
            check(protocol is None or protocol == signature, "Checkpoint configuration, inputs or sources disagree")
            protocol = signature
            cases = {}
            for case in sorted((root / "cases").iterdir(), key=lambda p: p.name):
                check(case.name not in seen, "Duplicate case")
                seen.add(case.name)
                result, requests, exposures = classify_case(case)
                summaries.append(result)
                meta = json.loads((case / "summary.json").read_text())
                cases[result["policy"], result["weight"]] = requests, exposures, meta["runtime_id"]
                for rid, r in requests.items():
                    head_exposure.append(dict(
                        **{k: result[k] for k in ("block", "offset", "time_scale", "repeat", "policy", "weight")},
                        request_id=rid, start_ms=float(r["start_ms"]), bypass_steps=int(r["head_bypasses"]),
                        reserved=r["reserved"], direct_bypass_ms=float(r["head_bypass_ms"]),
                        later_only_running_ms=1000 * exposures[rid], full_running_ms=float(r["head_running_budget_ms"]),
                    ))
            base, exposures, runtime = cases["fairway", 4]
            control = cases.get(("fcfs", 4))
            if control:
                check(runtime == control[2], "FCFS matched reference needs a common runtime")
                fcfs = control[0]
                check(base.keys() == fcfs.keys(), "Missing matched request")
                for rid, r in base.items():
                    other = fcfs[rid]
                    check(all(r[k] == other[k] for k in ("prompt_tokens", "raw_prompt_tokens", "target_s")),
                          "Different offered request")
                    paired.append(dict(block=result["block"], offset=result["offset"], time_scale=result["time_scale"],
                                       repeat=result["repeat"], request_id=rid, prompt_tokens=int(r["prompt_tokens"]),
                                       direct_bypass_ms=float(r["head_bypass_ms"]),
                                       later_only_running_ms=1000 * exposures[rid],
                                       fairway_minus_fcfs_start_ms=float(r["start_ms"]) - float(other["start_ms"]),
                                       fairway_minus_fcfs_ttft_ms=float(r["ttft_ms"]) - float(other["ttft_ms"])))
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "running-work-by-age.csv", summaries)
    write_csv(out / "head-exposure-by-request.csv", head_exposure)
    if paired:
        write_csv(out / "fcfs-matched-requests.csv", paired)
    fairway = [r for r in summaries if (r["policy"], r["weight"]) == ("fairway", 4)]
    for name in ("older_only", "mixed", "later_only_tied_time", "later_only_strict_time", "later_only_tied_and_strict", "direct_bypass"):
        print(f"{name}: {sum(r[name + '_steps'] for r in fairway)} steps, {sum(r[name + '_s'] for r in fairway):.3f} s")
    print("Bypasses with unused token budget:", sum(r["bypass_with_unused_tokens_steps"] for r in fairway))
    if paired:
        for label, cohort in (("long", [r for r in paired if r["prompt_tokens"] >= 2048]),
                              ("short", [r for r in paired if r["prompt_tokens"] < 2048])):
            print(label, len(cohort), "median same-ID Fairway minus FCFS start and TTFT (ms)",
                  *(round(median(r[k] for r in cohort), 1) for k in
                    ("fairway_minus_fcfs_start_ms", "fairway_minus_fcfs_ttft_ms")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    process(args.archives, args.out)
