"""Build the standalone Colab notebook for the retrospective pilot remeasurement."""

import json
from pathlib import Path
from textwrap import dedent

ROOT = Path(__file__).resolve().parent
WORK = "/content/fairway_pilot_timing_t4"


def set_source(cell: dict, source: str) -> None:
    cell["source"] = source.splitlines(keepends=True)


def prose(cell: dict, source: str) -> None:
    set_source(cell, dedent(source).strip() + "\n")


def replace(cell: dict, old: str, new: str) -> None:
    source = "".join(cell["source"])
    if old not in source:
        raise ValueError(f"The shared notebook template changed in cell {cell['id']}")
    set_source(cell, source.replace(old, new))


def embed(name: str) -> dict:
    identifier = Path(name).stem.replace("_", "-")
    source = f"%%writefile {WORK}/{name}\n{(ROOT / name).read_text(encoding='utf-8')}"
    return dict(
        cell_type="code", id=identifier, metadata={"id": identifier, "collapsed": True},
        source=source.splitlines(keepends=True), execution_count=None, outputs=[],
    )


notebook = json.loads((ROOT / "Fairway_Paired_T4.ipynb").read_text(encoding="utf-8"))
cells = {cell["id"]: cell for cell in notebook["cells"]}
prose(cells["overview"], """
    # Fairway GPU pilot timing remeasurement

    Select **Runtime → Change runtime type → T4 GPU**, then **Runtime → Run all**.
    This standalone notebook replays the historical pilot windows at Mooncake
    offsets 0, 8,000, and 16,000 at the original arrival scale of 1.0. It
    compares Fairway at weight 4 with the first-chunk guard at weight 4 and
    measures how long each request spends in each part of the wait for its first
    prefill chunk.

    Each two-policy block uses the same eight warmup and 48 measured requests
    for both policies. The second repeat reverses policy and window order.
    Results are separate from the primary paired experiment.

    Each completed block puts a ZIP download link in the cell output and
    attempts a download as the replay continues. If automatic downloads are
    blocked, click the link or use the Files pane under
    `fairway_pilot_timing_t4/results/t4-pilot-timing/`.
""")
prose(cells["running-help"], """
    ## Run and export

    Leave `BLOCKS` empty to run all six blocks. If the runtime stays connected,
    rerun this cell to pick up its local checkpoints. To recover after a runtime
    reset, upload previously downloaded pilot timing ZIPs to `/content` in the
    Colab Files pane before rerunning. The runner validates their fingerprints
    and refuses conflicting cases.
""")

replace(cells["runtime-directory"], "/content/fairway_paired_t4", WORK)
replace(cells["preflight"], '"fairway_paired_gpu.py"', '"fairway_pilot_timing_gpu.py"')
replace(cells["preflight"], '"fairway_paired_config.json"', '"fairway_pilot_timing_config.json"')
replace(cells["paired-run"], "results/t4-paired", "results/t4-pilot-timing")
replace(cells["paired-run"], "fairway-paired-block-*.zip", "fairway-pilot-timing-block-*.zip")
replace(cells["paired-summary"], "of 40 cases", "of 12 cases")

notebook["cells"] = [
    cells["overview"], cells["runtime-directory"],
    *(embed(name) for name in (
        "fairway_lab.py", "fairway_gpu.py", "fairway_trace_gpu.py", "fairway_paired_gpu.py",
        "fairway_pilot_timing_config.json", "fairway_pilot_timing_gpu.py",
    )),
    *(cells[cell] for cell in ("preflight", "running-help", "paired-run", "paired-summary")),
]
(ROOT / "Fairway_Pilot_Timing_T4.ipynb").write_text(json.dumps(notebook, indent=2) + "\n", encoding="utf-8")
