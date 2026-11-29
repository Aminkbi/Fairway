# Fairway T4 trace replay

12/12 cases and 6/6 complete blocks. 144 distinct measured trace requests and 576 policy-run request observations.

The fixed long cohort has at least 2,048 post-scaling prompt tokens. Heavy uses that same cutoff on uncached tokens at admission. Heavy and hit membership can change by policy. Nearest-rank p99 equals the maximum whenever the cohort has fewer than 100 observations.

## Cases

| Offset | Scale | Repeat | Policy/weight | Short/long n | Clipped n | Heavy/hit n | Long start p99 (s) | Long start max (s) | Short median TTFT (s) | Hit median TTFT (s) | All median TTFT (s) | All p99 TTFT (s) | Bypassed n/max bypasses/guards | Running-budget/bypass steps | Cached tokens | Drain req/s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | fairway/4 | 33/15 | 2 | 15/48 | 60.846 | 60.846 | 4.125 | 5.060 | 5.060 | 77.927 | 4/10/0 | 114/16 | 27.74% | 0.593 |
| 0 | 1.0 | 1 | fairway-guard/4 | 33/15 | 2 | 15/48 | 60.904 | 60.904 | 4.795 | 9.848 | 9.848 | 77.987 | 5/4/1 | 114/15 | 27.74% | 0.593 |
| 0 | 1.0 | 2 | fairway/4 | 33/15 | 2 | 15/48 | 60.881 | 60.881 | 4.209 | 5.148 | 5.148 | 78.245 | 4/10/0 | 114/16 | 27.74% | 0.591 |
| 0 | 1.0 | 2 | fairway-guard/4 | 33/15 | 2 | 15/48 | 57.737 | 57.737 | 4.373 | 9.036 | 9.036 | 74.303 | 5/4/1 | 114/15 | 27.74% | 0.621 |
| 8000 | 1.0 | 1 | fairway/4 | 34/14 | 0 | 13/48 | 39.508 | 39.508 | 7.168 | 7.649 | 7.649 | 42.252 | 5/4/0 | 93/9 | 35.59% | 0.995 |
| 8000 | 1.0 | 1 | fairway-guard/4 | 34/14 | 0 | 13/48 | 39.664 | 39.664 | 7.179 | 7.656 | 7.656 | 42.421 | 5/4/0 | 93/9 | 35.59% | 0.991 |
| 8000 | 1.0 | 2 | fairway/4 | 34/14 | 0 | 13/48 | 39.596 | 39.596 | 7.168 | 7.648 | 7.648 | 42.347 | 5/4/0 | 93/9 | 35.59% | 0.993 |
| 8000 | 1.0 | 2 | fairway-guard/4 | 34/14 | 0 | 13/48 | 39.540 | 39.540 | 7.167 | 7.645 | 7.645 | 42.285 | 5/4/0 | 93/9 | 35.59% | 0.994 |
| 16000 | 1.0 | 1 | fairway/4 | 44/4 | 2 | 4/48 | 37.917 | 37.917 | 1.190 | 1.810 | 1.810 | 43.367 | 3/6/0 | 55/10 | 43.89% | 0.972 |
| 16000 | 1.0 | 1 | fairway-guard/4 | 44/4 | 2 | 4/48 | 38.018 | 38.018 | 1.190 | 1.810 | 1.810 | 43.492 | 4/4/1 | 55/10 | 43.89% | 0.970 |
| 16000 | 1.0 | 2 | fairway/4 | 44/4 | 2 | 4/48 | 38.068 | 38.068 | 1.184 | 1.802 | 1.802 | 43.565 | 3/6/0 | 55/10 | 43.89% | 0.968 |
| 16000 | 1.0 | 2 | fairway-guard/4 | 44/4 | 2 | 4/48 | 37.916 | 37.916 | 1.195 | 1.816 | 1.816 | 43.388 | 4/4/1 | 55/10 | 43.89% | 0.972 |

## Matched comparisons to Fairway/4

Each comparison reuses the same trace IDs, prompt lengths, targets and runtime within a block. Deltas are challenger minus Fairway/4. A negative latency delta is faster. The median of request-level differences and the difference of case-level summaries answer different questions. Heavy and hit counts show intersection/union across the two policies. Common-hit TTFT holds the hit request IDs fixed across policies.

| Offset | Scale | Repeat | Policy/weight | Δ long max start (s) | Δ short median TTFT (s) | Δ hit median TTFT (s) | Median paired common-hit TTFT Δ (s) | Δ cached tokens (pp) | Δ drain (req/s) | Median paired long start Δ (s) | Heavy overlap | Hit overlap |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | fairway-guard/4 | +0.059 | +0.670 | +4.788 | +0.178 | +0.000 | -0.000 | +0.111 | 15/15 | 48/48 |
| 0 | 1.0 | 2 | fairway-guard/4 | -3.144 | +0.164 | +3.888 | -0.328 | +0.000 | +0.030 | -2.053 | 15/15 | 48/48 |
| 8000 | 1.0 | 1 | fairway-guard/4 | +0.156 | +0.010 | +0.007 | +0.012 | +0.000 | -0.003 | +0.045 | 13/13 | 48/48 |
| 8000 | 1.0 | 2 | fairway-guard/4 | -0.055 | -0.001 | -0.003 | -0.003 | +0.000 | +0.001 | -0.014 | 13/13 | 48/48 |
| 16000 | 1.0 | 1 | fairway-guard/4 | +0.101 | -0.000 | +0.000 | -0.003 | +0.000 | -0.002 | +0.052 | 4/4 | 48/48 |
| 16000 | 1.0 | 2 | fairway-guard/4 | -0.152 | +0.011 | +0.014 | +0.002 | +0.000 | +0.003 | -0.073 | 4/4 | 48/48 |

## Variation across repeats

Values are medians and observed ranges of block-level paired differences. A single completed pair shows only its observed difference. The repeats reuse the workload.

| Offset | Scale | Policy/weight | Pairs | Δ long max start (s) | Δ short median TTFT (s) | Δ hit median TTFT (s) | Δ max bypasses |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | fairway-guard/4 | 2 | -1.543 [-3.144, +0.059] | +0.417 [+0.164, +0.670] | +4.338 [+3.888, +4.788] | -6.000 [-6.000, -6.000] |
| 8000 | 1.0 | fairway-guard/4 | 2 | +0.050 [-0.055, +0.156] | +0.005 [-0.001, +0.010] | +0.002 [-0.003, +0.007] | +0.000 [+0.000, +0.000] |
| 16000 | 1.0 | fairway-guard/4 | 2 | -0.026 [-0.152, +0.101] | +0.005 [-0.000, +0.011] | +0.007 [+0.000, +0.014] | -2.000 [-2.000, -2.000] |

## What changed when the guard acted

Guarded IDs are selected by an observed reservation in the guard run. Baseline shares use total Fairway/4 start wait of those same IDs as the denominator. Guarded, other short and other long requests are disjoint within each block. Wait and TTFT deltas use the same sign but have different endpoints. Request-time totals do not measure GPU time or a population-average effect.

| Offset | Scale | Repeat | Guarded n | Baseline targeted start wait (s) | Ingest share | Pre-head share | Running-budget share | Bypass share | Other share | Σ guarded start Δ (s) | Other short n | Σ other short TTFT Δ (s) | Other long n | Σ other long TTFT Δ (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | 1 | 12.926 | 0.0% | 9.5% | 66.9% | 21.0% | 2.5% | -4.833 | 33 | +64.997 | 14 | +8.958 |
| 0 | 1.0 | 2 | 1 | 13.056 | 0.1% | 9.7% | 66.8% | 21.0% | 2.5% | -5.410 | 33 | +32.754 | 14 | -21.372 |
| 8000 | 1.0 | 1 | 0 | 0.000 | — | — | — | — | — | +0.000 | 34 | +0.790 | 14 | +1.050 |
| 8000 | 1.0 | 2 | 0 | 0.000 | — | — | — | — | — | +0.000 | 34 | -0.249 | 14 | -0.370 |
| 16000 | 1.0 | 1 | 1 | 8.507 | 0.1% | 63.7% | 17.3% | 15.3% | 3.6% | -1.117 | 44 | +66.771 | 3 | +0.224 |
| 16000 | 1.0 | 2 | 1 | 8.504 | 0.1% | 63.5% | 17.4% | 15.3% | 3.6% | -1.114 | 44 | +66.729 | 3 | -0.340 |

## Guard activations with a matched default run

| Offset | Scale | Repeat | Request | Bypasses default → guard | Chunk tokens default → guard | Δ first start (s) | Δ TTFT (s) | Baseline ingest share | Baseline pre-head share | Baseline running-budget share | Baseline bypass share | Baseline other share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | trace_00010 | 10 → 4 | 164 → 64 | -4.833 | -4.771 | 0.0% | 9.5% | 66.9% | 21.0% | 2.5% |
| 0 | 1.0 | 2 | trace_00010 | 10 → 4 | 164 → 64 | -5.410 | -5.748 | 0.1% | 9.7% | 66.8% | 21.0% | 2.5% |
| 16000 | 1.0 | 1 | trace_16028 | 6 → 4 | 416 → 64 | -1.117 | -0.958 | 0.1% | 63.7% | 17.3% | 15.3% | 3.6% |
| 16000 | 1.0 | 2 | trace_16028 | 6 → 4 | 416 → 64 | -1.114 | -1.088 | 0.1% | 63.5% | 17.4% | 15.3% | 3.6% |

## Time until first prefill dispatch

Fairway/4 head exposure counts each post-dispatch batch once, for the oldest request at its scheduler decision. The denominator covers batches where that request remained waiting, including running-slot or other scheduler blocks. Ingest and host gaps fall outside these batch spans.

| Offset | Scale | Repeat | All waiting-head steps | All waiting-head batch time (s) | Running-budget steps | Running-budget time (s) | Bypass steps | Bypass time (s) | Bypass share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | 130 | 60.258 | 114 | 56.059 | 16 | 4.199 | 7.0% |
| 0 | 1.0 | 2 | 130 | 60.292 | 114 | 56.064 | 16 | 4.228 | 7.0% |
| 8000 | 1.0 | 1 | 102 | 40.130 | 93 | 36.632 | 9 | 3.498 | 8.7% |
| 8000 | 1.0 | 2 | 102 | 40.215 | 93 | 36.712 | 9 | 3.502 | 8.7% |
| 16000 | 1.0 | 1 | 65 | 38.613 | 55 | 36.033 | 10 | 2.580 | 6.7% |
| 16000 | 1.0 | 2 | 65 | 38.758 | 55 | 36.195 | 10 | 2.563 | 6.6% |
| All observed | — | — | 594 | 278.265 | 524 | 257.696 | 70 | 20.569 | 7.4% |

All times are seconds. Long totals sum request wait, so overlapping requests can count the same wall-clock interval. Each case also shows the decomposition for its single slowest long request. Pre-head, running-budget and bypass times use measured post-dispatch batch spans. Other includes running-slot saturation, a new head exposed at dispatch, scheduler decisions and host gaps.

| Offset | Scale | Repeat | Fairway/4 long n | Total long start wait (s) | Ingest share | Pre-head share | Running-budget share | Bypass share | Other share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | 15 | 470.910 | 0.2% | 86.1% | 11.9% | 0.9% | 0.9% |
| 0 | 1.0 | 2 | 15 | 472.077 | 0.3% | 86.1% | 11.9% | 0.9% | 0.9% |
| 8000 | 1.0 | 1 | 14 | 262.206 | 1.3% | 84.1% | 11.8% | 1.2% | 1.7% |
| 8000 | 1.0 | 2 | 14 | 262.664 | 1.2% | 84.1% | 11.8% | 1.2% | 1.7% |
| 16000 | 1.0 | 1 | 4 | 71.271 | 0.7% | 48.3% | 45.3% | 2.7% | 3.0% |
| 16000 | 1.0 | 2 | 4 | 71.472 | 0.7% | 48.2% | 45.4% | 2.7% | 3.0% |

| Offset | Scale | Repeat | Policy/weight | Cohort/ID | Start wait | Ingest | Pre-head | Running budget | Head bypass | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | fairway/4 | All long | 470.910 | 1.016 | 405.386 | 56.059 | 4.199 | 4.251 |
| 0 | 1.0 | 1 | fairway/4 | trace_00036 | 60.846 | 0.075 | 58.226 | 2.262 | 0.000 | 0.284 |
| 0 | 1.0 | 1 | fairway-guard/4 | All long | 475.687 | 1.935 | 409.235 | 56.221 | 4.338 | 3.958 |
| 0 | 1.0 | 1 | fairway-guard/4 | trace_00036 | 60.904 | 0.172 | 58.202 | 2.249 | 0.000 | 0.282 |
| 0 | 1.0 | 2 | fairway/4 | All long | 472.077 | 1.311 | 406.256 | 56.064 | 4.228 | 4.218 |
| 0 | 1.0 | 2 | fairway/4 | trace_00036 | 60.881 | 0.133 | 58.190 | 2.274 | 0.000 | 0.285 |
| 0 | 1.0 | 2 | fairway-guard/4 | All long | 449.487 | 4.693 | 383.373 | 53.464 | 4.098 | 3.858 |
| 0 | 1.0 | 2 | fairway-guard/4 | trace_00036 | 57.737 | 0.466 | 54.855 | 2.148 | 0.000 | 0.268 |
| 8000 | 1.0 | 1 | fairway/4 | All long | 262.206 | 3.367 | 220.401 | 30.852 | 3.161 | 4.425 |
| 8000 | 1.0 | 1 | fairway/4 | trace_08055 | 39.508 | 0.577 | 37.137 | 1.438 | 0.000 | 0.355 |
| 8000 | 1.0 | 1 | fairway-guard/4 | All long | 263.088 | 3.326 | 221.166 | 30.955 | 3.166 | 4.474 |
| 8000 | 1.0 | 1 | fairway-guard/4 | trace_08055 | 39.664 | 0.585 | 37.279 | 1.445 | 0.000 | 0.356 |
| 8000 | 1.0 | 2 | fairway/4 | All long | 262.664 | 3.278 | 220.895 | 30.910 | 3.163 | 4.418 |
| 8000 | 1.0 | 2 | fairway/4 | trace_08055 | 39.596 | 0.575 | 37.229 | 1.434 | 0.000 | 0.358 |
| 8000 | 1.0 | 2 | fairway-guard/4 | All long | 262.358 | 3.348 | 220.583 | 30.880 | 3.161 | 4.385 |
| 8000 | 1.0 | 2 | fairway-guard/4 | trace_08055 | 39.540 | 0.578 | 37.161 | 1.444 | 0.000 | 0.357 |
| 16000 | 1.0 | 1 | fairway/4 | All long | 71.271 | 0.533 | 34.424 | 32.258 | 1.915 | 2.141 |
| 16000 | 1.0 | 1 | fairway/4 | trace_16051 | 37.917 | 0.511 | 20.279 | 15.639 | 0.000 | 1.489 |
| 16000 | 1.0 | 1 | fairway-guard/4 | All long | 71.503 | 0.544 | 34.535 | 33.502 | 2.003 | 0.919 |
| 16000 | 1.0 | 1 | fairway-guard/4 | trace_16051 | 38.018 | 0.507 | 21.529 | 15.703 | 0.000 | 0.279 |
| 16000 | 1.0 | 2 | fairway/4 | All long | 71.472 | 0.527 | 34.475 | 32.420 | 1.903 | 2.147 |
| 16000 | 1.0 | 2 | fairway/4 | trace_16051 | 38.068 | 0.506 | 20.347 | 15.723 | 0.000 | 1.492 |
| 16000 | 1.0 | 2 | fairway-guard/4 | All long | 71.330 | 0.524 | 34.499 | 33.401 | 2.006 | 0.900 |
| 16000 | 1.0 | 2 | fairway-guard/4 | trace_16051 | 37.916 | 0.502 | 21.470 | 15.667 | 0.000 | 0.277 |

## Matched wait components for the baseline's slowest long request

Each row holds the request ID fixed and subtracts its Fairway/4 delay from its delay under the challenger. The slowest request under the challenger can have a different ID.

| Offset | Scale | Repeat | Policy/weight | Request | Δ start (s) | Δ ingest (s) | Δ pre-head (s) | Δ running budget (s) | Δ bypass (s) | Δ other (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1.0 | 1 | fairway-guard/4 | trace_00036 | +0.059 | +0.097 | -0.023 | -0.013 | +0.000 | -0.002 |
| 0 | 1.0 | 2 | fairway-guard/4 | trace_00036 | -3.144 | +0.333 | -3.335 | -0.126 | +0.000 | -0.016 |
| 8000 | 1.0 | 1 | fairway-guard/4 | trace_08055 | +0.156 | +0.007 | +0.142 | +0.006 | +0.000 | +0.001 |
| 8000 | 1.0 | 2 | fairway-guard/4 | trace_08055 | -0.055 | +0.003 | -0.067 | +0.010 | +0.000 | -0.001 |
| 16000 | 1.0 | 1 | fairway-guard/4 | trace_16051 | +0.101 | -0.003 | +1.250 | +0.064 | +0.000 | -1.210 |
| 16000 | 1.0 | 2 | fairway-guard/4 | trace_16051 | -0.152 | -0.004 | +1.124 | -0.056 | +0.000 | -1.216 |
