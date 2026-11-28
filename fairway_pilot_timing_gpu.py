"""Remeasure the archived Mooncake pilot windows on one Tesla T4."""

from __future__ import annotations

import sys
from pathlib import Path

import fairway_paired_gpu as paired

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "fairway_pilot_timing_config.json"
CONFIG_SHA256 = "536ed78a63545dec7d81ca5f6d881833896c9fca417529aaba9edb154d4fe228"
DEFAULT_OUT = "results/t4-pilot-timing"


class PilotRun(paired.Run):
    def export_block(self, block: dict) -> Path:
        archive = super().export_block(block)
        return archive.replace(archive.with_name(f"fairway-pilot-timing-block-{block['block']:02d}.zip"))


def main() -> None:
    # The primary runner fingerprints and validates through these bindings.
    # Set them only for this CLI invocation so importing the wrapper is inert.
    bindings = dict(
        CONFIG_PATH=CONFIG_PATH,
        CONFIG_SHA256=CONFIG_SHA256,
        SOURCES=(*paired.SOURCES, Path(__file__).name),
        Run=PilotRun,
        __doc__=__doc__,
    )
    previous = {name: getattr(paired, name) for name in bindings}
    argv = sys.argv
    try:
        vars(paired).update(bindings)
        sys.argv = [argv[0], "--out", DEFAULT_OUT, *argv[1:]]
        paired.main()
    finally:
        sys.argv = argv
        vars(paired).update(previous)


if __name__ == "__main__":
    main()
