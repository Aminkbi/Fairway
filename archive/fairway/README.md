# When Is It Worth Reserving a First Chunk in Fairway?

This independent study asks when a cache-aware LLM scheduler should give the oldest waiting request a small first chunk. We measure where long requests wait, replay single admissions on native vLLM, and test whether two scheduling rules identify worthwhile interventions.

**Finding.** In the primary queue measurements, 81.1% of long-request wait elapsed behind an older waiting request. On the T4 holdout, all 16 matched reservations from complete blocks advanced first dispatch by at least 100 ms. Four met the predeclared latency tradeoff. Both rules missed all four. The evidence supports keeping default Fairway in this setting. The two-hour GPU cap allowed seven of 16 planned holdout blocks and no second repeats.

- [Read the paper](Fairway-study.pdf) or [edit the LaTeX source](MANUSCRIPT.tex).
- [See the methods](../../docs/methods.md), [study results](../../docs/studies.md), and [frozen holdout protocol](../../FEASIBILITY_PROTOCOL_2026-11-28.md).
- [Inspect the artifact inventory](../../artifacts/README.md) and [native paired analysis](../../artifacts/feasibility/analysis-t4/paired-analysis.md).

## Reproduce the reported results

Use Python 3.10 or later from the repository root. The following commands use bundled experiment exports and the Python standard library. They run on CPU without network access. Results go to a local, ignored directory.

```sh
python -m unittest discover
python analyze_feasibility.py artifacts/feasibility/t4/fairway-feasibility-block-*.zip \
  --out results/reproduction/native
python analyze_feasibility.py --partial artifacts/feasibility/t4/fairway-feasibility-partial-08.zip \
  --out results/reproduction/native-partial
```

The queue-residence audit and displacement analysis rebuild the earlier results from the paired exports.

```sh
mkdir -p results/reproduction/queue
python audit_fairway_wait.py artifacts/t4-paired/fairway-paired-block-*.zip \
  --out results/reproduction/queue/queue-residence.csv
python analyze_displacement.py artifacts/t4-paired/fairway-paired-block-*.zip \
  --out results/reproduction/queue
python analyze_fairway.py artifacts/t4-pilot-timing/fairway-pilot-timing-block-*.zip \
  --out results/reproduction/retrospective.md
```

## Run the experiments

The simulator downloads the pinned Mooncake trace if it is missing and checks its SHA-256. It uses a fixed batch time and a modeled KV cache.

```sh
python fairway_reservation_sim.py --out results/reproduction/simulator
python analyze_feasibility.py results/reproduction/simulator/cases/*/block.json \
  --out results/reproduction/simulator-analysis
```

For native timing, upload the standalone [T4 notebook](../../Fairway_Feasibility_T4.ipynb) to Colab, select a T4, and run the development check first. Then set `DEVELOPMENT_ONLY = False` in its run cell to start the locked holdout plan. Download each completed block when it appears. The [native runner](../../fairway_feasibility_gpu.py) also supports `--plan`, `--preflight`, and `--verify`. The [study guide](../../docs/studies.md) lists the earlier experiments and how to regenerate their notebooks.

## Rebuild the paper

Run from the repository root. The source resolves figures relative to that directory.

```sh
mkdir -p results/fairway-paper
pdflatex -output-directory=results/fairway-paper archive/fairway/MANUSCRIPT.tex
pdflatex -output-directory=results/fairway-paper archive/fairway/MANUSCRIPT.tex
```

## Attribution

The study follows the published [Fairway scheduling algorithm](https://arxiv.org/abs/2611.02082) by Alikhani et al. The workload comes from the [pinned Mooncake trace release](https://github.com/kvcache-ai/Mooncake/tree/3cca71daccf2a7afb8fe3f0295358f70e3a69fdb/FAST25-release), and native execution uses [vLLM 0.16.0](https://github.com/vllm-project/vllm/tree/v0.16.0).

## Citation and license

Cite the study as Mohammad Amin Khan Babaei (2026), *When Is It Worth Reserving a First Chunk in Fairway?* [Citation metadata](CITATION.cff)

The [MIT license](../../LICENSE) covers the original research code and its software documentation. The manuscript, experimental results, and third-party materials are outside that grant.
