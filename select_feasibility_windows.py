"""Select Fairway holdout windows using only the pinned workload's input rows."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from fairway_lab import verified_trace


WARMUP = 8
MEASURED = 48
STRIDE = WARMUP + MEASURED
DEVELOPMENT = (0, 4000, 8000, 12000, 16000)
GROUPS = ((8000, 15000), (15000, 23608))
SALT = "fairway-feasibility-2026-11-28"


def window_features(rows: list[dict], offset: int) -> dict:
    prior_prefixes: set[tuple[int, ...]] = set()
    measured = []
    for index, row in enumerate(rows[offset:offset + STRIDE]):
        tokens = min(10_240, max(1, row["input_length"] // 4))
        blocks = row["hash_ids"][:(tokens - 1) // 128]
        prefixes = [tuple(blocks[:i]) for i in range(1, len(blocks) + 1)]
        shared = 128 * sum(prefix in prior_prefixes for prefix in prefixes)
        prior_prefixes.update(prefixes)
        if index >= WARMUP:
            measured.append((row["timestamp"], tokens, shared))
    n_pairs = 0
    n_heads = 0
    for index, (timestamp, tokens, shared) in enumerate(measured):
        if tokens - shared < 2048:
            continue
        followers = sum(
            later_time - timestamp <= 1000 and 2 * later_shared >= later_tokens
            for later_time, later_tokens, later_shared in measured[index + 1:]
        )
        n_pairs += followers
        n_heads += followers > 0
    counts = Counter(timestamp for timestamp, _, _ in measured)
    return dict(
        offset=offset, first_timestamp_ms=measured[0][0], last_timestamp_ms=measured[-1][0],
        span_ms=measured[-1][0] - measured[0][0], distinct_timestamps=len(counts),
        peak_tied_arrivals=max(counts.values()), long_requests=sum(tokens >= 2048 for _, tokens, _ in measured),
        half_shared_requests=sum(2 * shared >= tokens for _, tokens, shared in measured),
        cold_heads_with_hot_followers=n_heads, cold_head_hot_follower_pairs=n_pairs,
    )


def select(content: bytes) -> dict:
    rows = sorted((json.loads(line) for line in content.splitlines()), key=lambda row: row["timestamp"])
    if len(rows) != GROUPS[-1][1]:
        raise ValueError("Unexpected pinned trace length")
    reserved_ranges = [(0, 8000), *((offset, offset + STRIDE) for offset in DEVELOPMENT)]
    chosen = []
    pools = []
    for start, end in GROUPS:
        offsets = [
            offset for offset in range(0, len(rows), STRIDE)
            if start <= offset and offset + STRIDE <= end
            and all(offset + STRIDE <= lo or offset >= hi for lo, hi in reserved_ranges)
        ]
        features = [window_features(rows, offset) for offset in offsets]
        ordinary = min(features, key=lambda row: hashlib.sha256(
            f"{SALT}:{row['offset']}".encode()).hexdigest())
        enriched = max((row for row in features if row != ordinary), key=lambda row: (
            row["cold_heads_with_hot_followers"], row["cold_head_hot_follower_pairs"],
            row["peak_tied_arrivals"], -row["offset"],
        ))
        chosen.extend([dict(cohort="ordinary", **ordinary), dict(cohort="enriched", **enriched)])
        pools.append(dict(band=[start, end], candidates=features))
    return dict(selected=chosen, pools=pools)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, default=Path("toolagent_trace.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(select(verified_trace(args.trace)), indent=2) + "\n")
