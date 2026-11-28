# Fairway prefill scheduling lab

This lab studies how long a request can remain in the waiting queue before it
receives its first prefill chunk. It implements Fairway's published Algorithm 1,
four controls (FCFS, LPM, k-LPM at 4 and 8), and an experimental first-chunk
reservation. The GPU driver uses native vLLM scheduling, cache allocation, and
execution through two hooks in a pinned release.

For the completed elapsed-wait study, start with the [review manuscript (PDF)](output/pdf/Fairway-study.pdf), [LaTeX source](MANUSCRIPT.tex), or [full technical report](REPORT.md). The [related-work assessment](RELATED_WORK.md) evaluates displacement-aware scheduling, and the [research log](RESEARCH_LOG.md) records how the windows and follow-up were selected. Rebuild the PDF from this folder with `tectonic --outdir output/pdf MANUSCRIPT.tex`. The compiler names its output `MANUSCRIPT.pdf`.

## Run in Colab

Upload [Fairway_Lab.ipynb](Fairway_Lab.ipynb) with **File → Upload notebook**.
Run **Check the scheduling rule** and **Replay the public Mooncake agent trace**
on a CPU. The source is embedded in the notebook. The GPU section runs only
when you set `RUN_GPU = True` in a CUDA runtime. Use **Export the results**
to download CSVs and manifests before ending the runtime.

Run the CPU experiment locally with Python 3.10 or later:

```sh
python3 fairway_lab.py self-check
python3 fairway_lab.py trace --out results/mooncake-0
python3 fairway_lab.py trace --offset 4000 --out results/mooncake-4000
```

The default 4,000-request windows and 128 warmup arrivals are easy to change.
Use a distinct output directory for each configuration. For a length-scale
sensitivity check, pass `--length-divisor 4`. This scales prompt lengths and
trace block units together. The CLI also accepts `--budget`, `--cache-blocks`,
`--load`, `--weight`, `--guard-after`, and `--reserve`.
The weight replay cell holds the evaluation cohort fixed while changing the
fast-lane charge multiplier.

For the GPU check, use a CUDA-enabled Linux environment with a vLLM-supported
Python version. The default model is Qwen2.5-1.5B-Instruct at a pinned revision.
The T4 path uses FP16, eager execution, and Triton attention.

```sh
python -m pip install 'vllm==0.16.0'
python fairway_gpu.py --rounds 12 --weights 2 4 5 6 8 --out results/gpu
```

Use `--rounds 40` for the same number of offered rounds as the CPU fixture.
The GPU driver sweeps unguarded Fairway at each weight and runs the guard at
weight 4 as a separate control.

## Timestamped GPU replay

```sh
python fairway_trace_gpu.py --out results/t4-mooncake
```

The GPU driver uses three disjoint 48-request Mooncake windows at offsets
0, 8,000, and 16,000. It preserves relative arrival timestamps and reconstructs
shared prefixes using deterministic token IDs. The pilot divides input lengths
and the paper's token budget by four, caps prompts at 10,240 tokens, and
generates one output token. Eight requests from each window warm the cache
before measurement. Each policy resets the cache and sees the same arrivals.

Report first-chunk start delay relative to the intended trace arrival.
The synchronous in-process driver can ingest due requests between engine
steps, so per-request logs also report ingest lag. Head-step logs distinguish
a newer admission ahead of the oldest request from a batch where existing
requests already use all token budget or running slots. Long-prompt sample
sizes are small in these pilot windows. Read p99 alongside the sample counts
and maxima.

The Colab T4 pilot completed 18 policy/window combinations. Default Fairway's
maximum bypass counts were 10, 4, and 6. The reservation variant reached 4
in each window and activated twice across the 144 distinct measured requests.
The longest time to first chunk for long prompts stayed close to the default
in all three windows. By count, running requests consuming the entire budget
accounted for 262 head-wait steps under default Fairway, versus 35 steps in
which a newer request was admitted ahead of the oldest.
The paper's larger single-GPU setup uses Llama 3.1 8B and an RTX A6000.
For a closer check on that card, specify
`--model meta-llama/Llama-3.1-8B --revision <model-commit> --gpu-memory 0.85`
after obtaining model access. To regenerate the notebook after editing either
Python module, run `python3 build_notebook.py`.

## What to check

1. The CPU fixture reproduces Figure 6's five hits before the miss. With a
   10,240-token miss and eight 256-token cache hits per step, Fairway admits
   the miss on step 40, FCFS and k-LPM at 8 admit it on step 0, and the guard
   admits it on step 4. Steps are zero-indexed.
2. The guard counts rounds in which other requests received an admission
   while the oldest waiting request received no work. After four such bypasses, if its current
   uncached work is at least four times that budget, the guard can reserve up
   to 256 tokens. It moves the request forward only when its planned share
   would be smaller. Once it starts, native running-request priority applies.
3. On the trace, compare long-request p99 wait to first chunk, short-request
   median TTFT, and the maximum oldest-request bypass count. The long cohort
   uses full prompt length (at least 8,192 tokens at the default budget).
   Heavy work uses uncached tokens observed at admission and can differ by
   policy. Check that cache reuse and replay drain rate also remain comparable.
4. In the GPU check, inspect the observed cache hit length, available budget,
   and first scheduled chunk in `gpu-steps.csv`. Each policy clears the cache,
   warms the same prefix, and receives identical token IDs and offered rounds.
   Actual first-token latency includes synchronous harness overhead.

## Local pilot

Two disjoint 4,000-request windows at offered raw load 1.3. Values are
simulated. Each policy has 3,872 measured requests per window.

| Window offset | Policy | Max bypasses | Long p99 start | Short median TTFT |
| ---: | --- | ---: | ---: | ---: |
| 0 | Fairway | 49 | 25.16 s | 0.96 s |
| 0 | Fairway + guard | 4 | 23.82 s | 1.09 s |
| 4,000 | Fairway | 22 | 17.75 s | 0.81 s |
| 4,000 | Fairway + guard | 4 | 17.65 s | 0.81 s |

Use the per-request CSVs for distributions and the manifest for configuration.
The trace replay uses a constant step duration and an LRU of reusable prefix
blocks from completed prefills. It abstracts active KV capacity, device
contention, running-request limits, and eviction during a step. Offered load is
normalized by raw prompt tokens, so actual computed load depends on cache
reuse. These settings support controlled policy comparisons. Real trace TTFT
requires calibrated service times or an engine replay. The GPU harness checks
the synthetic mechanism on vLLM with one generated token per request.

## Weight sensitivity

The controlled flood offers 2,048 uncached tokens of hits per step against
a 10,240-token oldest request. At weight 5, the weighted cost of eight hits
equals the oldest request's work and the fast lane wins the tie. At weight 6,
only six hits fit ahead of the oldest request and 512 tokens remain for its
first chunk. The trace replay holds the long-prompt cutoff at 8,192 tokens
across weights at the default budget, so the reported latency cohorts stay
comparable.

## Sources

- [Fairway preprint](https://arxiv.org/abs/2611.02082)
- [Mooncake tool and agent trace, pinned release](https://github.com/kvcache-ai/Mooncake/tree/3cca71daccf2a7afb8fe3f0295358f70e3a69fdb/FAST25-release)
- [vLLM 0.16.0 scheduler](https://github.com/vllm-project/vllm/blob/v0.16.0/vllm/v1/core/sched/scheduler.py)

## Paired elapsed-time T4 study

The [technical report](REPORT.md) and [timing definitions](TIMING.md) accompany a separate five-policy experiment. Its [locked configuration](fairway_paired_config.json) specifies two additional GPU windows, two offered arrival rates and two repeats. To reproduce it on a free Colab T4, upload [Fairway_Paired_T4.ipynb](Fairway_Paired_T4.ipynb) and run its cells. The notebook checks the GPU and downloads a ZIP after each five-policy block. The original pilot notebook and archive are in [results/t4-mooncake](results/t4-mooncake/).

To run on an available T4 with vLLM 0.16.0, or to rebuild the analysis from exported blocks, use the following commands from this directory.

```sh
python fairway_paired_gpu.py --plan
python fairway_paired_gpu.py --out results/t4-paired-run
python analyze_fairway.py results/t4-paired/fairway-paired-block-*.zip --out results/t4-paired/paired-analysis.md
python audit_fairway_wait.py results/t4-paired/fairway-paired-block-*.zip --out results/t4-paired/queue-residence.csv
```

The paired runner checks case hashes on resume. On a fresh Colab runtime, restore completed block ZIPs by uploading them to /content before running the notebook, or with the runner's `--resume-zip` option. The report uses intended arrival to first scheduled chunk as its start-delay endpoint. The earlier pilot recorded the beginning of the dispatching engine step. The paired experiment records native scheduler return within that step.

To remeasure the three archived pilot windows with elapsed instrumentation, use [Fairway_Pilot_Timing_T4.ipynb](Fairway_Pilot_Timing_T4.ipynb) or `python fairway_pilot_timing_gpu.py`. This supplementary experiment compares weight 4 with and without the reservation at the original arrival rate. It has its own [configuration](fairway_pilot_timing_config.json) and six block archives under `results/t4-pilot-timing`. Run each analysis on one experiment's ZIPs at a time.

The post-hoc [displacement analysis](analyze_displacement.py) reconstructs which running requests consumed capacity after an earlier overtake. Use the following commands to reproduce its batch and per-request tables and the matched FCFS reference.

```sh
python analyze_displacement.py results/t4-paired/fairway-paired-block-*.zip --out results/t4-paired
python analyze_displacement.py results/t4-pilot-timing/fairway-pilot-timing-block-*.zip --out results/t4-pilot-timing
```
