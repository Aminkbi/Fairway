"""Build a standalone private Colab notebook for the frozen T4 study."""
from __future__ import annotations

import json
from pathlib import Path
from textwrap import dedent

from fairway_feasibility_gpu import CONFIG, SOURCES

ROOT = Path(__file__).resolve().parent
WORK = "/content/fairway_feasibility_t4"


def cell(kind: str, name: str, source: str) -> dict:
    data = dict(cell_type=kind, id=name, metadata={"id": name},
                source=(dedent(source).strip() + "\n").splitlines(keepends=True))
    if kind == "code":
        data.update(execution_count=None, outputs=[])
    return data


def main() -> None:
    cells = [
        cell("markdown", "overview", """
            # Fairway first-chunk feasibility on a Tesla T4

            Select **Runtime → Change runtime type → T4 GPU**. Run the development block first.
            The development block checks that the probe preserves native admissions and token
            allocations under fixed ingress, then exercises prefix-matched single reservations.
            After it succeeds, set `DEVELOPMENT_ONLY = False` in the run cell to collect the locked
            holdout blocks. Restart with the saved block ZIPs uploaded to `/content` to retain
            completed measurements. Keep the notebook restricted to your own account.
        """),
        cell("code", "setup", f"""
            from pathlib import Path
            from time import monotonic

            work = Path({WORK!r})
            work.mkdir(exist_ok=True)
            if 'runtime_started' not in globals():
                runtime_started = monotonic()
        """),
    ]
    for name in (*SOURCES, CONFIG.name):
        source = (ROOT / name).read_text(encoding="utf-8")
        embedded = cell("code", Path(name).stem.replace("_", "-"), f"%%writefile {WORK}/{name}\n{source}")
        embedded["metadata"]["collapsed"] = True
        cells.append(embedded)
    cells.append(cell("code", "preflight", """
        from importlib.metadata import PackageNotFoundError, version
        import json
        import subprocess
        import sys

        command = [sys.executable, '-u', 'fairway_feasibility_gpu.py']
        subprocess.run([*command, '--preflight'], cwd=work, check=True)
        config = json.loads((work / 'fairway_feasibility_config.json').read_bytes())
        try:
            installed = version('vllm')
        except PackageNotFoundError:
            installed = None
        if installed != config['vllm']:
            subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
                            f"vllm=={config['vllm']}"], cwd=work, check=True)
    """))
    cells.append(cell("markdown", "run-help", """
        ## Run and download

        Set `BLOCKS` only to resume partway through the locked holdout sequence. The output directory
        also contains diagnostics for a partially completed block. Each finished block immediately
        adds a download link and attempts a browser download. If automatic downloads are blocked,
        click the output link or use the Colab Files pane
        to download the ZIP from `fairway_feasibility_t4/results`. Download the console log if
        the run stops before finishing. If you recover on a new runtime, set `PRIOR_GPU_SECONDS`
        to the free GPU time already used, retaining the original 120-minute total budget.
    """))
    cells.append(cell("code", "run", """
        from base64 import b64encode
        from IPython.display import Javascript, display
        from shutil import copyfile
        from zipfile import ZipFile

        DEVELOPMENT_ONLY = True
        BLOCKS = []
        PRIOR_GPU_SECONDS = 0
        output = work / 'results'
        output.mkdir(exist_ok=True)
        for archive in Path('/content').glob('fairway-feasibility-block-*.zip'):
            target = output / archive.name
            if target.exists() and target.read_bytes() != archive.read_bytes():
                raise RuntimeError(f'Conflicting checkpoint {archive.name}')
            if not target.exists():
                copyfile(archive, target)

        remaining = 60 * config['gpu_max_usable_minutes'] - PRIOR_GPU_SECONDS - (monotonic() - runtime_started)
        if remaining <= 0:
            raise RuntimeError('The frozen free-compute time cap has been reached')
        args = ['--out', str(output), '--budget-seconds', str(remaining)]
        if DEVELOPMENT_ONLY:
            args.append('--development')
        else:
            print('Confirming the development export', flush=True)
            development = output / 'fairway-feasibility-block-00.zip'
            subprocess.run([*command, '--verify', str(development)], cwd=work, check=True)
            with ZipFile(development) as bundle:
                observations = json.loads(bundle.read('block.json'))
            if not observations['observation_validation']['matched'] or not any(
                    pair['matched'] for pair in observations['pairs']):
                raise RuntimeError('Development must validate the probe and a prefix-matched intervention')
            if BLOCKS:
                args.extend(['--blocks', *map(str, BLOCKS)])
        def offer_download(path):
            payload = b64encode(path.read_bytes()).decode('ascii')
            display(Javascript(f'''(() => {{
              const bytes = Uint8Array.from(atob({json.dumps(payload)}), ch => ch.charCodeAt(0));
              const link = document.createElement('a');
              link.href = URL.createObjectURL(new Blob([bytes], {{type: 'application/octet-stream'}}));
              link.download = {json.dumps(path.name)};
              link.textContent = `Download ${{link.download}}`;
              document.body.appendChild(link);
              link.click();
            }})();'''))

        log_name = 'development-console.log' if DEVELOPMENT_ONLY else 'holdout-console.log'
        with (output / log_name).open('a') as log:
            with subprocess.Popen([*command, *args], cwd=work, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, bufsize=1) as process:
                for line in process.stdout:
                    print(line, end='', flush=True)
                    log.write(line)
                    log.flush()
                    if line.startswith('EXPORT_READY '):
                        offer_download(Path(line.removeprefix('EXPORT_READY ').strip()))
                status = process.wait()
        if status:
            offer_download(output / log_name)
            raise subprocess.CalledProcessError(status, [*command, *args])
    """))
    notebook = dict(cells=cells, metadata={
        "accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    }, nbformat=4, nbformat_minor=5)
    (ROOT / "Fairway_Feasibility_T4.ipynb").write_text(json.dumps(notebook, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
