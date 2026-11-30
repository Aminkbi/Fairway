# Native adjacent-swap pilot

This pilot exercises an individually feasible change to the waiting order on the pinned vLLM 0.16.0 GPU engine. It is distinct from the historical capped first-chunk intervention. The native gate requires competition for residual tokens or a sequence slot and confirmation that the treatment advances the promoted request's native dispatch step. The synthetic and trace-driven CPU experiments retain swaps that can leave first-dispatch steps unchanged.

## Run

Use an NVIDIA CUDA host with a supported driver, Python 3.12 development headers and a C compiler for Triton. The measured instance ran Ubuntu 24.04, an RTX 3090 with 24 GB VRAM and NVIDIA driver 595.80. Use isolated dependencies and the pinned model revision.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python 'vllm==0.16.0'
curl -fL 'https://raw.githubusercontent.com/kvcache-ai/Mooncake/3cca71daccf2a7afb8fe3f0295358f70e3a69fdb/FAST25-release/traces/toolagent_trace.jsonl' -o toolagent_trace.jsonl
for blocks in 1024 256; do
  PYTHONHASHSEED=0 OMP_NUM_THREADS=2 VLLM_NO_USAGE_STATS=1 \
    .venv/bin/python -m admission.native --trace toolagent_trace.jsonl \
      --out "results/native/kv-$blocks" --blocks "$blocks" --seconds 420
done
python3 -m admission.analyze_native results/native --out results/native-analysis
```

For the second release schedule, pass `--wall-step-ms 20` for both KV settings and write to a separate results directory. The 20 ms interval rounds the 20.38 ms median batch time observed in the first logical-step geometry after step 24. It is an exploratory sensitivity. Pre-branch releases still follow the matched scheduler-step schedule. The two arms share post-branch offered deadlines relative to their own branch launch. Synchronous engine calls can defer enqueue until the next step boundary, so offered and enqueued times are both saved.

The runner defaults to Qwen2.5-0.5B-Instruct at revision `7ae557604adf67be50417f59c2c2f167def9a775`. For offline operation pass a local model directory with `config.json`, `generation_config.json` and `model.safetensors`. The weight hash is checked before execution. The runner also checks the input trace hash. An engine configuration fixes FP16, Triton attention, eager execution, native chunked prefill, prefix caching, a 256-token batch budget, 16-token KV blocks, 12 sequence slots and a 1,536-token model context. Both arms retain native allocation and FCFS continuation after the modified step.

The synthetic family has four fixed seeds. The trace family revisits four offsets from the historical feasibility holdout as a new pilot, with reconstructed prefix structure and clipped/divided prompt and output lengths. Both families release 24 requests in six bursts. The mixed-output contract holds output counts fixed. Prior allocation, ingress and normalized cache state must agree with discovery through the branch. The experiment uses two arm orders per condition, which are repeats of the same workload. All requests have output histories in measured arms. The input manifest, eligible/ineligible cases, and pair checks are written atomically. Environment checkout and GPU timings depend on the software, model and clock independently of branch matching.

The logical-step release makes wall-clock release time depend on each arm's earlier batches. The fixed-future-clock sensitivity controls post-branch offered deadlines while retaining a controlled step-aligned prefix. Neither protocol estimates performance under an independently timed production stream through the entire run. Timing measurements include host and synchronous engine overhead. The analyzer separates focal, older, other waiting, active, future and already-finished requests. It sets TTFT differences to zero where both arms had already emitted the first token before the branch and records those raw differences as a timing diagnostic. Joint SLO counts use exploratory TTFT thresholds of 75 and 150 ms with TPOT at most 20 ms.

## CUDA timing check

The standalone CUDA probe uses the driver library and Python standard library. It verifies known outputs from its kernels and records device, manifest, event timing and random order.

```sh
python3 -m admission.gpu_microbench --repeats 80 --warmups 8 \
  --output results/gpu-microbench.json
```

The 3090's median for the event envelope was 2.05 μs. At batch size 32, the synthetic read medians were 12.29, 86.02 and 320.51 μs at contexts of 128, 2,048 and 8,192 positions. These tests show the cost of changing the work and footprint of these specific GPU kernels. Their numbers have no direct mapping to the simulation's batch-time units. [Raw timings](../artifacts/admission/gpu-microbench-3090.json)

## Results and replay variation

The RTX 3090 completed all 64 planned pairs. The two timing protocols share the same eight controlled workloads and repeat each comparison in the two execution orders. A sign flip means the paired, summed TTFT for all requests present at the branch improved while the full at-risk cohort worsened. It excludes requests that finished before the intervention. The 24 requests in each workload are retained in the raw archive.

| Release protocol | KV blocks | Matched pairs | Focal TTFT improved | Present improved and full worsened |
| --- | ---: | ---: | ---: | ---: |
| Logical steps | 256 | 16 | 15 | 4 |
| Logical steps | 1,024 | 16 | 16 | 0 |
| Fixed future deadlines | 256 | 16 | 16 | 9 |
| Fixed future deadlines | 1,024 | 16 | 16 | 5 |

With logical-step release, all 16 pairs of baseline repeats matched allocations. Median absolute differences in reported full at-risk TTFT for those baseline comparisons were 512 and 63 request-ms at 256 and 1,024 KV blocks, respectively. With fixed future deadlines, only one of 16 baseline comparisons retained identical post-branch allocations. Three fixed-future baseline comparisons showed a directional sign reversal. This sensitivity indicates that the native aggregate signs depend on synchronous enqueue jitter and later batch trajectories. It leaves the rate and magnitude of aggregate harm unresolved. Focal gains are much more consistent. No confidence interval treats the orders or settings as independent samples.

For one 1,024-block fixed-future workload, both order repeats showed the promoted request gain (62 and 56 ms) alongside full-cohort loss (126 and 178 request-ms). The future cohort contributed +205 and +214 request-ms. The corresponding baseline repeat difference in full-cohort TTFT was −571 request-ms. This example illustrates why the signed whole-system result needs a meaningful noise margin.

The portable archive stores compressed raw records, runtime and model fingerprints, results from checking prefix equivalence and first divergence offline, and derived cohort-level CSVs. The logical-step archive includes its exact runner source. The current runner matches the fixed-future archive's source checksum.

- [Logical-step summaries](../artifacts/admission/native-step/native-summary.md) · [Raw archive](../artifacts/admission/native-step)
- [Fixed-future summaries](../artifacts/admission/native-wall/native-summary.md) · [Raw archive](../artifacts/admission/native-wall)
