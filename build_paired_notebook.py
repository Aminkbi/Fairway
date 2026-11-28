"""Build the standalone Colab notebook for the locked T4 experiment."""

import json
from pathlib import Path
from textwrap import dedent

ROOT = Path(__file__).resolve().parent
WORK = "/content/fairway_paired_t4"
cells = []


def add(kind: str, name: str, source: str) -> None:
    cell = dict(cell_type=kind, id=name, metadata={"id": name}, source=source.splitlines(keepends=True))
    if kind == "code":
        cell.update(execution_count=None, outputs=[])
    cells.append(cell)


def prose(name: str, source: str) -> None:
    add("markdown", name, dedent(source).strip() + "\n")


def code(name: str, source: str) -> None:
    add("code", name, dedent(source).strip() + "\n")


def embed(name: str) -> None:
    add("code", Path(name).stem.replace("_", "-"),
        f"%%writefile {WORK}/{name}\n{(ROOT / name).read_text(encoding='utf-8')}")
    cells[-1]["metadata"]["collapsed"] = True


prose("overview", """
    # Fairway paired Mooncake replay on a Tesla T4

    Select **Runtime → Change runtime type → T4 GPU**, then **Runtime → Run all**.
    This notebook checks for a Tesla T4 before installing vLLM or loading the model.
    It writes experiment files to a dedicated runtime directory.

    The protocol compares FCFS, k-LPM at 8, Fairway at weights 4 and 6, and the
    first-chunk guard at weight 4. It uses Mooncake offsets 4,000 and 12,000,
    two arrival time scales (1.0 and 0.5), and two repeats. Each block replays
    the same 48 measured arrivals under all five policies, with eight identical
    cache warmup requests per policy. Policy order reverses on the second repeat.

    The run checkpoints every completed policy case. Each five-policy block
    puts a ZIP download link in the cell output and attempts to download it
    as the replay continues. If automatic downloads are blocked, click the
    link or use the Files pane under `fairway_paired_t4/results/t4-paired/`.
""")
code("runtime-directory", f"""
    from pathlib import Path

    work = Path("{WORK}")
    work.mkdir(parents=True, exist_ok=True)
""")
for filename in ("fairway_lab.py", "fairway_gpu.py", "fairway_trace_gpu.py",
                 "fairway_paired_config.json", "fairway_paired_gpu.py"):
    embed(filename)
code("preflight", """
    from importlib.metadata import PackageNotFoundError, version
    import json
    import subprocess
    import sys

    driver = [sys.executable, "-u", "fairway_paired_gpu.py"]
    subprocess.run([*driver, "--preflight"], cwd=work, check=True)
    pinned = json.loads((work / "fairway_paired_config.json").read_text())["vllm"]
    try:
        installed = version("vllm")
    except PackageNotFoundError:
        installed = None
    if installed != pinned:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
             f"vllm=={pinned}"],
            cwd=work, check=True,
        )
""")
prose("running-help", """
    ## Run and export

    Leave `BLOCKS` empty to run all eight blocks. If the runtime stays connected,
    rerun the cell to pick up its local checkpoints. To recover after a runtime
    reset, upload previously downloaded block ZIPs to `/content` in the Colab
    Files pane before rerunning. The runner validates their fingerprints and
    refuses conflicting cases. The output link contains the ZIP and works
    while the GPU is running the next block.
""")
code("paired-run", """
    from base64 import b64encode
    from IPython.display import Javascript, display

    def offer_block_download(path):
        payload = b64encode(path.read_bytes()).decode("ascii")
        display(Javascript(f'''
        (() => {{
          const name = {json.dumps(path.name)};
          const bytes = Uint8Array.from(atob({json.dumps(payload)}), value => value.charCodeAt(0));
          const link = document.createElement("a");
          link.href = URL.createObjectURL(new Blob([bytes], {{type: "application/zip"}}));
          link.download = name;
          link.textContent = `Download ${{name}}`;
          const row = document.createElement("div");
          row.appendChild(link);
          document.body.appendChild(row);
          link.click();
        }})();
        '''))

    BLOCKS = []
    output = work / "results/t4-paired"
    prior = sorted(Path("/content").glob("fairway-paired-block-*.zip"))
    command = [*driver, "--out", str(output)]
    if BLOCKS:
        command.extend(["--blocks", *map(str, BLOCKS)])
    if prior:
        command.extend(["--resume-zip", *map(str, prior)])

    with subprocess.Popen(command, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, bufsize=1) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            if line.startswith("EXPORT_READY "):
                path = Path(line.removeprefix("EXPORT_READY ").strip())
                try:
                    offer_block_download(path)
                except OSError as error:
                    print(f"Could not embed {path.name}. The archive is in the Files pane. {error}", flush=True)
        status = process.wait()
        if status:
            raise subprocess.CalledProcessError(status, command)
""")
code("paired-summary", """
    import csv
    from IPython.display import display
    import pandas as pd

    with (output / "summary.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    table = pd.read_csv(output / "summary.csv")
    display(table[["block", "offset", "time_scale", "repeat", "policy", "weight", "requests",
                   "long_requests", "long_max_start_ms", "short_median_ttft_ms",
                   "max_head_bypasses", "running_full_head_steps", "guard_starts"]].round(2))
    print(f"Checkpointed {len(rows)} of 40 cases.")
""")
notebook = dict(
    cells=cells,
    metadata={
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "accelerator": "GPU",
        "colab": {"provenance": [], "gpuType": "T4"},
    },
    nbformat=4,
    nbformat_minor=5,
)
(ROOT / "Fairway_Paired_T4.ipynb").write_text(json.dumps(notebook, indent=2) + "\n", encoding="utf-8")
