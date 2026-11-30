"""Draw the paired CPU dispatch results from the published seed estimates."""

from __future__ import annotations

import argparse
import csv
from math import copysign, log10
from pathlib import Path

import reportlab
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


DEFAULT_INPUT = Path("artifacts/admission/sim-summary.csv")
DEFAULT_OUTPUT = Path("artifacts/admission/sim-effects.pdf")
INK = HexColor("#202c33")
AXIS = HexColor("#62727d")
RULE = HexColor("#dbe1e4")
BLUE = HexColor("#176796")
OCHRE = HexColor("#a44c22")


def write(canvas, x, y, value, *, size=8, bold=False, align="left"):
    canvas.setFont("Vera Bold" if bold else "Vera", size)
    canvas.setFillColor(INK)
    drawing = {"left": canvas.drawString, "right": canvas.drawRightString, "center": canvas.drawCentredString}
    drawing[align](x, y, value)


def line(canvas, x0, y0, x1, y1, *, color=AXIS, width=.55):
    canvas.setStrokeColor(color)
    canvas.setLineWidth(width)
    canvas.line(x0, y0, x1, y1)


def point(canvas, x, y, color, *, open_marker=False):
    canvas.setFillColor(white if open_marker else color)
    canvas.setStrokeColor(color)
    canvas.setLineWidth(1.05)
    if open_marker:
        diamond = canvas.beginPath()
        diamond.moveTo(x, y + 3)
        diamond.lineTo(x + 3, y)
        diamond.lineTo(x, y - 3)
        diamond.lineTo(x - 3, y)
        diamond.close()
        canvas.drawPath(diamond, fill=1, stroke=1)
    else:
        canvas.circle(x, y, 2.5, fill=1, stroke=0)


def symlog(value):
    magnitude = abs(value) / 2
    return copysign(magnitude if magnitude <= 1 else 1 + log10(magnitude), value)


def plot(path: Path, output: Path) -> None:
    with path.open(newline="") as infile:
        results = {(r["cell"], r["horizon"], r["metric"]):
                   tuple(float(r[k]) for k in ("mean", "low95", "high95"))
                   for r in csv.DictReader(infile)}

    font_path = Path(reportlab.__file__).with_name("fonts")
    pdfmetrics.registerFont(TTFont("Vera", str(font_path / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont("Vera Bold", str(font_path / "VeraBd.ttf")))
    canvas = Canvas(str(output), pagesize=(510, 170), invariant=True)
    canvas.setTitle("Paired dispatch effects")
    write(canvas, 12, 155, "(a) High load, tight KV", size=9, bold=True)
    write(canvas, 256, 155, "(b) Per-decision tradeoffs at drain", size=9, bold=True)

    def height(value):
        return 38 + 100 * (symlog(value) - symlog(-145)) / (symlog(116) - symlog(-145))

    line(canvas, 50, 38, 233, 38)
    line(canvas, 50, 38, 50, 138)
    for value in (-100, -10, -1, 0, 1, 10, 100):
        y = height(value)
        write(canvas, 44, y - 2.5, str(value), align="right")
        line(canvas, 47, y, 50, y)
    canvas.setDash(2, 2)
    line(canvas, 50, height(0), 233, height(0))
    canvas.setDash()
    for index, label in enumerate(("8", "32", "128", "Drain")):
        x = 74 + 46 * index
        estimate, low, high = results["high_tight", label.lower(), "first_token_area"]
        line(canvas, x, height(low), x, height(high), color=BLUE, width=1.05)
        for boundary in (low, high):
            line(canvas, x - 3, height(boundary), x + 3, height(boundary), color=BLUE, width=1.05)
        point(canvas, x, height(estimate), BLUE)
        write(canvas, x, 25, label, align="center")
    write(canvas, 144, 9, "Follow-up horizon (time units)", align="center")
    canvas.saveState()
    canvas.translate(11, 87)
    canvas.rotate(90)
    write(canvas, 0, 0, "Change in pre-first-token area", align="center")
    write(canvas, 0, -8, "(request x time units, symlog)", align="center", size=7)
    canvas.restoreState()

    rows = (
        ("high_tight", "Tight KV"),
        ("high_mid_kv", "Intermediate KV"),
        ("high_roomy", "Roomy KV"),
        ("high_expanded_continuation", "KV expansion after swap"),
        ("high_locality_continuation", "Locality-first continuation"),
    )
    for tick in range(0, 51, 10):
        x = 359 + 2.7 * tick
        line(canvas, x, 38, x, 138, color=RULE)
        write(canvas, x, 25, f"{tick}%", align="center")
    line(canvas, 359, 38, 494, 38)
    line(canvas, 359, 79, 494, 79, color=RULE)
    for index, (cell, label) in enumerate(rows):
        estimate, low, high = results[cell, "drain", "private_gain_system_loss"]
        y = 127 - 19 * index
        write(canvas, 353, y - 2.5, label, align="right")
        line(canvas, 359 + 270 * low, y, 359 + 270 * high, y, color=OCHRE, width=1.05)
        for boundary in (low, high):
            x = 359 + 270 * boundary
            line(canvas, x, y - 3, x, y + 3, color=OCHRE, width=1.05)
        point(canvas, 359 + 270 * estimate, y, OCHRE, open_marker=index >= 3)
    write(canvas, 426, 9, "Focal TTFT falls and system TTFT rises", align="center")
    canvas.showPage()
    canvas.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    plot(args.input, args.output)


if __name__ == "__main__":
    main()
