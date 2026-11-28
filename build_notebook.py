"""Build the self-contained Colab notebook from the two tracked Python modules."""

import json
from pathlib import Path
from textwrap import dedent

ROOT = Path(__file__).resolve().parent
cells = []


def add(kind: str, name: str, source: str) -> None:
    cell = dict(cell_type=kind, id=name, metadata={"id": name},
                source=dedent(source).strip().splitlines(keepends=True))
    if kind == "code":
        cell.update(execution_count=None, outputs=[])
    cells.append(cell)


def embed(source_file: str, cell_id: str) -> None:
    add("code", cell_id, f"%%writefile {source_file}\n{(ROOT / source_file).read_text()}")
    cells[-1]["metadata"]["collapsed"] = True


add("markdown", "overview", """
    # Fairway prefill scheduling lab

    **Question.** When does cache-aware ordering delay a request's first prefill
    chunk over multiple steps? What is the price of reserving a first chunk for
    the oldest request?

    Run sections 1 and 2 on a CPU. Section 3 is opt-in and uses a CUDA GPU. The
    expected controlled result is 40 skipped steps under Fairway and 4 with the
    reservation. Step numbering starts at zero.

    The CPU replay uses a fixed step duration, reusable-prefix LRU, and one
    output token per request. Colab's GPU section uses actual vLLM allocation
    and a controlled synthetic workload.

    [Fairway Algorithm 1 and Appendix A](https://arxiv.org/abs/2611.02082) ·
    [Mooncake FAST’25 trace](https://github.com/kvcache-ai/Mooncake/tree/3cca71daccf2a7afb8fe3f0295358f70e3a69fdb/FAST25-release)
""")
add("markdown", "cpu-section", """
    ## 1. Check the scheduling rule

    The first cell writes the local replay module. The next cell checks the
    paper's five-hit example and tests a 10,240-token miss against a 40-step
    flood of cache hits. The guard waits for four eligible bypasses and reserves
    up to 256 tokens when an oldest request has at least four times the
    available token budget in uncached work.
""")
embed("fairway_lab.py", "replay-module")
add("code", "synthetic-check", """
    import json
    from pathlib import Path
    from fairway_lab import self_check

    synthetic = self_check()
    Path("results").mkdir(exist_ok=True)
    Path("results/synthetic.json").write_text(json.dumps(synthetic, indent=2))
    for row in synthetic:
        print(row["policy"], "first step =", row["first_step"],
              "oldest bypasses =", row["head_bypasses"])
""")
add("markdown", "trace-section", """
    ## 2. Replay the public Mooncake agent trace

    The download is pinned to a commit and verified by SHA-256. The default
    settings use two disjoint, chronological 4,000-request windows. The first
    128 arrivals of each window warm the cache and are excluded from metrics.
    Arrival timestamps are stretched uniformly to define offered load in raw
    prompt tokens. Effective load depends on cache reuse.

    Use **long-start p99** and **short-request median TTFT** to see the tradeoff.
    The long cohort is fixed by prompt length. The heavy cohort is measured
    from uncached work at admission and can differ by policy. All CPU times
    are simulated milliseconds.
""")
add("code", "trace-run", """
    from fairway_lab import run_trace

    OFFSETS = (0, 4000)
    REQUESTS_PER_WINDOW = 4000
    WARMUP = 128
    LOADS = (0.9, 1.3)
    LENGTH_DIVISOR = 1

    trace = Path("toolagent_trace.jsonl")
    comparisons = []
    for offset in OFFSETS:
        rows = run_trace(
            trace, Path(f"results/mooncake-{offset}"),
            offset=offset, limit=REQUESTS_PER_WINDOW, warmup=WARMUP,
            length_divisor=LENGTH_DIVISOR, loads=LOADS,
        )
        comparisons.extend({"offset": offset, **row} for row in rows)
        print(f"Finished offset {offset}")
""")
add("code", "trace-results", """
    import matplotlib.pyplot as plt
    import pandas as pd

    comparison = pd.DataFrame(comparisons)
    selected = comparison[comparison["policy"].isin(["fcfs", "k-lpm-8", "fairway", "fairway-guard"])]
    columns = ["offset", "offered_raw_load", "policy", "short_ttft_p50_ms",
               "long_start_p99_ms", "max_head_bypasses", "guard_starts"]
    display(selected[columns].round(1).reset_index(drop=True))

    fig, axes = plt.subplots(1, len(LOADS), figsize=(6 * len(LOADS), 4), squeeze=False)
    for ax, load in zip(axes[0], LOADS, strict=True):
        at_load = selected[selected["offered_raw_load"] == load]
        for policy, group in at_load.groupby("policy"):
            ax.scatter(group["short_ttft_p50_ms"] / 1000, group["long_start_p99_ms"] / 1000,
                       label=policy)
        ax.set(title=f"Offered raw load {load:g}", xlabel="Short requests, median TTFT (s)",
               ylabel="Long requests, p99 start delay (s)")
        ax.grid(alpha=0.2)
        ax.legend()
    fig.tight_layout()
    plt.show()
""")
add("code", "weight-replay", """
    from fairway_lab import Config

    weights = (2, 4, 5, 6, 8)
    weight_rows = []
    for weight in weights:
        for offset in OFFSETS:
            rows = run_trace(
                trace, Path(f"results/weight-sweep/cpu-{weight}-{offset}"),
                offset=offset, limit=REQUESTS_PER_WINDOW, warmup=WARMUP,
                length_divisor=LENGTH_DIVISOR, loads=LOADS,
                config=Config(weight=weight, block_tokens=512 // LENGTH_DIVISOR),
                policies=("fairway", "fairway-guard"),
            )
            weight_rows.extend({"offset": offset, **row} for row in rows)
    weight_comparison = pd.DataFrame(weight_rows)
    weight_comparison.to_csv("results/weight-sweep/cpu-summary.csv", index=False)
    display(weight_comparison[["weight", *columns]].round(1).reset_index(drop=True))
""")
add("markdown", "gpu-section", """
    ## 3. Run the Fairway weight sweep on a CUDA GPU

    Select a GPU runtime in Colab, reconnect, and run section 1 again if the
    runtime reset. The driver below warms an identical 8,192-token prefix for
    every policy and verifies the observed cache hits. It measures actual
    first chunks through the vLLM 0.16.0 scheduler. It uses Qwen2.5-1.5B by
    default for a small single-GPU run.

    Set `RUN_GPU = True` only when ready to install vLLM and load model weights.
    The control injects eight requests per engine round. The default sweep
    compares weights 2, 4, 5, 6, and 8 with the same offered requests. The
    guard runs at weight 4 as a separate control. GPU TTFT includes harness
    overhead. Scheduler steps and first chunk sizes are the primary metrics.
""")
embed("fairway_gpu.py", "gpu-module")
add("code", "gpu-preflight", """
    import subprocess
    import sys
    from pathlib import Path

    RUN_GPU = False
    GPU_WEIGHTS = (2, 4, 5, 6, 8)
    if RUN_GPU:
        if not Path("fairway_lab.py").is_file():
            raise RuntimeError("Run the replay module cell after reconnecting the runtime")
        subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                        "--format=csv,noheader"], check=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "vllm==0.16.0"], check=True)
    else:
        print("GPU section is disabled. Set RUN_GPU = True to install and run it.")
""")
add("code", "gpu-run", """
    if RUN_GPU:
        subprocess.run([sys.executable, "fairway_gpu.py", "--rounds", "12",
                        "--weights", *map(str, GPU_WEIGHTS),
                        "--out", "results/gpu"], check=True)
        import pandas as pd
        display(pd.read_csv("results/gpu/gpu-summary.csv").round(2))
""")
add("markdown", "result-export", """
    ## 4. Export the results

    This cell bundles the synthetic checks, trace settings, per-request CSVs,
    and any GPU results so the run can be reviewed from another machine.
""")
add("code", "export-run", """
    import shutil

    if Path("results").is_dir():
        archive = shutil.make_archive("fairway-results", "zip", "results")
        print(archive)
        try:
            from google.colab import files
        except ImportError:
            pass
        else:
            files.download(archive)
""")

notebook = dict(
    cells=cells,
    metadata={
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "colab": {"provenance": []},
    },
    nbformat=4, nbformat_minor=5,
)
(ROOT / "Fairway_Lab.ipynb").write_text(json.dumps(notebook, indent=2) + "\n", encoding="utf-8")
