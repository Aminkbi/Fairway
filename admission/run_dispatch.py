"""Run controlled first-dispatch swaps and publish arm data and block estimates."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
import csv
import gzip
from hashlib import sha256
from io import TextIOWrapper
import json
from pathlib import Path
import random
from statistics import fmean

from admission.dispatch_sim import Config, Decision, Simulation, workload


SEED_START = 97100
WORKLOAD_END = 288
WINDOWS = ((32, 96), (96, 160), (160, 224))
HORIZONS = (8, 32, 128, "drain")
BASE_METRICS = (
    "completion_area", "first_token_area", "first_token_long_area",
    "first_token_short_area", "other_completion_area", "other_first_token_area",
    "future_first_token_area", "visible_first_token_area",
    "visible_gain_whole_loss", "visible_whole_sign_disagreement",
    "completed", "goodput", "goodput_tight", "work", "hits", "pressure", "preemptions",
)
DRAIN_METRICS = (
    "ttft_p95", "completion_p95", "tpot_mean", "tpot_p95", "long_ttft_mean", "short_ttft_mean",
    "drain", "first_token_gap",
)
PAIR_METRICS = (
    "focal_dispatch", "focal_ttft", "older_ttft", "focal_completion", "older_completion",
    "local_advance", "local_ttft_gain", "opposite_ttft", "private_gain_other_loss",
    "private_gain_system_loss", "ttft_improved_completion_harmed",
)


@dataclass(frozen=True)
class Cell:
    name: str
    rate: float
    kv: int
    reuse: bool = True
    pattern: str = "poisson"
    continuation: str = "fcfs"
    variable_step: bool = False
    continuation_kv: int | None = None


CELLS = (
    Cell("moderate_tight", 0.32, 24),
    Cell("high_tight", 0.52, 24),
    Cell("moderate_roomy", 0.32, 96),
    Cell("high_roomy", 0.52, 96),
    Cell("high_mid_kv", 0.52, 40),
    Cell("high_no_reuse", 0.52, 24, reuse=False),
    Cell("high_bursty", 0.52, 24, pattern="bursty"),
    Cell("high_locality_continuation", 0.52, 24, continuation="locality"),
    Cell("high_expanded_continuation", 0.52, 24, continuation_kv=96),
    Cell("high_variable_timing", 0.26, 24, variable_step=True),
)


def quantile(values, q):
    if not values:
        raise ValueError("Quantile requires data")
    order = sorted(values)
    index = (len(order) - 1) * q
    lower = int(index)
    higher = min(lower + 1, len(order) - 1)
    return order[lower] + (index - lower) * (order[higher] - order[lower])


def checkpoints(sim: Simulation):
    """Take the first eligible decision per fixed calendar window."""
    for low, high in WINDOWS:
        while sim.now < low and sim.has_work():
            sim.step()
        while sim.now < high and sim.has_work():
            snapshot = sim.fork()
            decision = sim.step(observe=True)
            if decision is not None:
                yield snapshot, decision
                break


def measure(sim: Simulation, snapshot: Simulation, decision: Decision, horizon) -> dict:
    at = sim.now if horizon == "drain" else sim.history[0][0] + horizon
    start = sim.history[0][0]
    metrics = dict.fromkeys(BASE_METRICS, 0)
    work = [step for time, step in sim.history if time < at]
    for key in ("work", "hits", "pressure", "preemptions"):
        metrics[key] = sum(getattr(step, key) for step in work)
    durations = {"ttft": [], "completion": [], "tpot": []}
    long_ttft, short_ttft = [], []
    for rid, (request, record) in enumerate(zip(sim.requests, sim.records)):
        if snapshot.records[rid].finish is not None or request.arrival >= at:
            continue
        if record.finish is None or record.first is None:
            raise RuntimeError("Drain lost a request")
        arrival = max(request.arrival, start)
        completion_area = max(0, min(at, record.finish) - arrival)
        first_area = max(0, min(at, record.first) - arrival)
        metrics["completion_area"] += completion_area
        metrics["first_token_area"] += first_area
        metrics["first_token_long_area" if request.prompt >= 7 else "first_token_short_area"] += first_area
        if rid != decision.shorter:
            metrics["other_completion_area"] += completion_area
            metrics["other_first_token_area"] += first_area
        if request.arrival > start:
            metrics["future_first_token_area"] += first_area
        else:
            metrics["visible_first_token_area"] += first_area
        ttft = record.first - request.arrival
        tpot = (record.finish - record.first) / (request.output - 1)
        if record.finish <= at:
            metrics["completed"] += 1
            metrics["goodput"] += int(ttft <= 12 and tpot <= 3)
            metrics["goodput_tight"] += int(ttft <= 8 and tpot <= 2)
        if horizon == "drain":
            durations["ttft"].append(ttft)
            durations["completion"].append(record.finish - request.arrival)
            durations["tpot"].append(tpot)
            (long_ttft if request.prompt >= 7 else short_ttft).append(ttft)
    if horizon == "drain":
        metrics.update({
            "drain": at - start,
            "ttft_p95": quantile(durations["ttft"], .95),
            "completion_p95": quantile(durations["completion"], .95),
            "tpot_mean": fmean(durations["tpot"]),
            "tpot_p95": quantile(durations["tpot"], .95),
            "long_ttft_mean": fmean(long_ttft) if long_ttft else None,
            "short_ttft_mean": fmean(short_ttft) if short_ttft else None,
            "first_token_gap": fmean(long_ttft) - fmean(short_ttft) if long_ttft and short_ttft else None,
        })
    return metrics


def run_pair(snapshot: Simulation, decision: Decision, cell: Cell, seed: int, site: int):
    control, swap = snapshot.fork(), snapshot.fork()
    control.step()
    swap.step(promote=decision.shorter)
    for arm in (control, swap):
        if cell.continuation_kv is not None:
            arm.config = replace(arm.config, kv=cell.continuation_kv)
        arm.drain(cell.continuation)
    target = decision.shorter
    older = decision.older
    control_metrics = {horizon: measure(control, snapshot, decision, horizon) for horizon in HORIZONS}
    swap_metrics = {horizon: measure(swap, snapshot, decision, horizon) for horizon in HORIZONS}
    for horizon in HORIZONS:
        baseline = control_metrics[horizon]
        changed = swap_metrics[horizon]
        row = {
            "cell": cell.name, "seed": seed, "site": site, "horizon": horizon, **asdict(decision),
            "older_prompt": control.requests[older].prompt, "focal_prompt": control.requests[target].prompt,
            "older_output": control.requests[older].output, "focal_output": control.requests[target].output,
            "same_prefix": int(control.requests[older].prefix == control.requests[target].prefix),
        }
        visible_gain = changed["visible_first_token_area"] < baseline["visible_first_token_area"]
        visible_loss = changed["visible_first_token_area"] > baseline["visible_first_token_area"]
        whole_gain = changed["first_token_area"] < baseline["first_token_area"]
        whole_loss = changed["first_token_area"] > baseline["first_token_area"]
        changed["visible_gain_whole_loss"] = int(visible_gain and whole_loss)
        changed["visible_whole_sign_disagreement"] = int(
            (visible_gain and whole_loss) or (visible_loss and whole_gain)
        )
        for key in (*BASE_METRICS, *DRAIN_METRICS, *PAIR_METRICS):
            row[f"control_{key}"] = baseline.get(key)
            row[f"swap_{key}"] = changed.get(key)
        if horizon == "drain":
            a, b = control.records[target], swap.records[target]
            x, y = control.records[older], swap.records[older]
            for arm, focal, earlier in (("control", a, x), ("swap", b, y)):
                for key, value in (
                    ("focal_dispatch", focal.dispatch - decision.step),
                    ("focal_ttft", focal.first - control.requests[target].arrival),
                    ("older_ttft", earlier.first - control.requests[older].arrival),
                    ("focal_completion", focal.finish - control.requests[target].arrival),
                    ("older_completion", earlier.finish - control.requests[older].arrival),
                ):
                    row[f"{arm}_{key}"] = value
            advance = a.dispatch > b.dispatch
            gain = a.first > b.first
            other_loss = baseline["other_first_token_area"] < changed["other_first_token_area"]
            system_loss = baseline["first_token_area"] < changed["first_token_area"]
            row.update(
                swap_local_advance=int(advance),
                swap_local_ttft_gain=int(gain),
                swap_opposite_ttft=int(advance and b.first > a.first),
                swap_private_gain_other_loss=int(gain and other_loss),
                swap_private_gain_system_loss=int(gain and system_loss),
                swap_ttft_improved_completion_harmed=int(not system_loss
                    and baseline["first_token_area"] > changed["first_token_area"]
                    and baseline["completion_area"] < changed["completion_area"]),
            )
        yield row


def metric_effect(row, metric):
    baseline, swap = row[f"control_{metric}"], row[f"swap_{metric}"]
    if swap is None:
        return None
    return swap if baseline is None else swap - baseline


def aggregate(pairs, blocks, iterations):
    grouped = {}
    for row in pairs:
        grouped.setdefault((row["cell"], row["horizon"], row["seed"]), []).append(row)
    block_rows = []
    summary = []
    for cell in CELLS:
        for horizon in HORIZONS:
            by_block = {seed: grouped.get((cell.name, horizon, seed), ())
                        for seed in range(SEED_START, SEED_START + blocks)}
            block_metrics = {}
            for seed, cases in by_block.items():
                item = {"cell": cell.name, "horizon": horizon, "seed": seed, "sites": len(cases)}
                for metric in (*BASE_METRICS, *DRAIN_METRICS, *PAIR_METRICS):
                    values = [effect for row in cases if (effect := metric_effect(row, metric)) is not None]
                    item[metric] = fmean(values) if values else None
                    if values:
                        block_metrics.setdefault(metric, []).append(item[metric])
                block_rows.append(item)
            for metric, values in block_metrics.items():
                bootstrap = random.Random(33409)
                draws = [fmean(bootstrap.choices(values, k=len(values))) for _ in range(iterations)]
                summary.append({
                    "cell": cell.name, "horizon": horizon, "metric": metric,
                    "mean": fmean(values), "low95": quantile(draws, .025),
                    "high95": quantile(draws, .975), "eligible_blocks": len(values),
                    "all_blocks": blocks, "sites": sum(map(len, by_block.values())),
                })
    return block_rows, summary


def continuation_contrasts(pairs, iterations):
    """Compare contexts on the same FCFS states and resample whole seed blocks."""
    matched = {}
    for row in pairs:
        matched.setdefault((row["horizon"], row["seed"], row["step"]), {})[row["cell"]] = row
    rows = []
    for scenario in ("high_expanded_continuation", "high_locality_continuation"):
        for horizon in HORIZONS:
            metrics = {}
            site_count = 0
            for (case_horizon, seed, _), contexts in matched.items():
                if case_horizon != horizon or scenario not in contexts:
                    continue
                effect, baseline = contexts[scenario], contexts["high_tight"]
                if any(effect[key] != baseline[key] for key in ("older", "shorter", "residual", "kv_live")):
                    raise RuntimeError("Continuation contrast paired mismatched decisions")
                site_count += 1
                for metric in (*BASE_METRICS, *DRAIN_METRICS, *PAIR_METRICS):
                    a, b = metric_effect(effect, metric), metric_effect(baseline, metric)
                    if a is not None and b is not None:
                        metrics.setdefault(metric, {}).setdefault(seed, []).append(a - b)
            for metric, by_block in metrics.items():
                values = list(map(fmean, by_block.values()))
                bootstrap = random.Random(33409)
                draws = [fmean(bootstrap.choices(values, k=len(values))) for _ in range(iterations)]
                rows.append({
                    "cell": scenario, "reference": "high_tight", "horizon": horizon, "metric": metric,
                    "mean": fmean(values), "low95": quantile(draws, .025),
                    "high95": quantile(draws, .975), "blocks": len(values), "sites": site_count,
                })
    return rows


def write_csv(path, rows):
    if path.suffix == ".gz":
        stream = TextIOWrapper(gzip.GzipFile(filename="", mode="wb", fileobj=path.open("wb"), mtime=0),
                               encoding="utf-8", newline="")
    else:
        stream = path.open("w", encoding="utf-8", newline="")
    with stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, default=64)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--output", type=Path, default=Path("artifacts/admission"))
    args = parser.parse_args()
    if args.blocks <= 0 or args.bootstrap <= 0:
        parser.error("blocks and bootstrap must both be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    pairs = []
    design = []
    for cell in CELLS:
        config = replace(Config(), kv=cell.kv, reuse=cell.reuse, variable_step=cell.variable_step)
        start_count = len(pairs)
        for seed in range(SEED_START, SEED_START + args.blocks):
            requests = workload(seed, cell.rate, WORKLOAD_END, cell.pattern)
            sim = Simulation(requests, config)
            for index, (snapshot, decision) in enumerate(checkpoints(sim)):
                pairs.extend(run_pair(snapshot, decision, cell, seed, index))
            sim.drain("fcfs")
            design.append({"cell": cell.name, "seed": seed, "requests": len(requests),
                           "base_work": sum(step.work for _, step in sim.history),
                           "base_hits": sum(step.hits for _, step in sim.history),
                           "base_preemptions": sum(step.preemptions for _, step in sim.history),
                           "base_pressure": sum(step.pressure for _, step in sim.history),
                           "base_drain": sim.now})
        print(f"{cell.name}: {(len(pairs) - start_count) // len(HORIZONS)} pairs", flush=True)
    block_rows, summary = aggregate(pairs, args.blocks, args.bootstrap)
    outputs = {
        "sim-pairs.csv.gz": pairs, "sim-blocks.csv": block_rows,
        "sim-summary.csv": summary, "sim-workloads.csv": design,
        "sim-continuation-contrasts.csv": continuation_contrasts(pairs, args.bootstrap),
    }
    for name, rows in outputs.items():
        write_csv(args.output / name, rows)
    metadata = dict(seed_start=SEED_START, blocks=args.blocks, bootstrap=args.bootstrap,
                    windows=WINDOWS, workload_end=WORKLOAD_END, horizons=HORIZONS,
                    cells=[asdict(cell) for cell in CELLS],
                    sha256={name: sha256((args.output / name).read_bytes()).hexdigest()
                            for name in outputs})
    (args.output / "sim-manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")


if __name__ == "__main__":
    main()
