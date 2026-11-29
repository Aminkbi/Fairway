"""Summarize Fairway one-shot experiments and whole-policy runs by platform and cohort."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from math import ceil, fsum, isfinite
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from fairway_lab import write_csv


CONFIG = Path(__file__).with_name("fairway_feasibility_config.json")
CONFIG_SHA256 = "89b25f2a0ac52646265a4e043093e933afda5918703cdf24db7b2815dc0ab273"
POLICIES = {"four_bypass": "guard_would_act", "feasibility": "feasibility_would_act"}
BLOCK_KEYS = ("platform", "cohort", "offset", "time_scale", "repeat")


def config_from_disk() -> dict:
    raw = CONFIG.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CONFIG_SHA256:
        raise ValueError("The study configuration differs from the frozen protocol")
    return json.loads(raw)


def stats(values: list[float], prefix: str) -> dict:
    values = sorted(values)
    return {f"{prefix}_{key}": value for key, value in dict(
        n=len(values), sum_ms=fsum(values), min_ms=values[0] if values else None,
        median_ms=median(values) if values else None,
        p90_ms=values[ceil(0.9 * len(values)) - 1] if values else None,
        max_ms=values[-1] if values else None, harmed=sum(x > 0 for x in values),
    ).items()}


def indexed(rows: list[dict], key: str) -> dict:
    result = {row[key]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"Duplicate values for {key}")
    return result


def deltas(base: dict, intervention: dict, targets: set, cutoff: int) -> list[dict]:
    base_requests = indexed(base["requests"], "request_id")
    changed_requests = indexed(intervention["requests"], "request_id")
    if base_requests.keys() != changed_requests.keys() or targets - base_requests.keys():
        raise ValueError("Runs have different requests or missing targets")
    result = []
    for request_id, control in base_requests.items():
        treatment = changed_requests[request_id]
        for key in ("prompt_tokens", "target_s", "target_ms", "arrival_ms"):
            if control.get(key) != treatment.get(key):
                raise ValueError(f"Different input {key} for {request_id}")
        for arm in (control, treatment):
            if not all(isfinite(arm[k]) for k in ("start_ms", "ttft_ms")):
                raise ValueError(f"Missing latency for {request_id}")
            if not 0 <= arm["start_ms"] <= arm["ttft_ms"]:
                raise ValueError(f"Inconsistent latency for {request_id}")
        is_long = control["prompt_tokens"] >= cutoff
        result.append(dict(
            request_id=request_id, prompt_tokens=control["prompt_tokens"],
            request_cohort="target" if request_id in targets else "long" if is_long else "short",
            is_long=is_long, default_start_ms=control["start_ms"],
            intervention_start_ms=treatment["start_ms"], default_ttft_ms=control["ttft_ms"],
            intervention_ttft_ms=treatment["ttft_ms"],
            start_gain_ms=round(control["start_ms"] - treatment["start_ms"], 7),
            ttft_change_ms=round(treatment["ttft_ms"] - control["ttft_ms"], 7),
        ))
    return result


def summarize_deltas(rows: list[dict], config: dict) -> dict:
    result = {}
    for cohort in ("target", "short", "long"):
        subset = [row for row in rows if row["request_cohort"] == cohort]
        result.update(stats([row["ttft_change_ms"] for row in subset], cohort))
        if cohort == "target":
            result["target_start_gain_ms"] = fsum(row["start_gain_ms"] for row in subset)
    for weighting in config["weightings"]:
        result[f"{weighting['name']}_score_ms"] = round(-fsum(
            weighting[cohort] * result[f"{cohort}_sum_ms"] for cohort in ("target", "short", "long")), 7)
    return result


def head_stats(decisions: list[dict]) -> dict:
    bypasses = [row for row in decisions if row.get("bypassed")]
    native_reasons = Counter(row["reserve_reason"] for row in decisions if "reserve_reason" in row)
    tied_count = tied_tokens = strict_count = strict_tokens = 0
    known = 0
    for row in bypasses:
        if "same_timestamp_admissions" in row and "admitted" in row:
            tied = set(row["same_timestamp_admissions"])
            for request_id, tokens in row["later_admissions"]:
                if request_id in tied:
                    tied_count += 1
                    tied_tokens += tokens
                else:
                    strict_count += 1
                    strict_tokens += tokens
            known += 1
        elif all(isinstance(pick, dict) for pick in row.get("admitted", [])) and row.get("admitted"):
            for pick in row["admitted"]:
                if pick.get("later_than_head") and pick["same_arrival_as_head"]:
                    tied_count += 1
                    tied_tokens += pick["tokens"]
                elif pick.get("later_than_head"):
                    strict_count += 1
                    strict_tokens += pick["tokens"]
            known += 1
    return dict(
        head_decisions=sum(bool(row.get("head_id")) for row in decisions),
        bypasses=len(bypasses), eligible=sum(bool(row.get("eligible")) for row in decisions),
        head_first_feasible=sum(bool(row.get("reserve_feasible")) for row in decisions),
        eligible_confirmed_preview=sum(row.get("eligible") and row.get("predicted_bypass") is True
                                       for row in decisions),
        eligible_uncertified_preview=sum(row.get("eligible") and row.get("predicted_bypass") is None
                                         for row in decisions),
        native_reserve_reasons=dict(sorted(native_reasons.items())),
        bypasses_with_tie_data=known, tied_admissions=tied_count, tied_tokens=tied_tokens,
        strict_admissions=strict_count, strict_tokens=strict_tokens,
    )


def baseline_name(runs: dict) -> str:
    return "baseline" if "baseline" in runs else "fairway"


def load_block(path: Path, config: dict, partial: bool) -> dict:
    if partial:
        if path.suffix == ".zip":
            with ZipFile(path) as archive:
                entry, = [name for name in archive.namelist()
                          if name.startswith("partial-") and name.endswith(".json")]
                block = json.loads(archive.read(entry))
        else:
            block = json.loads(path.read_text())
        manifest = block["binding"]
        if (block["platform"] != "t4" or manifest["config_sha256"] != CONFIG_SHA256
                or manifest["config"] != config or manifest["block"] not in config["gpu_blocks"]
                or any(block[key] != value for key, value in manifest["block"].items())):
            raise ValueError(f"Partial GPU checkpoint differs from the frozen plan: {path}")
        return block
    if path.suffix != ".zip":
        return json.loads(path.read_text())
    from fairway_feasibility_gpu import validate_export

    block, manifest = validate_export(path)
    known_blocks = [config["gpu_development"], *config["gpu_blocks"]]
    if (block["platform"] != "t4" or manifest["config_sha256"] != CONFIG_SHA256
            or manifest["config"] != config or manifest["block"] not in known_blocks):
        raise ValueError(f"GPU export differs from the frozen plan: {path}")
    return block


def predecision_timing(control: dict, intervention: dict, step: int) -> dict:
    if "scheduler_trace" not in control:
        return {}
    arm_launches = [arm["scheduler_trace"][step]["ingress"]["launch_s"] for arm in (control, intervention)]
    predecision = []
    first_tokens = [{r["request_id"]: r["first_token_s"] for r in arm["requests"]}
                    for arm in (control, intervention)]
    for request_id, control_time in first_tokens[0].items():
        intervention_time = first_tokens[1][request_id]
        if control_time <= arm_launches[0] and intervention_time <= arm_launches[1]:
            predecision.append(abs(intervention_time - control_time) * 1000)
    return dict(
        paired_launch_skew_ms=(arm_launches[1] - arm_launches[0]) * 1000,
        predecision_completion_n=len(predecision),
        predecision_max_absolute_ttft_change_ms=max(predecision, default=None),
    )


def continuing_later_work(run: dict, step: int, head: str) -> dict:
    history = run["scheduler_trace"] if "scheduler_trace" in run else run["history"]
    current = history[step]

    def age(request: dict) -> tuple:
        target = request["target_s"] if "target_s" in request else request["target_ms"]
        return target, request["request_id"]

    ranks = {r["request_id"]: age(r) for r in run["requests"]}
    admitted = {pick["id"] if isinstance(pick, dict) else pick[0] for pick in current["admitted"]}
    ongoing = [(rid, tokens) for rid, tokens in current["allocations"]
               if rid not in admitted and ranks[rid] > ranks[head]]
    return dict(continuing_later_count=len(ongoing),
                continuing_later_tokens=sum(tokens for _, tokens in ongoing))


def analyze(paths: list[Path], config: dict, partial: bool = False) -> tuple[list, list, list, list]:
    from fairway_feasibility_gpu import check_pair
    from fairway_reservation_sim import select_decisions, verify_pair

    blocks, pairs, policies, requests = [], [], [], []
    seen = set()
    for path in sorted(paths):
        source = load_block(path, config, partial)
        ident = {key: source[key] for key in BLOCK_KEYS}
        block_key = tuple(ident.values())
        if block_key in seen:
            raise ValueError(f"Duplicate block {block_key}")
        seen.add(block_key)
        runs = source["runs"]
        default = runs["discovery"] if partial else runs[baseline_name(runs)]
        discovery = runs.get("discovery", default)
        decisions = discovery["decisions"]
        by_step = indexed(decisions, "step")
        selected = select_decisions(decisions, config["one_shot_prior_bypass_bins"])
        planned_pair_count = len(selected)
        if partial:
            selected = selected[:len(source["pairs"])]
        if [pair["step"] for pair in source["pairs"]] != [decision["step"] for decision in selected]:
            raise ValueError(f"Pair selection deviated from the frozen count bins in {block_key}")
        counts = head_stats(decisions)
        for policy, flag in POLICIES.items():
            counts[f"{policy}_proposals"] = sum(bool(row.get(flag)) for row in decisions)
            counts[f"{policy}_eligible_proposals"] = sum(
                bool(row.get("eligible") and row.get(flag)) for row in decisions)
        blocks.append(dict(**ident, block=source["block"], planned_pairs=planned_pair_count, **counts))
        for pair in source["pairs"]:
            target = pair["target_id"]
            step = pair["step"]
            row = dict(**ident, predicted_bypass=by_step[step].get("predicted_bypass"), **pair)
            row.update(continuing_later_work(discovery, step, target))
            if not by_step[step]["eligible"] or by_step[step]["head_id"] != target:
                raise ValueError(f"Pair target is ineligible in baseline {block_key} step {step}")
            for flag in (*POLICIES.values(), "prior_bypasses"):
                if row[flag] != by_step[step][flag]:
                    raise ValueError(f"Pair and baseline disagree on {flag} in {block_key} step {step}")
            control, intervention = (runs[pair[name]] for name in ("baseline_run", "intervention_run"))
            if ident["platform"] == "t4":
                verified = check_pair(discovery, control, intervention, by_step[step])["matched"]
            else:
                verified, _ = verify_pair(control, intervention, by_step[step])
            if verified != pair["matched"]:
                raise ValueError(f"Pair history contradicts the declared match in {block_key} step {step}")
            if pair["matched"]:
                target_control = indexed(control["requests"], "request_id")[target]
                target_intervention = indexed(intervention["requests"], "request_id")[target]
                if target_control["first_step"] <= step or target_intervention["first_step"] != step:
                    raise ValueError(f"Dispatch contradicts the declared match in {block_key} step {step}")
                matched = deltas(control, intervention, {target}, config["long_prompt_threshold"])
                row.update(summarize_deltas(matched, config))
                row.update(predecision_timing(control, intervention, step))
                row["meaningful"] = row["target_start_gain_ms"] >= config["meaningful_gain_ms"]
                for weighting in config["weightings"]:
                    name = weighting["name"]
                    row[f"{name}_worthwhile"] = row["meaningful"] and row[f"{name}_score_ms"] > 0
                requests.extend(dict(**ident, contrast="one_shot", step=step, target_id=target, **item)
                                for item in matched)
            pairs.append(row)
        for policy in POLICIES:
            if partial or policy not in runs:
                continue
            arm = runs[policy]
            activated = [row for row in arm["decisions"] if row.get("activated")]
            targets = {row["head_id"] for row in activated}
            matched = deltas(default, arm, targets, config["long_prompt_threshold"])
            policies.append(dict(
                **ident, policy=policy, activations=len(activated), targets=sorted(targets),
                **head_stats(arm["decisions"]), **summarize_deltas(matched, config),
            ))
            requests.extend(dict(**ident, contrast=policy, step=None, target_id=None, **item)
                            for item in matched)
    return blocks, pairs, policies, requests


def seconds(ms: float | None) -> str:
    return "—" if ms is None else f"{(ms or 0) / 1000:+.3f}"


def fraction(num: int, den: int) -> str:
    return f"{num}/{den} ({num / den:.1%})" if den else f"{num}/{den}"


def stats_cell(row: dict, cohort: str) -> str:
    count = row[f"{cohort}_n"]
    quantiles = "/".join(seconds(row[f"{cohort}_{key}_ms"]) for key in ("min", "median", "p90", "max"))
    return f"{count} / {row[f'{cohort}_harmed']} · {quantiles} · {seconds(row[f'{cohort}_sum_ms'])}"


def write_report(blocks: list, pairs: list, policies: list, requests: list, config: dict, out: Path,
                 partial: bool = False) -> None:
    lines = [
        "# Fairway feasibility paired analysis", "",
        "Start gain is default minus intervention. TTFT change is intervention minus default. "
        "All figures are in seconds. Other-request cells show count / harmed count, then minimum, "
        "median, nearest-rank p90 and maximum, and the net request-seconds. Positive utility favors the intervention.",
    ]
    t4_blocks = {r["block"] for r in blocks if r["platform"] == "t4"}
    if partial:
        lines.extend(["", f"Incomplete T4 checkpoint for block {next(iter(t4_blocks))}. "
                      "This diagnostic scores the completed pair arms. Whole-policy comparisons use complete blocks."])
    elif t4_blocks:
        planned = {r["block"] for r in config["gpu_blocks"]}
        missing = ", ".join(str(block) for block in sorted(planned - t4_blocks)) or "none"
        lines.extend(["", f"T4 coverage is {len(t4_blocks & planned)}/{len(planned)} holdout blocks. "
                      f"The development block is {'included' if 0 in t4_blocks else 'absent'}. "
                      f"Missing holdout block numbers are {missing}."])
    groups = sorted({(row["platform"], row["cohort"]) for row in blocks})
    for platform, cohort in groups:
        def in_group(rows):
            return [row for row in rows if (row["platform"], row["cohort"]) == (platform, cohort)]

        b_rows, p_rows, a_rows, r_rows = (in_group(items) for items in (blocks, pairs, policies, requests))
        matched = [row for row in p_rows if row["matched"]]
        n_heads = sum(row["head_decisions"] for row in b_rows)
        n_eligible = sum(row["eligible"] for row in b_rows)
        n_bypass = sum(row["bypasses"] for row in b_rows)
        tied = sum(row["tied_admissions"] for row in b_rows)
        strict = sum(row["strict_admissions"] for row in b_rows)
        reasons = Counter()
        for row in b_rows:
            reasons.update(row["native_reserve_reasons"])
        planned_pairs = sum(row["planned_pairs"] for row in b_rows)
        lines.extend([
            "", f"## {platform} · {cohort}", "",
            f"{len(b_rows)} blocks, {n_heads} default head decisions, {n_bypass} observed bypasses, "
            f"and {n_eligible} eligible decisions ({fraction(n_eligible, n_heads)} of head decisions). "
            f"Matched {len(matched)}/{planned_pairs} selected pairs on {len({r['target_id'] for r in matched})} "
            f"distinct targets, with {len(p_rows)} pairs completed. Misses below refer to the stratified sample "
            "of matched pairs.",
            f"Default bypasses include {tied} tied-timestamp admissions ({sum(r['tied_tokens'] for r in b_rows):,} tokens) "
            f"and {strict} strictly later admissions ({sum(r['strict_tokens'] for r in b_rows):,} tokens), with "
            f"tie data for {sum(r['bypasses_with_tie_data'] for r in b_rows)}/{n_bypass} bypass steps.", "",
            f"The capped head-first chunk was feasible at {sum(r['head_first_feasible'] for r in b_rows)} "
            f"default head decisions. On eligible bypasses the first-pick preview certified "
            f"{sum(r['eligible_confirmed_preview'] for r in b_rows)}/{n_eligible} and left "
            f"{sum(r['eligible_uncertified_preview'] for r in b_rows)}/{n_eligible} uncertified.", "",
        ])
        if reasons:
            status = ", ".join(f"{reason.replace('_', ' ')} {count}" for reason, count in sorted(reasons.items()))
            lines.extend([f"Native capped allocation outcomes were {status}.", ""])
        lines.extend([
            "| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | "
            "Native activations on policy’s own trajectory | Distinct activated targets |",
            "| --- | ---: | ---: | ---: | ---: |",
        ])
        for name in POLICIES:
            arms = [row for row in a_rows if row["policy"] == name]
            activations = fraction(sum(r["activations"] for r in arms), sum(r["head_decisions"] for r in arms))
            distinct_targets = len({target for r in arms for target in r["targets"]})
            lines.append(f"| {name} | {fraction(sum(r[f'{name}_proposals'] for r in b_rows), n_heads)} | "
                         f"{fraction(sum(r[f'{name}_eligible_proposals'] for r in b_rows), n_eligible)} | "
                         f"{activations if arms else '—'} | {distinct_targets if arms else '—'} |")
        meaningful = sum(r.get("meaningful", False) for r in matched)
        start_hits = {name: sum(r["meaningful"] and r[flag] for r in matched) for name, flag in POLICIES.items()}
        lines.extend([
            "", f"{meaningful}/{len(matched)} matched decisions advanced the target by at least "
            f"{config['meaningful_gain_ms']} ms. First dispatch was later in "
            f"{sum(r['target_start_gain_ms'] < 0 for r in matched)} pairs and target TTFT worsened in "
            f"{sum(r['target_sum_ms'] > 0 for r in matched)} pairs. Overall target start gain was "
            f"{seconds(fsum(r['target_start_gain_ms'] for r in matched))} s and target TTFT change was "
            f"{seconds(fsum(r['target_sum_ms'] for r in matched))} s. Net other short / long TTFT change was "
            f"{seconds(fsum(r['short_sum_ms'] for r in matched))} / "
            f"{seconds(fsum(r['long_sum_ms'] for r in matched))} request-s.", "",
            f"For the dispatch threshold alone, the four-bypass rule flagged {start_hits['four_bypass']}/{meaningful} "
            f"and the feasibility rule flagged {start_hits['feasibility']}/{meaningful} meaningful advances.", "",
            "| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | "
            "Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |",
            "| --- | ---: | ---: | ---: | ---: |",
        ])
        for weighting in config["weightings"]:
            name = weighting["name"]
            n_good = sum(r[f"{name}_worthwhile"] for r in matched)
            outcomes = []
            for flag in POLICIES.values():
                hits = sum(r[f"{name}_worthwhile"] and r[flag] for r in matched)
                flagged_losses = sum(r[flag] and not r[f"{name}_worthwhile"] for r in matched)
                outcomes.append(f"{hits} / {n_good - hits} / {flagged_losses}")
            weights = "/".join(str(weighting[k]) for k in ("target", "short", "long"))
            lines.append(f"| {weights} | {n_good}/{len(matched)} | "
                         f"{seconds(sum(r[f'{name}_score_ms'] for r in matched))} | {' | '.join(outcomes)} |")
        reference = config["switching_weighting"]
        missed = [r for r in matched if r[f"{reference}_worthwhile"] and not r["feasibility_would_act"]]
        if missed:
            lines.extend(["", f"Of the {len(missed)} feasibility misses at the reference weighting, "
                          f"{sum(r['predicted_bypass'] is None for r in missed)} had uncertified preview and "
                          f"{sum(r['prior_bypasses'] == 0 for r in missed)} had zero prior bypasses. "
                          "These reasons can overlap. At "
                          f"{sum(r['continuing_later_count'] > 0 for r in missed)} of these decisions, the "
                          "current running allocation included work from a previously admitted later-ranked request."])
        timing = [r for r in matched if "paired_launch_skew_ms" in r]
        if timing:
            max_launch = max(abs(r["paired_launch_skew_ms"]) for r in timing) / 1000
            timing_controls = sum(r["predecision_completion_n"] for r in timing)
            control_max = max((r["predecision_max_absolute_ttft_change_ms"] for r in timing
                               if r["predecision_completion_n"]), default=0) / 1000
            lines.extend(["", f"The maximum absolute launch-time difference at the selected decision was "
                          f"{max_launch:.3f} s across {len(timing)} pairs. Among {timing_controls} request-pair "
                          f"observations completed before that decision in both arms, the maximum absolute "
                          f"TTFT difference was {control_max:.3f} s."])
        lines.extend([
            "", "| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | "
            "Other short TTFT Δ | Other long TTFT Δ |",
            "| --- | --- | --- | ---: | ---: | --- | --- |",
        ])
        for row in sorted(matched, key=lambda r: (r["offset"], r["time_scale"], r["repeat"], r["step"])):
            lines.append(f"| {row['offset']} / {row['time_scale']:g} / {row['repeat']} | "
                         f"{row['step']} / {row['prior_bypasses']} | {row['target_id']} | "
                         f"{seconds(row['target_start_gain_ms'])} | {seconds(row['target_sum_ms'])} | "
                         f"{stats_cell(row, 'short')} | {stats_cell(row, 'long')} |")
        for row in p_rows:
            if not row["matched"]:
                lines.append(f"\nUnmatched {row['offset']} / {row['time_scale']:g} / {row['repeat']} step "
                             f"{row['step']} ({row['target_id']}) — {row['reason']}.")
        repeated = defaultdict(list)
        for row in matched:
            count = row["prior_bypasses"]
            prior_bin = "0" if count == 0 else "1–3" if count < 4 else "4+"
            repeated[row["offset"], row["time_scale"], row["target_id"], prior_bin].append(row)
        repeat_rows = [
            (key, rows) for key, rows in repeated.items() if len({r['repeat'] for r in rows}) > 1
        ]
        if repeat_rows:
            lines.extend(["", "### Matched target repeat ranges", "",
                          "| Offset / scale | Target / prior bin | Repeats | Start gain range | Target TTFT Δ range |",
                          "| --- | --- | ---: | ---: | ---: |"])
            for (offset, scale, target, prior_bin), rows in sorted(repeat_rows):
                gains = [r["target_start_gain_ms"] for r in rows]
                ttft = [r["target_sum_ms"] for r in rows]
                lines.append(f"| {offset} / {scale:g} | {target} / {prior_bin} | {len(rows)} | "
                             f"{seconds(min(gains))} to {seconds(max(gains))} | "
                             f"{seconds(min(ttft))} to {seconds(max(ttft))} |")
        if a_rows:
            lines.extend(["", "### Whole-policy comparisons", "",
                          "Each policy’s target group contains the requests it actually reserved. Groups can "
                          "differ across policies. Latency changes in GPU runs with zero reservations include "
                          "replay variation.", "",
                          "| Offset / scale / repeat | Policy | Activations | Target IDs | "
                          "Target start gain / TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |",
                          "| --- | --- | ---: | --- | ---: | --- | --- |"])
            for row in sorted(a_rows, key=lambda r: (r["offset"], r["time_scale"], r["repeat"], r["policy"])):
                targets = ", ".join(row["targets"]) or "—"
                lines.append(f"| {row['offset']} / {row['time_scale']:g} / {row['repeat']} | {row['policy']} | "
                             f"{row['activations']} | {targets} | {seconds(row['target_start_gain_ms'])} / "
                             f"{seconds(row['target_sum_ms'])} | {stats_cell(row, 'short')} | {stats_cell(row, 'long')} |")
            lines.extend(["", "| Policy | Aggregate target start gain | Aggregate target TTFT Δ | "
                          "Net other short / long TTFT Δ | Utility by weighting in protocol order |",
                          "| --- | ---: | ---: | ---: | ---: |"])
            for policy in POLICIES:
                arms = [row for row in a_rows if row["policy"] == policy]
                if not arms:
                    continue
                group_deltas = [row for row in r_rows if row["contrast"] == policy]
                aggregate = summarize_deltas(group_deltas, config)
                utility = " / ".join(seconds(aggregate[f"{w['name']}_score_ms"]) for w in config["weightings"])
                lines.append(f"| {policy} | {seconds(aggregate['target_start_gain_ms'])} | "
                             f"{seconds(aggregate['target_sum_ms'])} | {seconds(aggregate['short_sum_ms'])} / "
                             f"{seconds(aggregate['long_sum_ms'])} | {utility} |")
    lines.extend(["", "[Decision counts](blocks.csv) · [Per-pair metrics](pairs.csv) · "
                  "[Whole-policy metrics](policies.csv) · [Individual request differences](requests.csv)", ""])
    (out / "paired-analysis.md").write_text("\n".join(lines))


def write_union_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("")
        return
    keys = dict.fromkeys(key for row in rows for key in row)
    write_csv(path, [{key: row.get(key) for key in keys} for row in rows])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blocks", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--partial", action="store_true", help="Analyze one incomplete T4 checkpoint separately")
    args = parser.parse_args()
    if args.partial and len(args.blocks) != 1:
        parser.error("--partial takes one raw checkpoint or diagnostic archive")
    config = config_from_disk()
    results = analyze(args.blocks, config, args.partial)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in zip(("blocks", "pairs", "policies", "requests"), results):
        write_union_csv(args.out / f"{name}.csv", rows)
    write_report(*results, config, args.out, args.partial)


if __name__ == "__main__":
    main()
