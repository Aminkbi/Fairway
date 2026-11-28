"""Reconstruct queue residence and check elapsed wait against native scheduler snapshots."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from math import fsum, isclose
from pathlib import Path
from zipfile import Path as ZipPath, ZipFile

from fairway_lab import write_csv


def read_rows(path):
    with path.open("r", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def same_ms(actual, expected):
    return isclose(actual, expected, rel_tol=0, abs_tol=1e-6)


def audit_case(directory):
    requests = read_rows(directory / "requests.csv")
    steps = read_rows(directory / "head-steps.csv")
    meta = json.loads((directory / "summary.json").read_text())
    case = {k: meta[k] for k in ("block", "offset", "time_scale", "repeat", "policy", "weight")}
    ordered = sorted(requests, key=lambda r: (float(r["target_s"]), r["request_id"]))
    ids = [r["request_id"] for r in ordered]
    enqueued = {r["request_id"]: float(r["enqueued_s"]) for r in ordered}
    dispatch = {r["request_id"]: float(r["first_dispatch_s"]) for r in ordered}
    check(len(set(ids)) == len(ids), "Duplicate trace ID")
    check(list(enqueued.values()) == sorted(enqueued.values()), "Nonmonotone enqueue by age")

    # Once enqueued, no older request can arrive later within these locked trace windows.
    # Simultaneous admissions take effect together at the native scheduler return.
    latest_older = 0.0
    head_entry = {}
    for rid in ids:
        head_entry[rid] = min(dispatch[rid], max(enqueued[rid], latest_older))
        latest_older = max(latest_older, dispatch[rid])

    budget_ms, bypass_ms, later_bypass_ms = Counter(), Counter(), Counter()
    bypass_count, full_count, bypass_after_four = Counter(), Counter(), Counter()
    admitted_once = set()
    last_step = -1
    last_batch_end = 0.0
    last_remaining = []
    chunks = {r["request_id"]: int(r["first_chunk_tokens"]) for r in requests}
    for step in steps:
        start, end, returned = (float(step[k]) for k in
                                ("scheduler_start_s", "dispatch_s", "engine_step_end_s"))
        number = int(step["scheduler_step"])
        check(last_step < number and last_batch_end <= start <= end <= returned, "Invalid batch chronology")
        if last_remaining:
            check(number == last_step + 1, "Missing decision for a request still waiting")
        duration_ms = (returned - end) * 1000
        waiting = [rid for rid in ids if enqueued[rid] <= start < dispatch[rid]]
        check(waiting == json.loads(step["waiting_request_ids"]), "Queue snapshot mismatch")
        early = json.loads(step["admitted_request_ids"])
        check(set(early) == {r for r in waiting if dispatch[r] == end}, "Admission timestamps disagree")
        check(not admitted_once.intersection(early), "Repeated first dispatch")
        admitted_once.update(early)
        head = waiting[0]
        check(head == step["request_id"], "Age order mismatch")
        tokens = int(step["total_scheduled_tokens"])
        running = int(step["running_scheduled_tokens"])
        check(running + sum(chunks[rid] for rid in early) == tokens, "Scheduled token totals disagree")
        remaining = [rid for rid in waiting if rid not in early]
        last_step, last_batch_end, last_remaining = number, returned, remaining
        check((remaining[0] if remaining else "") == step["next_head_request_id"], "Next head mismatch")
        event = step["event"]
        if head in early:
            check(event == "started", "Head admission incorrectly classified")
        elif early:
            check(event == "bypassed" and head_entry[head] <= end, "Bypass classification mismatch")
            if bypass_count[head] >= 4:
                later_bypass_ms[head] += duration_ms
                bypass_after_four[head] += 1
            bypass_count[head] += 1
            bypass_ms[head] += duration_ms
        elif int(step["budget_before_waiting"]) == 0:
            check(event == "running_used_budget" and head_entry[head] <= end, "Budget classification mismatch")
            check(int(step["total_scheduled_tokens"]) == int(step["scheduler_token_budget"]),
                  "Scheduled work disagrees with budget exhaustion")
            full_count[head] += 1
            budget_ms[head] += duration_ms
        else:
            check(event in ("running_used_slots", "other_block"), "Unrecognized head outcome")
    check(set(ids) == admitted_once, "Missing first dispatch")

    rows = []
    for r in ordered:
        rid = r["request_id"]
        target = float(r["target_s"])
        ing = (enqueued[rid] - target) * 1000
        pre = (head_entry[rid] - enqueued[rid]) * 1000
        # Residual head residence is measured up to dispatch, less its two classified exposures.
        head_residence = (dispatch[rid] - head_entry[rid]) * 1000
        residual = fsum([head_residence, -budget_ms[rid], -bypass_ms[rid]])
        start_ms = float(r["start_ms"])
        recorded_pre = float(r["pre_head_ms"])
        check(pre + 1e-6 >= recorded_pre and residual >= -1e-6, "Overlapping head classifications")
        for component, value in (("head_bypass_ms", bypass_ms[rid]), ("head_running_budget_ms", budget_ms[rid]),
                                 ("ingest_lag_ms", ing), ("other_wait_ms", residual + pre - recorded_pre),
                                 ("start_ms", fsum([ing, pre, budget_ms[rid], bypass_ms[rid], residual]))):
            check(same_ms(float(r[component]), value), f"{rid} failed {component} reconciliation")
        check(int(r["head_bypasses"]) == bypass_count[rid]
              and int(r["head_running_full_steps"]) == full_count[rid], "Head step count mismatch")
        rows.append(dict(
            **case, request_id=rid, prompt_tokens=int(r["prompt_tokens"]), cached_tokens=int(r["cached_tokens"]),
            reserved=r["reserved"], target_s=target, enqueued_s=enqueued[rid], first_dispatch_s=dispatch[rid],
            pre_head_end_s=head_entry[rid], start_ms=start_ms, ingest_lag_ms=ing, pre_head_residence_ms=pre,
            head_running_budget_ms=budget_ms[rid], head_bypass_ms=bypass_ms[rid],
            head_other_ms=max(0.0, residual), bypass_steps=bypass_count[rid],
            bypass_steps_after_four=bypass_after_four[rid], bypass_ms_after_four=later_bypass_ms[rid],
        ))
    return rows


def run(archives, out):
    rows = []
    seen = set()
    for path in archives:
        with ZipFile(path) as archive:
            root = ZipPath(archive)
            manifest = json.loads((root / "manifest.json").read_text())
            for case in sorted((root / "cases").iterdir(), key=lambda x: x.name):
                check(case.name not in seen, f"Duplicate case {case.name}")
                seen.add(case.name)
                audited = audit_case(case)
                check(all(r["block"] == manifest["exported_block"] for r in audited), "Case in wrong block")
                rows.extend(audited)
    check(bool(rows), "No measured requests")
    out.parent.mkdir(parents=True, exist_ok=True)
    write_csv(out, rows)
    print(f"Audited {len(rows)} request trajectories across {len(seen)} cases. Results in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, default=Path("results/t4-paired/queue-residence.csv"))
    args = parser.parse_args()
    run(args.archives, args.out)
