"""Plot the measured Fairway/4 wait partition for the locked paired replay."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

CATEGORIES = [
    ("ingest_lag_ms", "Ingestion", "#c4c4c4"),
    ("pre_head_residence_ms", "Before head", "#85b6ce"),
    ("head_running_budget_ms", "Running work filled budget", "#37648a"),
    ("head_bypass_ms", "Later-ranked admission", "#cf6b32"),
    ("head_other_ms", "Other head time", "#dacba8"),
]


def draw(source, output):
    groups = defaultdict(list)
    with source.open() as stream:
        for row in csv.DictReader(stream):
            if (row["policy"], row["weight"]) == ("fairway", "4") and int(row["prompt_tokens"]) >= 2048:
                key = int(row["offset"]), 1 / float(row["time_scale"]), int(row["repeat"])
                groups[key].append(row)
    if not groups:
        raise ValueError("No measured long Fairway/4 requests in the input")
    keys = sorted(groups)
    fig, axes = plt.subplots(1, 2, figsize=(10.1, .42 * len(keys) + 2.30))
    for ax, panel in zip(axes, ("All long requests", "Long requests bypassed at least four times")):
        for i, key in enumerate(keys):
            rows = groups[key]
            if ax == axes[1]:
                rows = [r for r in rows if int(r["bypass_steps"]) >= 4]
            total = sum(float(r["start_ms"]) for r in rows)
            if not total:
                ax.text(1, i, "No qualifying request", color="#555555", fontsize=8.5, va="center")
                continue
            left = 0
            for col, _, color in CATEGORIES:
                width = 100 * sum(float(r[col]) for r in rows) / total
                ax.barh(i, width, left=left, color=color, height=.62, linewidth=0)
                left += width
            bypass_share = 100 * sum(float(r["head_bypass_ms"]) for r in rows) / total
            ax.text(101.6, i, f"{len(rows)} / {bypass_share:.1f}%", fontsize=8.5, va="center")
        for i, (current, following) in enumerate(zip(keys, keys[1:])):
            if current[:2] != following[:2]:
                ax.axhline(i + .5, color="#d1d1d1", lw=.6)
        ax.set_xlim(0, 129)
        ax.set_ylim(len(keys) - .45, -.75)
        ax.set_title(panel, loc="left", fontsize=11.5, weight="bold", pad=16)
        ax.text(101, -.57, "n / bypass", ha="left", va="center", fontsize=8, color="#555555")
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xlabel("Share of summed first-dispatch wait (%)", fontsize=9)
        ax.set_yticks(range(len(keys)))
        ax.tick_params(length=0, labelsize=8.5)
        ax.spines[["right", "top", "left"]].set_visible(False)
        ax.spines["bottom"].set_bounds(0, 100)
        if ax == axes[0]:
            ax.set_yticklabels([f"{o:,}  ·  {rate:g}×  ·  R{r}" for o, rate, r in keys])
        else:
            ax.set_yticklabels([])
    fig.subplots_adjust(left=.14, right=.985, top=.81, bottom=.21, wspace=.08)
    fig.text(.015, .957, "Where long requests waited under default Fairway", fontsize=16, weight="bold")
    fig.text(.015, .898, "Mooncake window offset, arrival rate relative to the trace, and repeat (R).",
             fontsize=10, color="#444444")
    fig.legend(handles=[Patch(color=c, label=label) for _, label, c in CATEGORIES],
               loc="lower center", ncol=5, frameon=False, fontsize=9)
    fig.savefig(output, dpi=200, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    draw(args.csv, args.output)
