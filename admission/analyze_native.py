"""Summarize completed, prefix-matched adjacent-swap trials."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
from collections import defaultdict
from math import isclose
from pathlib import Path
from statistics import mean


def collect(folder):
    pairs = []
    skipped = defaultdict(int)
    controls = defaultdict(list)
    for directory in sorted(folder.glob("kv-*")):
        manifest = json.loads((directory / "run.json").read_text())
        pair_files = set(directory.glob("*.json")) - {directory / "run.json"}
        for file in sorted(pair_files.union(directory.glob("*.json.gz"))):
            data = json.loads(gzip.decompress(file.read_bytes()) if file.suffix == ".gz" else file.read_bytes())
            if data["branch"] is None:
                skipped[f'{manifest["blocks"]} ineligible workload'] += 1
                continue
            if data["problem"]:
                skipped[f'{manifest["blocks"]} {data["problem"]}'] += 1
                continue
            verify_pair(data)
            row = compare(data)
            key = manifest["blocks"], data["family"], data["seed"], data["branch"]
            controls[key].append((data["repeat"], data["arms"]["control"]))
            pairs.append(dict(kv_blocks=key[0], family=key[1], seed=key[2], repeat=data["repeat"],
                              branch=key[3], **row))
    placebos = []
    for (blocks, family, seed, branch), arms in sorted(controls.items()):
        if len(arms) != 2:
            continue
        (_, first), (_, second) = sorted(arms)
        matched = schedule_signature(first) == schedule_signature(second)
        if not matched:
            skipped[f"{blocks} control repeats differ in allocation"] += 1
        placebo = dict(branch=branch, arms={"control": first, "swap": second})
        placebos.append(dict(kv_blocks=blocks, family=family, seed=seed, branch=branch, allocation_matched=matched,
                             **compare(placebo)))
    return pairs, skipped, placebos


def schedule_signature(arm):
    return [{key: val for key, val in row.items() if key != "batch_s"} for row in arm["rows"]]


def verify_pair(data):
    branch = data["branch"]
    control, treatment = (data["arms"][arm] for arm in ("control", "swap"))
    lhs = [row for row in schedule_signature(control) if row["step"] <= branch]
    rhs = [row for row in schedule_signature(treatment) if row["step"] <= branch]
    if not lhs or not rhs or lhs[-1]["step"] != branch or rhs[-1]["step"] != branch:
        raise ValueError("Missing scheduled branch")
    if lhs[:-1] != rhs[:-1]:
        raise ValueError("Native allocations, ingress or state diverged before the branch")
    left, right = lhs[-1], rhs[-1]
    for key in ("allocations", "admitted"):
        left.pop(key)
        right.pop(key)
    if left != right or not left["eligible"] or not left["cache"]:
        raise ValueError("The predecision scheduler and allocator state did not match")
    older, promoted = (candidate[0] for candidate in left["options"])
    c, s = (next(row for row in arm["rows"] if row["step"] == branch) for arm in (control, treatment))
    if c["admitted"][:1] != [older] or s["admitted"][:1] != [promoted]:
        raise ValueError("Native first admission did not reflect the intended swap")
    if control["requests"][promoted]["dispatch_step"] <= treatment["requests"][promoted]["dispatch_step"]:
        raise ValueError("The swap did not advance the focal dispatch")


def compare(data):
    control, treatment = (data["arms"][arm] for arm in ("control", "swap"))
    branch = data["branch"]
    step = next(s for s in control["rows"] if s["step"] == branch)
    older, shorter = (candidate[0] for candidate in step["options"])
    epochs = tuple(arm.get("branch_launch") or min(
        record["dispatch"] for record in arm["requests"].values() if record["dispatch_step"] == branch
    ) for arm in (control, treatment))
    groups = dict(focal=[], older=[], present_other=[], future=[], active=[], finished_before=[])
    prebranch_ttft_noise = 0.0
    for rid, left in control["requests"].items():
        right = treatment["requests"][rid]
        release = left.get("release_step", left["arrival_step"])
        if set(left) != set(right) or release != right.get("release_step", right["arrival_step"]):
            raise ValueError(f"Compared requests have different observed input keys or release schedules: {rid}")
        if release > branch and control.get("branch_launch") is not None:
            offered_left = left["arrival"] - epochs[0]
            offered_right = right["arrival"] - epochs[1]
            if not isclose(offered_left, offered_right, abs_tol=1e-12):
                raise ValueError(f"Future offered wall deadlines differ: {rid}")
        if len(left["tokens"]) != len(right["tokens"]) or len(left["tokens"]) < 2:
            raise ValueError(f"Incomplete or unequal output lengths: {rid}")

        def timings(record):
            ttft = (record["tokens"][0] - record["arrival"]) * 1000
            completion = (record["completion"] - record["arrival"]) * 1000
            tpot = (record["tokens"][-1] - record["tokens"][0]) * 1000 / (len(record["tokens"]) - 1)
            return ttft, completion, tpot

        if rid == shorter:
            group = "focal"
        elif rid == older:
            group = "older"
        elif release > branch:
            group = "future"
        elif left["completion_step"] < branch:
            group = "finished_before"
        elif left["dispatch_step"] < branch:
            group = "active"
        else:
            group = "present_other"
        lhs, rhs = timings(left), timings(right)
        ttft_change = rhs[0] - lhs[0]
        if left["tokens"][0] < epochs[0] and right["tokens"][0] < epochs[1]:
            prebranch_ttft_noise += ttft_change
            ttft_change = 0.0
        groups[group].append((ttft_change, rhs[1] - lhs[1], rhs[2] - lhs[2],
                              *(int(rhs[0] <= threshold and rhs[2] <= 20) -
                                int(lhs[0] <= threshold and lhs[2] <= 20)
                                for threshold in (75, 150))))
    totals = {}
    for group, values in groups.items():
        totals[f"{group}_n"] = len(values)
        for idx, name in enumerate(("ttft_ms", "completion_ms", "tpot_ms", "slo75", "slo150")):
            totals[f"{group}_{name}"] = sum(v[idx] for v in values)
    totals["visible_waiting_ttft_ms"] = sum(totals[f"{g}_ttft_ms"] for g in
                                          ("focal", "older", "present_other"))
    totals["present_at_risk_ttft_ms"] = totals["visible_waiting_ttft_ms"] + totals["active_ttft_ms"]
    totals["all_at_risk_ttft_ms"] = sum(totals[f"{g}_ttft_ms"] for g in groups if g != "finished_before")
    totals["prebranch_ttft_noise_ms"] = prebranch_ttft_noise
    totals["visible_vs_all_strict_sign_change"] = (
        totals["present_at_risk_ttft_ms"] * totals["all_at_risk_ttft_ms"] < 0)
    totals["focal_dispatch_change_steps"] = (treatment["requests"][shorter]["dispatch_step"] -
                                             control["requests"][shorter]["dispatch_step"])
    totals["preemptions_delta"] = (sum(len(r["preempted"]) for r in treatment["rows"]) -
                                   sum(len(r["preempted"]) for r in control["rows"]))
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    pairs, skipped, placebos = collect(args.runs)
    manifests = [json.loads(file.read_bytes()) for file in sorted(args.runs.glob("kv-*/run.json"))]
    clocks = {row.get("wall_step_ms") for row in manifests}
    if len(clocks) > 1:
        parser.error("analyze each release clock separately")
    clock = next(iter(clocks), None)
    release_note = ("The release clock counts scheduler steps." if clock is None else
                    f"Post-branch offered deadlines follow the same {clock:g} ms per planned step "
                    "calendar in both arms.")
    args.out.mkdir(parents=True, exist_ok=True)
    lines = ["# Native pilot summary", "",
             "Each recorded pair passed the prefix and first-divergence checks. The two execution "
             "orders for one workload are repeated measures. " + release_note,
             "", f"Matched pairs: {len(pairs)}. Planned pairs: 32.", ""]
    if skipped:
        for label, count in sorted(skipped.items()):
            lines.append(f"- {label} × {count}")
        lines.append("")
    if pairs:
        write_rows(args.out / "native-pairs.csv", pairs)
        by_workload = defaultdict(list)
        for row in pairs:
            by_workload[row["kv_blocks"], row["family"], row["seed"]].append(row)
        lines.extend(["| KV blocks | Workload | Repeats | Focal TTFT Δ (ms) | Visible waiting TTFT Δ "
                      "(request-ms) | Future TTFT Δ (request-ms) | All at-risk TTFT Δ (request-ms) |",
                      "| ---: | --- | ---: | ---: | ---: | ---: | ---: |"])
        for (kv, family, seed), rows in sorted(by_workload.items()):
            columns = ("focal_ttft_ms", "visible_waiting_ttft_ms", "future_ttft_ms", "all_at_risk_ttft_ms")
            summaries = [f"{mean(r[name] for r in rows):+.2f}" for name in columns]
            lines.append(f"| {kv} | {family} {seed} | {len(rows)} | " + " | ".join(summaries) + " |")
        if placebos:
            write_rows(args.out / "native-control-repeats.csv", placebos)
            n_matched = sum(row["allocation_matched"] for row in placebos)
            lines.extend(["", f"Allocation-matched repeated controls: {n_matched} of {len(placebos)}.",
                          "These comparisons use the baseline policy in both execution orders. "
                          "They measure replay variability under the pilot's release calendar."])
    else:
        lines.append("The available files contain zero matched trials.")
    (args.out / "native-summary.md").write_text("\n".join(lines) + "\n")


def write_rows(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
