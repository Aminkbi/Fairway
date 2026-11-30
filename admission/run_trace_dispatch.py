"""Repeat the paired CPU dispatch study with marked Mooncake ToolAgent arrivals."""

from __future__ import annotations

import argparse
from bisect import bisect_left
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import random
from statistics import fmean

from fairway_lab import TRACE_SHA256, TRACE_URL, verified_trace
from admission.dispatch_sim import Config, Request, Simulation
from admission.run_dispatch import Cell, HORIZONS, metric_effect, quantile, run_pair, write_csv


WINDOW_MS = 36_000
STRIDE_MS = 72_000
CLUSTER_MS = 216_000
SITE_WINDOWS_MS = ((6_000, 15_000), (15_000, 24_000), (24_000, 33_000))
# Offsets used by the archived Mooncake, pilot, paired and feasibility studies.
# Their windows contain eight warm-up rows and 48 measured rows.
ARCHIVED_OFFSETS = (0, 4_000, 8_000, 12_000, 12_320, 13_664, 16_000, 17_080, 18_648)
ARCHIVED_ROWS = 56
CELLS = (
    (Cell("trace_40kv", rate=0, kv=40), 50),
    (Cell("trace_96kv", rate=0, kv=96), 50),
    (Cell("trace_compressed", rate=0, kv=40), 100),
    (Cell("trace_locality", rate=0, kv=40, continuation="locality"), 50),
)
METRICS = (
    "first_token_area", "visible_first_token_area", "future_first_token_area",
    "visible_gain_whole_loss", "visible_whole_sign_disagreement", "completion_area",
    "other_first_token_area", "completed", "goodput", "goodput_tight", "preemptions",
    "hits", "pressure", "focal_dispatch", "focal_ttft", "older_ttft",
    "local_advance", "local_ttft_gain", "private_gain_system_loss", "opposite_ttft",
    "ttft_p95", "completion_p95", "tpot_mean", "tpot_p95", "first_token_gap", "drain",
)


def ceil_div(n: int, d: int) -> int:
    return (n + d - 1) // d


def replay_requests(rows, start_ms, step_ms):
    # A one-block match represents four full 512-token trace blocks.
    prefixes = {}
    mapped = []
    for index, row in enumerate(rows):
        hashes = tuple(row["hash_ids"][:4])
        shared = len(hashes) == 4 and row["input_length"] >= 2048
        key = hashes if shared else ("unique", index)
        prefix = prefixes.setdefault(key, len(prefixes))
        mapped.append(Request(
            ceil_div(row["timestamp"] - start_ms, step_ms),
            min(24, max(2, ceil_div(row["input_length"], 2048))),
            min(24, max(2, ceil_div(row["output_length"], 32))),
            prefix,
        ))
    return tuple(mapped)


def select_windows(rows):
    times = [row["timestamp"] for row in rows]
    for start in range(0, times[-1] - WINDOW_MS + 1, STRIDE_MS):
        lo = bisect_left(times, start)
        hi = bisect_left(times, start + WINDOW_MS)
        overlaps = [offset for offset in ARCHIVED_OFFSETS if lo < offset + ARCHIVED_ROWS and offset < hi]
        yield start, lo, hi, overlaps


def trace_checkpoints(sim, step_ms, masks):
    for site, (lower, upper) in enumerate(masks):
        start, end = ceil_div(lower, step_ms), ceil_div(upper, step_ms)
        while sim.now < start and sim.has_work():
            sim.step()
        while sim.now < end and sim.has_work():
            snapshot = sim.fork()
            decision = sim.step(observe=True)
            if decision is not None:
                yield site, snapshot, decision
                break


def summarize(pairs, n_bootstrap):
    # Nearby retained windows remain grouped in their fixed 216-second trace epoch.
    eligible = {}
    for row in pairs:
        key = (row["cell"], row["horizon"], row["window_start_ms"])
        eligible.setdefault(key, []).append(row)
    summary = []
    for cell, _ in CELLS:
        for horizon in HORIZONS:
            windows = [(t, sites) for (name, followup, t), sites in eligible.items()
                       if name == cell.name and followup == horizon]
            for metric in METRICS:
                by_epoch = {}
                site_count = 0
                for time, sites in windows:
                    values = [value for r in sites if (value := metric_effect(r, metric)) is not None]
                    if values:
                        by_epoch.setdefault(time // CLUSTER_MS, []).append(fmean(values))
                        site_count += len(values)
                if not by_epoch:
                    continue
                groups = list(by_epoch.values())
                observed = [value for group in groups for value in group]
                rng = random.Random(77587)
                refits = [fmean(value for group in rng.choices(groups, k=len(groups)) for value in group)
                          for _ in range(n_bootstrap)]
                summary.append({
                    "cell": cell.name, "horizon": horizon, "metric": metric,
                    "mean": fmean(observed), "low95": quantile(refits, .025), "high95": quantile(refits, .975),
                    "epochs": len(groups), "windows": len(observed), "sites": site_count,
                })
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, default=Path("toolagent_trace.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/admission"))
    parser.add_argument("--bootstrap", type=int, default=2000)
    args = parser.parse_args()
    if args.bootstrap < 1:
        parser.error("bootstrap must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    args.trace.parent.mkdir(parents=True, exist_ok=True)
    content = verified_trace(args.trace)
    rows = sorted((json.loads(line) for line in content.splitlines()), key=lambda row: row["timestamp"])
    mappings = list(select_windows(rows))
    measurements, workloads = [], []
    for cell, step_ms in CELLS:
        for start, lo, hi, overlaps in mappings:
            if overlaps or hi == lo:
                continue
            source = rows[lo:hi]
            requests = replay_requests(source, start, step_ms)
            sim = Simulation(requests, Config(kv=cell.kv))
            sites = 0
            for site, snapshot, decision in trace_checkpoints(sim, step_ms, SITE_WINDOWS_MS):
                sites += 1
                for result in run_pair(snapshot, decision, cell, start, site):
                    measurements.append({
                        **result, "window_start_ms": start, "first_trace_row": lo,
                        "trace_step_ms_scale": step_ms, "older_trace_row": lo + decision.older,
                        "focal_trace_row": lo + decision.shorter,
                    })
            sim.drain("fcfs")
            workloads.append({
                "cell": cell.name, "start_ms": start, "stop_ms": start + WINDOW_MS,
                "first_trace_row": lo, "next_trace_row": hi, "requests": len(requests),
                "sites": sites, "last_arrival": requests[-1].arrival, "drain": sim.now,
                "prompt_floor": sum(row["input_length"] <= 2048 for row in source),
                "prompt_cap": sum(row["input_length"] > 2048 * 24 for row in source),
                "output_floor": sum(row["output_length"] <= 32 for row in source),
                "output_cap": sum(row["output_length"] > 32 * 24 for row in source),
                "hits": sum(step.hits for _, step in sim.history),
                "preemptions": sum(step.preemptions for _, step in sim.history),
                "pressure": sum(step.pressure for _, step in sim.history),
            })
        print(f"{cell.name}: {sum(r['sites'] for r in workloads if r['cell'] == cell.name)} pairs", flush=True)

    outputs = {
        "trace-sim-pairs.csv.gz": measurements,
        "trace-sim-summary.csv": summarize(measurements, args.bootstrap),
        "trace-sim-workloads.csv": workloads,
    }
    for filename, items in outputs.items():
        write_csv(args.output / filename, items)
    meta = dict(
        trace_url=TRACE_URL, trace_sha256=TRACE_SHA256, rows=len(rows), bootstrap=args.bootstrap,
        window_ms=WINDOW_MS, stride_ms=STRIDE_MS, cluster_ms=CLUSTER_MS,
        site_windows_ms=SITE_WINDOWS_MS, excluded_archived_offsets=ARCHIVED_OFFSETS,
        excluded_rows_per_offset=ARCHIVED_ROWS, configurations=[
            {**asdict(cell), "rate": None, "trace_ms_per_time_unit": step_ms} for cell, step_ms in CELLS
        ],
        windows=[
            dict(start_ms=start, first_row=lo, next_row=hi, excluded_for_offset=overlaps)
            for start, lo, hi, overlaps in mappings
        ],
        sha256={name: sha256((args.output / name).read_bytes()).hexdigest() for name in outputs},
    )
    (args.output / "trace-sim-manifest.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()
