"""Plot the primary marked-trace replay using its archived paired estimates."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from admission.plot_dispatch import BLUE, OCHRE, RULE, line, point, write


def height(value):
    return 56 + 4.5 * (value + 6)


def interval(canvas, x, estimate, color, *, open_marker=False):
    mean, low, high = estimate
    bottom, top = height(low), height(high)
    line(canvas, x, bottom, x, top, color=color, width=1.15)
    line(canvas, x - 3, bottom, x + 3, bottom, color=color, width=1.15)
    line(canvas, x - 3, top, x + 3, top, color=color, width=1.15)
    point(canvas, x, height(mean), color, open_marker=open_marker)


def plot(source: Path, output: Path):
    with source.open(newline="") as infile:
        rows = [r for r in csv.DictReader(infile) if r["cell"] == "trace_40kv"]
    estimates = {
        (r["horizon"], r["metric"]): tuple(float(r[k]) for k in ("mean", "low95", "high95"))
        for r in rows
    }
    sample = next(r for r in rows if r["horizon"] == "drain" and r["metric"] == "first_token_area")

    fonts = Path(reportlab.__file__).with_name("fonts")
    pdfmetrics.registerFont(TTFont("Vera", str(fonts / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont("Vera Bold", str(fonts / "VeraBd.ttf")))
    canvas = Canvas(str(output), pagesize=(510, 189), invariant=True)
    canvas.setTitle("Mooncake ToolAgent trace dispatch effects")
    write(canvas, 12, 176, "Mooncake ToolAgent replay with 40 KV blocks", size=10, bold=True)
    write(canvas, 498, 176, f"{sample['windows']} windows, {sample['sites']} decisions", size=8, align="right")
    write(canvas, 55, 157, "(a) Whole-workload effect by horizon", size=9, bold=True)
    write(canvas, 286, 157, "(b) Drain effect by arrival cohort", size=9, bold=True)

    left, right = (55, 255), (286, 498)
    for panel in (left, right):
        line(canvas, panel[0], height(-6), panel[1], height(-6))
        line(canvas, panel[0], height(-6), panel[0], height(14))
        for tick in (-5, 0, 5, 10):
            y = height(tick)
            if tick == 0:
                canvas.setDash(2, 2)
                line(canvas, panel[0], y, panel[1], y)
                canvas.setDash()
            else:
                line(canvas, panel[0], y, panel[1], y, color=RULE)
            if panel == left:
                label = str(tick) if tick <= 0 else f"+{tick}"
                write(canvas, panel[0] - 5, y - 3, label, align="right")

    canvas.saveState()
    canvas.translate(13, 101)
    canvas.rotate(90)
    write(canvas, 0, 0, "Change in pre-first-token area", align="center")
    write(canvas, 0, -10, "(request × time units)", align="center", size=7)
    canvas.restoreState()

    for x, (key, label) in zip((80, 130, 180, 230),
                               (("8", "8"), ("32", "32"), ("128", "128"), ("drain", "Drain"))):
        interval(canvas, x, estimates[key, "first_token_area"], BLUE)
        write(canvas, x, 42, label, align="center")
    write(canvas, 155, 25, "Follow-up horizon (time units)", align="center")

    cohorts = (
        (320, "visible_first_token_area", "Visible at", "branch", OCHRE),
        (392, "future_first_token_area", "Arrived", "later", OCHRE),
        (464, "first_token_area", "All", "arrivals", BLUE),
    )
    for x, metric, label, second_line, color in cohorts:
        interval(canvas, x, estimates["drain", metric], color, open_marker=color == OCHRE)
        write(canvas, x, 42, label, align="center")
        write(canvas, x, 31, second_line, align="center")

    write(canvas, 12, 9, "Paired means and pointwise 95% temporal-cluster bootstrap intervals.", size=7)
    canvas.showPage()
    canvas.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("artifacts/admission/trace-sim-summary.csv"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/admission/trace-effects.pdf"))
    args = parser.parse_args()
    plot(args.input, args.output)


if __name__ == "__main__":
    main()
