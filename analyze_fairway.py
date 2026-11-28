"""Summarize paired T4 trace replay from run directories or exported ZIPs."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
import json
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import median
from zipfile import ZipFile, Path as ZipPath


PARTS = ("ingest_lag_ms", "pre_head_ms", "head_running_budget_ms", "head_bypass_ms", "other_wait_ms")
HEAD_COUNTS = {
    "bypassed": "head_bypasses",
    "running_used_budget": "head_running_full_steps",
    "running_used_slots": "head_running_full_slots",
    "other_block": "head_other_blocks",
}
PAYLOADS = {"requests.csv", "head-steps.csv", "admissions.csv", "wait-intervals.csv", "summary.json"}
BASELINE = ("fairway", 4)


@dataclass(frozen=True, order=True)
class Key:
    offset: int
    scale: float
    repeat: int
    policy: str
    weight: int

    @property
    def treatment(self):
        return self.policy, self.weight

    @property
    def block(self):
        return self.offset, self.scale, self.repeat

    @property
    def label(self):
        return f"{self.policy}/{self.weight}"

    @property
    def suffix(self):
        return f"{self.offset}-{self.scale:g}-r{self.repeat}-{self.policy}-{self.weight}"


@dataclass
class Case:
    key: Key
    runtime: str
    requests: dict[str, dict[str, str]]
    threshold: int
    timed: bool
    head_wait: dict[str, tuple[int, float]]

    @cached_property
    def long(self):
        return {rid for rid, row in self.requests.items() if int(row["prompt_tokens"]) >= self.threshold}

    @cached_property
    def heavy(self):
        return {
            rid for rid, row in self.requests.items()
            if int(row["prompt_tokens"]) - int(row["cached_tokens"]) >= self.threshold
        }

    @cached_property
    def hits(self):
        return {rid for rid, row in self.requests.items() if int(row["cached_tokens"]) > 0}

    def values(self, field, cohort=None):
        return [float(self.requests[rid][field]) for rid in (self.requests if cohort is None else cohort)]

    @cached_property
    def summary(self):
        long = self.long
        short = self.requests.keys() - long
        starts = sorted(self.values("start_ms", long))
        ttfts = sorted(self.values("ttft_ms"))
        return {
            "n_long": len(long),
            "n_short": len(short),
            "n_clipped": sum(row["clipped"].lower() == "true" for row in self.requests.values()),
            "n_heavy": len(self.heavy),
            "n_hits": len(self.hits),
            "long_p99": starts[ceil(0.99 * len(starts)) - 1] if starts else None,
            "long_max": starts[-1] if starts else None,
            "short_median": med(self.values("ttft_ms", short)),
            "hit_median": med(self.values("ttft_ms", self.hits)),
            "ttft_p50": median(ttfts),
            "ttft_p99": ttfts[ceil(0.99 * len(ttfts)) - 1],
            "max_bypass": int(max(self.values("head_bypasses"))),
            "n_bypassed": sum(count > 0 for count in self.values("head_bypasses")),
            "guards": sum(row["reserved"].lower() == "true" for row in self.requests.values()),
            "running_steps": int(sum(self.values("head_running_full_steps"))),
            "bypass_steps": int(sum(self.values("head_bypasses"))),
            "reuse": sum(self.values("cached_tokens")) / sum(self.values("prompt_tokens")),
            "drain_rate": len(ttfts) / max(float(r["target_s"]) + float(r["ttft_ms"]) / 1000
                                          for r in self.requests.values()),
        }


def med(values):
    return median(values) if values else None


def read_csv(path):
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def workload(case):
    return {
        rid: (int(r["raw_prompt_tokens"]), int(r["prompt_tokens"]), r["clipped"].lower(), float(r["target_s"]))
        for rid, r in case.requests.items()
    }


def validate_timing(rows, intervals):
    by_request = defaultdict(list)
    for interval in intervals:
        by_request[interval["request_id"]].append(interval)
    if set(by_request) != set(rows):
        raise ValueError("Wait-interval and request IDs differ")
    for rid, row in rows.items():
        totals = Counter()
        cursor = float(row["target_s"])
        for interval in sorted(by_request[rid], key=lambda r: (float(r["start_s"]), float(r["end_s"]))):
            start, end = float(interval["start_s"]), float(interval["end_s"])
            elapsed = float(interval["elapsed_ms"])
            component = interval["component"]
            if (end < start or not isclose(start, cursor, abs_tol=1e-7)
                    or not isclose(elapsed, (end - start) * 1000, abs_tol=1e-4)
                    or component not in PARTS):
                raise ValueError(f"Invalid or noncontiguous wait interval for {rid}")
            totals[component] += elapsed
            cursor = end
        dispatch = float(row["first_dispatch_s"])
        enqueued = float(row["enqueued_s"])
        first_token = float(row["first_token_s"])
        target = float(row["target_s"])
        if (not isclose(cursor, dispatch, abs_tol=1e-7)
                or not isclose(float(row["start_ms"]), sum(totals.values()), abs_tol=1e-4)
                or any(not isclose(totals[p], float(row[p]), abs_tol=1e-4) for p in PARTS)
                or not target <= enqueued <= dispatch <= first_token
                or not isclose(float(row["ttft_ms"]), 1000 * (first_token - target), abs_tol=1e-4)
                or not isclose(totals["ingest_lag_ms"], 1000 * (enqueued - target), abs_tol=1e-4)):
            raise ValueError(f"Wait components do not reconcile for {rid}")


def validate_checkpoint(case_dir, manifest, key, info, block, order):
    checkpoint = json.loads((case_dir / "checkpoint.json").read_text(encoding="utf-8"))
    runtime = info["runtime_id"]
    expected_case = dict(block=block, offset=key.offset, time_scale=key.scale, repeat=key.repeat,
                         policy=key.policy, weight=key.weight, order=order)
    expected = dict(
        case=expected_case, runtime_id=runtime, config_sha256=manifest["config_sha256"],
        source_sha256=manifest["source_sha256"], input_sha256=manifest["input_sha256"][str(key.offset)],
        files={name: sha256((case_dir / name).read_bytes()).hexdigest() for name in PAYLOADS},
    )
    runtime_info = manifest["runtimes"].get(runtime)
    if (checkpoint != expected or int(info["order"]) != order or int(info["block"]) != block
            or runtime_info is None or runtime_info["profile"]["gpu"] != manifest["config"]["gpu"]):
        raise ValueError(f"Invalid case checkpoint for {key.suffix}")
    runtime_data = (json.dumps(runtime_info, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    if sha256(runtime_data).hexdigest() != runtime:
        raise ValueError(f"Invalid runtime fingerprint for {key.suffix}")


def timed_head_waits(head_steps, rows):
    counts = Counter()
    elapsed = Counter()
    for step in head_steps:
        event = step["event"]
        if event == "started":
            continue
        start = float(step["dispatch_s"])
        end = float(step["engine_step_end_s"])
        if event not in HEAD_COUNTS or not isfinite(start) or not isfinite(end) or end < start:
            raise ValueError("Invalid head-step outcome or clock")
        counts[event] += 1
        elapsed[event] += 1000 * (end - start)
    for event, component in (("running_used_budget", "head_running_budget_ms"), ("bypassed", "head_bypass_ms")):
        if not isclose(elapsed[event], sum(float(row[component]) for row in rows.values()), abs_tol=1e-4):
            raise ValueError(f"Head-step durations do not reconcile for {event}")
    return {event: (counts[event], elapsed[event]) for event in HEAD_COUNTS}


def load_cases(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    config = manifest.get("config", manifest)
    blocks = manifest.get("expected_blocks")
    if blocks is None:
        expected = {
            Key(offset, scale, repeat, policy, weight)
            for offset in config["offsets"] for scale in config["time_scales"]
            for repeat in range(1, config.get("repeats", 1) + 1)
            for policy, weight in config["policies"]
        }
    else:
        planned = {
            Key(block["offset"], block["time_scale"], block["repeat"], policy, weight): (block["block"], order)
            for block in blocks for order, (policy, weight) in enumerate(block["policy_order"], 1)
        }
        expected = set(planned)
    size = int(config["requests_per_window"])
    threshold = int(config.get("long_prompt_threshold", 4 * config["budget"]))
    cases = {}
    summary_file = root / "summary.csv"
    for info in read_csv(summary_file) if summary_file.is_file() else ():
        key = Key(int(info["offset"]), float(info["time_scale"]), int(info.get("repeat", 1)),
                  info["policy"], int(info["weight"]))
        if key not in expected or key in cases:
            raise ValueError(f"Unexpected or repeated case {key.suffix}")
        if blocks is None:
            suffix = f"{key.offset}-{key.scale:g}-{key.policy}-{key.weight}"
            requests_file = root / f"requests-{suffix}.csv"
            head_file = root / f"head-steps-{suffix}.csv"
            intervals_file = root / f"wait-intervals-{suffix}.csv"
        else:
            case_dir = root / "cases" / key.suffix
            validate_checkpoint(case_dir, manifest, key, info, *planned[key])
            requests_file = case_dir / "requests.csv"
            head_file = case_dir / "head-steps.csv"
            intervals_file = case_dir / "wait-intervals.csv"
        requests = read_csv(requests_file)
        rows = {row["request_id"]: row for row in requests}
        if len(rows) != size or len(rows) != len(requests):
            raise ValueError(f"Invalid measured request count for {key.suffix}")
        for rid, row in rows.items():
            clocks = [float(row[field]) for field in ("ingest_lag_ms", "start_ms", "ttft_ms")]
            if not all(isfinite(clock) for clock in clocks) or not 0 <= clocks[0] <= clocks[1] <= clocks[2]:
                raise ValueError(f"Inconsistent latency for {key.suffix}/{rid}")
        timed = all(part in requests[0] for part in PARTS)
        if timed:
            validate_timing(rows, read_csv(intervals_file))
        elif blocks is not None:
            raise ValueError(f"Paired case {key.suffix} lacks the wait-time decomposition")
        head_steps = read_csv(head_file) if head_file.is_file() else []
        head_counts = Counter((r["request_id"].partition("-")[0], r["event"]) for r in head_steps)
        for rid, row in rows.items():
            if any(int(row[column]) != head_counts[rid, event] for event, column in HEAD_COUNTS.items()):
                raise ValueError(f"Head events do not reconcile for {key.suffix}/{rid}")
        head_wait = timed_head_waits(head_steps, rows) if timed else {}
        cases[key] = Case(key, info.get("runtime_id", "legacy pilot"), rows, threshold, timed, head_wait)
    if "exported_block" in manifest:
        exported = {key for key in planned if planned[key][0] == manifest["exported_block"]}
        if not exported or cases.keys() != exported:
            raise ValueError("The block export does not contain exactly its planned cases")
    elif manifest.get("complete") and cases.keys() != expected:
        raise ValueError("Complete manifest disagrees with the available case files")
    return manifest, expected, cases


def read_export(path):
    if path.is_dir():
        return load_cases(path)
    with ZipFile(path) as archive:
        files = [name for name in archive.namelist() if name.rsplit("/", 1)[-1] == "manifest.json"]
        if len(files) != 1:
            raise ValueError(f"Expected one manifest in {path}")
        prefix = files[0].removesuffix("manifest.json")
        return load_cases(ZipPath(archive, prefix))


def combine(paths):
    reference = None
    combined = {}
    for path in paths:
        manifest, expected, cases = read_export(path)
        identity = (manifest.get("config_sha256", manifest.get("trace_sha256")),
                    manifest.get("input_sha256"), manifest.get("source_sha256"), expected)
        if reference is not None and identity != reference:
            raise ValueError("Inputs describe different replay protocols or source/workload digests")
        reference = identity
        for key, case in cases.items():
            previous = combined.get(key)
            if previous is not None and previous != case:
                raise ValueError(f"Conflicting exports for {key.suffix}")
            combined[key] = case

    blocks = defaultdict(dict)
    fixtures = {}
    for key, case in sorted(combined.items()):
        blocks[key.block][key.treatment] = case
        signature = {rid: (raw, length, clipped, round(target / key.scale, 9))
                     for rid, (raw, length, clipped, target) in workload(case).items()}
        if fixtures.setdefault(key.offset, signature) != signature:
            raise ValueError(f"Measured workload differs for {key.suffix}")
    return reference[-1], blocks


def s(ms):
    return "—" if ms is None else f"{ms / 1000:.3f}"


def delta(x, y, divisor=1):
    return "—" if x is None or y is None else f"{(x - y) / divisor:+.3f}"


def share(total, component):
    return f"{100 * component / total:.1f}%" if total else "—"


def table(headers, rows):
    yield "| " + " | ".join(headers) + " |"
    yield "| " + " | ".join("---" for _ in headers) + " |"
    for row in rows:
        yield "| " + " | ".join(map(str, row)) + " |"


def pair_rows(blocks):
    for block, cases in blocks.items():
        base = cases.get(BASELINE)
        if base is None:
            continue
        for treatment, case in cases.items():
            if treatment != BASELINE and case.runtime == base.runtime:
                yield block, base, case


def range_value(values, scale):
    if not values:
        return "—"
    if len(values) == 1:
        return f"{values[0] / scale:+.3f}"
    return f"{median(values) / scale:+.3f} [{min(values) / scale:+.3f}, {max(values) / scale:+.3f}]"


def report(expected, blocks):
    cases = [case for block in blocks.values() for case in block.values()]
    missing = expected - {case.key for case in cases}
    planned_blocks = {key.block for key in expected}
    complete_blocks = sum(not any(key.block == block for key in missing) for block in planned_blocks)
    unique_requests = len({(c.key.offset, rid) for c in cases for rid in c.requests})
    yield "# Fairway T4 trace replay"
    yield ""
    yield (f"{len(cases)}/{len(expected)} cases and {complete_blocks}/{len(planned_blocks)} "
           f"complete blocks. {unique_requests} distinct measured trace requests and "
           f"{sum(len(case.requests) for case in cases)} policy-run request observations.")
    if missing:
        yield ""
        yield "Missing cases by offset, time scale and repeat."
        yield ""
        by_block = defaultdict(list)
        for key in sorted(missing):
            by_block[key.block].append(key.label)
        yield from table(("Offset", "Scale", "Repeat", "Missing"), (
            (*block, ", ".join(labels)) for block, labels in by_block.items()))
    if not cases:
        return

    yield ""
    yield (f"The fixed long cohort has at least {cases[0].threshold:,} post-scaling prompt tokens. "
           "Heavy uses that same cutoff on uncached tokens at admission. Heavy and hit membership can change by policy. "
           "Nearest-rank p99 equals the maximum whenever the cohort has fewer than 100 observations.")
    yield ""
    yield "## Cases"
    yield ""
    case_rows = []
    for case in cases:
        key, summary = case.key, case.summary
        case_rows.append((*key.block, key.label, f"{summary['n_short']}/{summary['n_long']}",
                          summary["n_clipped"], f"{summary['n_heavy']}/{summary['n_hits']}",
                          s(summary["long_p99"]), s(summary["long_max"]), s(summary["short_median"]),
                          s(summary["hit_median"]), s(summary["ttft_p50"]), s(summary["ttft_p99"]),
                          f"{summary['n_bypassed']}/{summary['max_bypass']}/{summary['guards']}",
                          f"{summary['running_steps']}/{summary['bypass_steps']}",
                          f"{100 * summary['reuse']:.2f}%", f"{summary['drain_rate']:.3f}"))
    yield from table((
        "Offset", "Scale", "Repeat", "Policy/weight", "Short/long n", "Clipped n", "Heavy/hit n",
        "Long start p99 (s)", "Long start max (s)", "Short median TTFT (s)", "Hit median TTFT (s)",
        "All median TTFT (s)", "All p99 TTFT (s)", "Bypassed n/max bypasses/guards",
        "Running-budget/bypass steps",
        "Cached tokens", "Drain req/s",
    ), case_rows)

    pairs = list(pair_rows(blocks))
    mismatched = [(block, cases[BASELINE].key.label, case.key.label)
                  for block, cases in blocks.items() if BASELINE in cases
                  for case in cases.values() if case.runtime != cases[BASELINE].runtime]
    if mismatched:
        yield ""
        yield "Different runtime IDs prevent these matched comparisons."
        yield ""
        yield from table(("Offset", "Scale", "Repeat", "Baseline", "Policy/weight"),
                         ((*block, base, case) for block, base, case in mismatched))
    if pairs:
        yield ""
        yield "## Matched comparisons to Fairway/4"
        yield ""
        yield ("Each comparison reuses the same trace IDs, prompt lengths, targets and runtime within a block. "
               "Deltas are challenger minus Fairway/4. A negative latency delta is faster. "
               "The median of request-level differences and the difference of case-level summaries answer different questions. "
               "Heavy and hit counts show intersection/union across the two policies. Common-hit TTFT holds the hit "
               "request IDs fixed across policies.")
        yield ""
        comparison_rows = []
        repeated = defaultdict(list)
        for block, base, case in pairs:
            x, y = case.summary, base.summary
            long_delta = [float(case.requests[rid]["start_ms"]) - float(base.requests[rid]["start_ms"])
                          for rid in base.long]
            common_hits = base.hits & case.hits
            hit_delta = [float(case.requests[rid]["ttft_ms"]) - float(base.requests[rid]["ttft_ms"])
                         for rid in common_hits]
            comparison_rows.append((
                *block, case.key.label, delta(x["long_max"], y["long_max"], 1000),
                delta(x["short_median"], y["short_median"], 1000),
                delta(x["hit_median"], y["hit_median"], 1000),
                f"{median(hit_delta) / 1000:+.3f}" if hit_delta else "—",
                delta(100 * x["reuse"], 100 * y["reuse"]), delta(x["drain_rate"], y["drain_rate"]),
                f"{median(long_delta) / 1000:+.3f}" if long_delta else "—",
                f"{len(case.heavy & base.heavy)}/{len(case.heavy | base.heavy)}",
                f"{len(common_hits)}/{len(case.hits | base.hits)}",
            ))
            repeated[(*block[:2], case.key.label)].append((x, y))
        yield from table((
            "Offset", "Scale", "Repeat", "Policy/weight", "Δ long max start (s)", "Δ short median TTFT (s)",
            "Δ hit median TTFT (s)", "Median paired common-hit TTFT Δ (s)", "Δ cached tokens (pp)",
            "Δ drain (req/s)", "Median paired long start Δ (s)", "Heavy overlap", "Hit overlap",
        ), comparison_rows)

        yield ""
        yield "## Variation across repeats"
        yield ""
        yield ("Values are medians and observed ranges of block-level paired differences. "
               "A single completed pair shows only its observed difference. The repeats reuse the workload.")
        yield ""
        variation = []
        for group, differences in repeated.items():
            metrics = []
            for field in ("long_max", "short_median", "hit_median", "max_bypass"):
                values = [x[field] - y[field] for x, y in differences if x[field] is not None and y[field] is not None]
                metrics.append(range_value(values, 1 if field == "max_bypass" else 1000))
            variation.append((*group, len(differences), *metrics))
        yield from table((
            "Offset", "Scale", "Policy/weight", "Pairs", "Δ long max start (s)",
            "Δ short median TTFT (s)", "Δ hit median TTFT (s)", "Δ max bypasses",
        ), variation)

        guarded = []
        guard_tradeoff = []
        for block, base, case in pairs:
            if case.key.policy != "fairway-guard":
                continue
            targets = {rid for rid, row in case.requests.items() if row["reserved"].lower() == "true"}
            other_short = case.requests.keys() - (base.long | targets)
            other_long = base.long - targets
            total = sum(base.values("start_ms", targets))
            parts = [share(total, sum(base.values(part, targets))) for part in PARTS] if base.timed else ["—"] * len(PARTS)
            guard_tradeoff.append((
                *block, len(targets), s(total), *parts,
                delta(sum(case.values("start_ms", targets)), total, 1000),
                len(other_short), delta(sum(case.values("ttft_ms", other_short)),
                                        sum(base.values("ttft_ms", other_short)), 1000),
                len(other_long), delta(sum(case.values("ttft_ms", other_long)),
                                       sum(base.values("ttft_ms", other_long)), 1000),
            ))
            for rid in sorted(targets):
                row = case.requests[rid]
                control = base.requests[rid]
                guarded.append((
                    *block, rid, f"{control['head_bypasses']} → {row['head_bypasses']}",
                    f"{control['first_chunk_tokens']} → {row['first_chunk_tokens']}",
                    delta(float(row["start_ms"]), float(control["start_ms"]), 1000),
                    delta(float(row["ttft_ms"]), float(control["ttft_ms"]), 1000),
                    *(share(float(control["start_ms"]), float(control[part])) if base.timed else "—"
                      for part in PARTS),
                ))
        if guard_tradeoff:
            yield ""
            yield "## What changed when the guard acted"
            yield ""
            yield ("Guarded IDs are selected by an observed reservation in the guard run. Baseline shares use total "
                   "Fairway/4 start wait of those same IDs as the denominator. Guarded, other short and other long "
                   "requests are disjoint within each block. Wait and TTFT deltas use the same sign but have "
                   "different endpoints. Request-time totals do not measure GPU time or a population-average effect.")
            yield ""
            yield from table((
                "Offset", "Scale", "Repeat", "Guarded n", "Baseline targeted start wait (s)", "Ingest share",
                "Pre-head share", "Running-budget share", "Bypass share", "Other share",
                "Σ guarded start Δ (s)", "Other short n", "Σ other short TTFT Δ (s)", "Other long n",
                "Σ other long TTFT Δ (s)",
            ), guard_tradeoff)
        if guarded:
            yield ""
            yield "## Guard activations with a matched default run"
            yield ""
            yield from table((
                "Offset", "Scale", "Repeat", "Request", "Bypasses default → guard", "Chunk tokens default → guard",
                "Δ first start (s)", "Δ TTFT (s)", "Baseline ingest share", "Baseline pre-head share",
                "Baseline running-budget share", "Baseline bypass share", "Baseline other share",
            ), guarded)

    yield ""
    yield "## Time until first prefill dispatch"
    yield ""
    timed = [case for case in cases if case.timed and case.long]
    if not timed:
        yield ("This archive has request ingest lag and head-step counts. It lacks per-step timing and queued-request "
               "position intervals, so the wait components cannot be recovered.")
        return
    yield ("Fairway/4 head exposure counts each post-dispatch batch once, for the oldest request at its "
           "scheduler decision. The denominator covers batches where that request remained waiting, including "
           "running-slot or other scheduler blocks. Ingest and host gaps fall outside these batch spans.")
    yield ""
    head_rows = []
    all_head = Counter()
    for case in cases:
        if case.key.treatment != BASELINE or not case.timed:
            continue
        running_count, running_time = case.head_wait["running_used_budget"]
        bypass_count, bypass_time = case.head_wait["bypassed"]
        total_count = sum(count for count, _ in case.head_wait.values())
        total_time = sum(elapsed for _, elapsed in case.head_wait.values())
        all_head.update({
            "running_count": running_count, "running_time": running_time, "bypass_count": bypass_count,
            "bypass_time": bypass_time, "total_count": total_count, "total_time": total_time,
        })
        head_rows.append((*case.key.block, total_count, s(total_time), running_count, s(running_time),
                          bypass_count, s(bypass_time), share(total_time, bypass_time)))
    if head_rows:
        head_rows.append(("All observed", "—", "—", all_head["total_count"], s(all_head["total_time"]),
                          all_head["running_count"], s(all_head["running_time"]), all_head["bypass_count"],
                          s(all_head["bypass_time"]), share(all_head["total_time"], all_head["bypass_time"])))
        yield from table((
            "Offset", "Scale", "Repeat", "All waiting-head steps", "All waiting-head batch time (s)",
            "Running-budget steps", "Running-budget time (s)", "Bypass steps", "Bypass time (s)",
            "Bypass share",
        ), head_rows)
        yield ""
    yield ("All times are seconds. Long totals sum request wait, so overlapping requests can count the same "
           "wall-clock interval. Each case also shows the decomposition for its single slowest long request. "
           "Pre-head, running-budget and bypass times use measured post-dispatch batch spans. Other includes "
           "running-slot saturation, a new head exposed at dispatch, scheduler decisions and host gaps.")
    yield ""
    baseline_burden = []
    for case in timed:
        if case.key.treatment == BASELINE:
            total = sum(case.values("start_ms", case.long))
            baseline_burden.append((*case.key.block, len(case.long), s(total), *(
                share(total, sum(case.values(part, case.long))) for part in PARTS
            )))
    if baseline_burden:
        yield from table((
            "Offset", "Scale", "Repeat", "Fairway/4 long n", "Total long start wait (s)", "Ingest share",
            "Pre-head share", "Running-budget share", "Bypass share", "Other share",
        ), baseline_burden)
        yield ""
    time_rows = []
    for case in timed:
        long = case.long
        worst = max(sorted(long), key=lambda rid: float(case.requests[rid]["start_ms"]))
        time_rows.append((*case.key.block, case.key.label, "All long", s(sum(case.values("start_ms", long))),
                          *(s(sum(case.values(p, long))) for p in PARTS)))
        row = case.requests[worst]
        time_rows.append((*case.key.block, case.key.label, worst, s(float(row["start_ms"])),
                          *(s(float(row[p])) for p in PARTS)))
    yield from table((
        "Offset", "Scale", "Repeat", "Policy/weight", "Cohort/ID", "Start wait",
        "Ingest", "Pre-head", "Running budget", "Head bypass", "Other",
    ), time_rows)

    yield ""
    yield "## Matched wait components for the baseline's slowest long request"
    yield ""
    yield ("Each row holds the request ID fixed and subtracts its Fairway/4 delay from its delay under "
           "the challenger. The slowest request under the challenger can have a different ID.")
    yield ""
    component_rows = []
    for block, base, case in pairs:
        if base.timed and case.timed and base.long:
            rid = max(sorted(base.long), key=lambda rid: float(base.requests[rid]["start_ms"]))
            baseline, challenger = base.requests[rid], case.requests[rid]
            component_rows.append((*block, case.key.label, rid, *(
                delta(float(challenger[p]), float(baseline[p]), 1000) for p in ("start_ms", *PARTS)
            )))
    yield from table((
        "Offset", "Scale", "Repeat", "Policy/weight", "Request", "Δ start (s)",
        "Δ ingest (s)", "Δ pre-head (s)", "Δ running budget (s)", "Δ bypass (s)", "Δ other (s)",
    ), component_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, nargs="+", help="Analysis of one protocol per invocation")
    parser.add_argument("--out", type=Path, help="Write Markdown here instead of stdout")
    args = parser.parse_args()
    try:
        expected, blocks = combine(args.export)
        text = "\n".join(report(expected, blocks)) + "\n"
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
