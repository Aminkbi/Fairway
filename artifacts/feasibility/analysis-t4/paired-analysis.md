# Fairway feasibility paired analysis

Start gain is default minus intervention. TTFT change is intervention minus default. All figures are in seconds. Other-request cells show count / harmed count, then minimum, median, nearest-rank p90 and maximum, and the net request-seconds. Positive utility favors the intervention.

T4 coverage is 7/16 holdout blocks. The development block is included. Missing holdout block numbers are 8, 9, 10, 11, 12, 13, 14, 15, 16.

## t4 · development

1 blocks, 141 default head decisions, 16 observed bypasses, and 16 eligible decisions (16/141 (11.3%) of head decisions). Matched 3/3 selected pairs on 2 distinct targets, with 3 pairs completed. Misses below refer to the stratified sample of matched pairs.
Default bypasses include 6 tied-timestamp admissions (831 tokens) and 31 strictly later admissions (4,508 tokens), with tie data for 16/16 bypass steps.

The capped head-first chunk was feasible at 27 default head decisions. On eligible bypasses the first-pick preview certified 6/16 and left 10/16 uncertified.

Native capped allocation outcomes were feasible 27, running used budget 114.

| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | Native activations on policy’s own trajectory | Distinct activated targets |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | 6/141 (4.3%) | 6/16 (37.5%) | 1/141 (0.7%) | 1 |
| feasibility | 4/141 (2.8%) | 4/16 (25.0%) | 3/141 (2.1%) | 3 |

3/3 matched decisions advanced the target by at least 100 ms. First dispatch was later in 0 pairs and target TTFT worsened in 0 pairs. Overall target start gain was +13.045 s and target TTFT change was -13.218 s. Net other short / long TTFT change was +191.150 / +16.859 request-s.

For the dispatch threshold alone, the four-bypass rule flagged 1/3 and the feasibility rule flagged 0/3 meaningful advances.

| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |
| --- | ---: | ---: | ---: | ---: |
| 1/1/1 | 0/3 | -194.791 | 0 / 0 / 1 | 0 / 0 / 0 |
| 4/1/1 | 0/3 | -155.138 | 0 / 0 / 1 | 0 / 0 / 0 |
| 16/1/1 | 2/3 | +3.473 | 1 / 1 / 0 | 0 / 2 / 0 |
| 64/1/1 | 3/3 | +637.919 | 1 / 2 / 0 | 0 / 3 / 0 |
| 16/2/1 | 1/3 | -187.676 | 0 / 1 / 1 | 0 / 1 / 0 |
| 16/1/2 | 2/3 | -13.385 | 1 / 1 / 0 | 0 / 2 / 0 |

Of the 2 feasibility misses at the reference weighting, 2 had uncertified preview and 1 had zero prior bypasses. These reasons can overlap. At 1 of these decisions, the current running allocation included work from a previously admitted later-ranked request.

The maximum absolute launch-time difference at the selected decision was 0.058 s across 3 pairs. Among 30 request-pair observations completed before that decision in both arms, the maximum absolute TTFT difference was 0.071 s.

| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | --- | ---: | ---: | --- | --- |
| 0 / 1 / 1 | 0 / 0 | trace_00008 | +1.355 | -1.495 | 33 / 28 · -0.009/+0.037/+0.048/+0.053 · +1.018 | 14 / 5 · -0.081/-0.007/+0.050/+5.941 · +5.633 |
| 0 / 1 / 1 | 17 / 1 | trace_00010 | +6.270 | -6.267 | 33 / 20 · -0.147/+3.388/+7.729/+10.096 · +129.110 | 14 / 2 · -1.776/-0.145/+0.004/+7.907 · +4.659 |
| 0 / 1 / 1 | 20 / 4 | trace_00010 | +5.420 | -5.455 | 33 / 16 · -0.071/-0.058/+7.731/+10.126 · +61.021 | 14 / 9 · -1.690/+0.017/+0.164/+7.865 · +6.566 |

### Whole-policy comparisons

Each policy’s target group contains the requests it actually reserved. Groups can differ across policies. Latency changes in GPU runs with zero reservations include replay variation.

| Offset / scale / repeat | Policy | Activations | Target IDs | Target start gain / TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | ---: | --- | ---: | --- | --- |
| 0 / 1 / 1 | feasibility | 3 | trace_00010, trace_00016, trace_00035 | +5.084 / -5.020 | 33 / 29 · -0.006/+0.007/+3.230/+27.344 · +58.632 | 12 / 10 · -1.082/+0.142/+3.261/+17.345 · +20.870 |
| 0 / 1 / 1 | four_bypass | 1 | trace_00010 | +5.462 / -5.483 | 33 / 11 · -0.042/-0.019/+7.743/+10.059 · +60.902 | 14 / 5 · -1.844/-0.041/+0.024/+7.788 · +5.457 |

| Policy | Aggregate target start gain | Aggregate target TTFT Δ | Net other short / long TTFT Δ | Utility by weighting in protocol order |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | +5.462 | -5.483 | +60.902 / +5.457 | -60.876 / -44.427 / +21.369 / +284.552 / -39.533 / +15.912 |
| feasibility | +5.084 | -5.020 | +58.632 / +20.870 | -74.482 / -59.422 / +0.818 / +241.776 / -57.814 / -20.053 |

## t4 · enriched

3 blocks, 536 default head decisions, 39 observed bypasses, and 39 eligible decisions (39/536 (7.3%) of head decisions). Matched 9/9 selected pairs on 4 distinct targets, with 9 pairs completed. Misses below refer to the stratified sample of matched pairs.
Default bypasses include 29 tied-timestamp admissions (5,581 tokens) and 36 strictly later admissions (6,830 tokens), with tie data for 39/39 bypass steps.

The capped head-first chunk was feasible at 94 default head decisions. On eligible bypasses the first-pick preview certified 24/39 and left 15/39 uncertified.

Native capped allocation outcomes were feasible 94, running used budget 442.

| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | Native activations on policy’s own trajectory | Distinct activated targets |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | 7/536 (1.3%) | 7/39 (17.9%) | 4/536 (0.7%) | 4 |
| feasibility | 17/536 (3.2%) | 17/39 (43.6%) | 10/545 (1.8%) | 8 |

9/9 matched decisions advanced the target by at least 100 ms. First dispatch was later in 0 pairs and target TTFT worsened in 1 pairs. Overall target start gain was +7.442 s and target TTFT change was -5.895 s. Net other short / long TTFT change was +59.250 / +18.313 request-s.

For the dispatch threshold alone, the four-bypass rule flagged 3/9 and the feasibility rule flagged 3/9 meaningful advances.

| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |
| --- | ---: | ---: | ---: | ---: |
| 1/1/1 | 1/9 | -71.668 | 0 / 1 / 3 | 0 / 1 / 3 |
| 4/1/1 | 1/9 | -53.981 | 0 / 1 / 3 | 0 / 1 / 3 |
| 16/1/1 | 2/9 | +16.764 | 0 / 2 / 3 | 0 / 2 / 3 |
| 64/1/1 | 6/9 | +299.747 | 2 / 4 / 1 | 1 / 5 / 2 |
| 16/2/1 | 1/9 | -42.486 | 0 / 1 / 3 | 0 / 1 / 3 |
| 16/1/2 | 2/9 | -1.549 | 0 / 2 / 3 | 0 / 2 / 3 |

Of the 2 feasibility misses at the reference weighting, 2 had uncertified preview and 1 had zero prior bypasses. These reasons can overlap. At 2 of these decisions, the current running allocation included work from a previously admitted later-ranked request.

The maximum absolute launch-time difference at the selected decision was 0.073 s across 9 pairs. Among 120 request-pair observations completed before that decision in both arms, the maximum absolute TTFT difference was 0.100 s.

| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | --- | ---: | ---: | --- | --- |
| 13664 / 0.5 / 1 | 10 / 0 | trace_13676 | +0.647 | -0.610 | 30 / 21 · -0.593/+0.045/+1.456/+19.087 · +57.772 | 17 / 11 · -0.680/+0.073/+0.120/+0.121 · -0.060 |
| 13664 / 0.5 / 1 | 11 / 1 | trace_13676 | +0.305 | -0.236 | 30 / 11 · -0.199/-0.020/+0.018/+19.032 · +19.157 | 17 / 2 · -0.291/-0.069/+0.048/+0.099 · -1.282 |
| 13664 / 0.5 / 1 | 42 / 4 | trace_13681 | +0.218 | +0.017 | 30 / 12 · -0.078/-0.003/+0.014/+2.390 · +2.118 | 17 / 5 · -0.171/-0.016/+0.040/+0.060 · -0.572 |
| 13664 / 1 / 1 | 10 / 0 | trace_13676 | +0.282 | -0.258 | 30 / 20 · -19.706/+0.053/+0.168/+1.724 · -119.182 | 17 / 17 · +0.020/+0.134/+0.411/+1.289 · +3.697 |
| 13664 / 1 / 1 | 38 / 1 | trace_13681 | +0.882 | -0.608 | 30 / 4 · -0.206/-0.036/+2.244/+2.559 · +8.331 | 17 / 2 · -0.223/-0.073/+0.001/+0.056 · -1.624 |
| 13664 / 1 / 1 | 102 / 4 | trace_13693 | +0.615 | -0.823 | 30 / 10 · -0.027/-0.000/+0.076/+0.334 · +0.678 | 17 / 14 · -0.027/+0.073/+0.341/+17.543 · +19.357 |
| 17080 / 1 / 1 | 7 / 0 | trace_17091 | +1.930 | -1.504 | 32 / 17 · -0.852/+0.958/+3.114/+3.935 · +41.211 | 15 / 9 · -0.214/+0.019/+0.055/+0.079 · -0.095 |
| 17080 / 1 / 1 | 8 / 1 | trace_17091 | +1.673 | -1.354 | 32 / 26 · -0.619/+0.038/+3.115/+3.652 · +37.790 | 15 / 6 · -0.124/-0.014/+0.040/+0.044 · -0.269 |
| 17080 / 1 / 1 | 11 / 4 | trace_17091 | +0.890 | -0.520 | 32 / 15 · -0.520/-0.028/+2.732/+3.261 · +11.375 | 15 / 2 · -0.291/-0.033/+0.016/+0.030 · -0.838 |

### Whole-policy comparisons

Each policy’s target group contains the requests it actually reserved. Groups can differ across policies. Latency changes in GPU runs with zero reservations include replay variation.

| Offset / scale / repeat | Policy | Activations | Target IDs | Target start gain / TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | ---: | --- | ---: | --- | --- |
| 13664 / 0.5 / 1 | feasibility | 4 | trace_13676, trace_13681, trace_13683, trace_13693 | +2.861 / -2.756 | 30 / 15 · -0.510/+0.003/+2.598/+19.124 · +54.054 | 14 / 3 · -1.442/-0.251/+0.048/+27.980 · +22.380 |
| 13664 / 0.5 / 1 | four_bypass | 1 | trace_13681 | +0.180 / -0.044 | 30 / 15 · -0.401/+0.002/+0.063/+2.393 · +2.079 | 17 / 6 · -0.454/-0.034/+0.083/+0.107 · -1.764 |
| 13664 / 1 / 1 | feasibility | 2 | trace_13681, trace_13693 | +1.446 / -1.529 | 30 / 23 · -0.466/+0.070/+0.209/+17.516 · +21.983 | 16 / 8 · -1.312/-0.005/+0.232/+28.128 · +24.463 |
| 13664 / 1 / 1 | four_bypass | 1 | trace_13693 | +0.866 / -1.093 | 30 / 18 · -0.623/+0.003/+0.070/+0.070 · -0.136 | 17 / 6 · -0.665/-0.082/+0.066/+17.494 · +14.489 |
| 17080 / 1 / 1 | feasibility | 4 | trace_17091, trace_17102, trace_17110, trace_17129 | +11.327 / -10.523 | 32 / 18 · -0.840/+2.555/+6.611/+16.162 · +78.863 | 12 / 4 · -4.929/-0.183/+50.542/+55.231 · +149.873 |
| 17080 / 1 / 1 | four_bypass | 2 | trace_17091, trace_17102 | +4.555 / -4.299 | 32 / 11 · -0.566/-0.014/+2.681/+3.229 · +12.256 | 14 / 8 · -2.630/+0.014/+30.582/+32.277 · +72.949 |

| Policy | Aggregate target start gain | Aggregate target TTFT Δ | Net other short / long TTFT Δ | Utility by weighting in protocol order |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | +5.601 | -5.437 | +14.198 / +85.674 | -94.436 / -78.126 / -12.886 / +248.073 / -27.085 / -98.560 |
| feasibility | +15.634 | -14.808 | +154.899 / +196.715 | -336.807 / -292.384 / -114.692 / +596.075 / -269.591 / -311.408 |

## t4 · ordinary

4 blocks, 212 default head decisions, 18 observed bypasses, and 18 eligible decisions (18/212 (8.5%) of head decisions). Matched 7/7 selected pairs on 4 distinct targets, with 7 pairs completed. Misses below refer to the stratified sample of matched pairs.
Default bypasses include 28 tied-timestamp admissions (4,099 tokens) and 17 strictly later admissions (1,799 tokens), with tie data for 18/18 bypass steps.

The capped head-first chunk was feasible at 78 default head decisions. On eligible bypasses the first-pick preview certified 4/18 and left 14/18 uncertified.

Native capped allocation outcomes were feasible 78, running used budget 134.

| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | Native activations on policy’s own trajectory | Distinct activated targets |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | 4/212 (1.9%) | 4/18 (22.2%) | 1/212 (0.5%) | 1 |
| feasibility | 1/212 (0.5%) | 1/18 (5.6%) | 1/212 (0.5%) | 1 |

7/7 matched decisions advanced the target by at least 100 ms. First dispatch was later in 0 pairs and target TTFT worsened in 1 pairs. Overall target start gain was +5.319 s and target TTFT change was -4.292 s. Net other short / long TTFT change was +92.903 / +3.597 request-s.

For the dispatch threshold alone, the four-bypass rule flagged 1/7 and the feasibility rule flagged 0/7 meaningful advances.

| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |
| --- | ---: | ---: | ---: | ---: |
| 1/1/1 | 0/7 | -92.208 | 0 / 0 / 1 | 0 / 0 / 0 |
| 4/1/1 | 0/7 | -79.332 | 0 / 0 / 1 | 0 / 0 / 0 |
| 16/1/1 | 2/7 | -27.830 | 0 / 2 / 1 | 0 / 2 / 0 |
| 64/1/1 | 6/7 | +178.179 | 1 / 5 / 0 | 0 / 6 / 0 |
| 16/2/1 | 0/7 | -120.733 | 0 / 0 / 1 | 0 / 0 / 0 |
| 16/1/2 | 2/7 | -31.427 | 0 / 2 / 1 | 0 / 2 / 0 |

Of the 2 feasibility misses at the reference weighting, 2 had uncertified preview and 2 had zero prior bypasses. These reasons can overlap. At 2 of these decisions, the current running allocation included work from a previously admitted later-ranked request.

The maximum absolute launch-time difference at the selected decision was 0.083 s across 7 pairs. Among 175 request-pair observations completed before that decision in both arms, the maximum absolute TTFT difference was 0.097 s.

| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | --- | ---: | ---: | --- | --- |
| 12320 / 0.5 / 1 | 20 / 0 | trace_12351 | +0.856 | -0.774 | 44 / 19 · -0.589/-0.007/+2.043/+2.540 · +14.757 | 3 / 2 · -0.008/+0.050/+0.124/+0.124 · +0.166 |
| 12320 / 0.5 / 1 | 21 / 1 | trace_12351 | +0.534 | -0.526 | 44 / 40 · -0.698/+0.015/+0.497/+2.254 · +8.912 | 3 / 1 · -0.004/-0.002/+0.015/+0.015 · +0.009 |
| 12320 / 1 / 1 | 35 / 0 | trace_12367 | +0.154 | +0.249 | 44 / 44 · +0.001/+0.055/+0.094/+14.369 · +16.832 | 3 / 3 · +0.014/+0.089/+0.429/+0.429 · +0.532 |
| 18648 / 0.5 / 1 | 2 / 0 | trace_18659 | +0.318 | -0.335 | 41 / 15 · -0.335/-0.002/+0.005/+1.807 · +2.695 | 6 / 4 · -0.007/+0.021/+0.114/+0.114 · +0.207 |
| 18648 / 0.5 / 1 | 9 / 1 | trace_18665 | +1.958 | -1.679 | 41 / 16 · -2.833/-0.032/+1.849/+6.846 · +29.123 | 6 / 2 · -0.192/-0.038/+1.302/+1.302 · +1.463 |
| 18648 / 0.5 / 1 | 12 / 4 | trace_18665 | +1.164 | -0.916 | 41 / 18 · -2.811/-0.016/+0.859/+6.838 · +16.052 | 6 / 2 · -0.257/-0.050/+1.313/+1.313 · +1.422 |
| 18648 / 1 / 1 | 2 / 0 | trace_18659 | +0.335 | -0.311 | 41 / 23 · -0.101/+0.036/+0.059/+1.492 · +4.532 | 6 / 2 · -0.101/-0.050/+0.059/+0.059 · -0.203 |

### Whole-policy comparisons

Each policy’s target group contains the requests it actually reserved. Groups can differ across policies. Latency changes in GPU runs with zero reservations include replay variation.

| Offset / scale / repeat | Policy | Activations | Target IDs | Target start gain / TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | ---: | --- | ---: | --- | --- |
| 12320 / 0.5 / 1 | feasibility | 0 | — | +0.000 / +0.000 | 44 / 6 · -0.079/-0.068/+0.002/+0.084 · -2.292 | 4 / 2 · -0.068/+0.018/+0.092/+0.092 · +0.059 |
| 12320 / 0.5 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 44 / 7 · -0.065/-0.055/+0.007/+0.115 · -1.902 | 4 / 2 · -0.058/-0.015/+0.115/+0.115 · +0.026 |
| 12320 / 1 / 1 | feasibility | 0 | — | +0.000 / +0.000 | 44 / 27 · -0.017/+0.009/+0.023/+0.268 · +0.631 | 4 / 3 · -0.006/+0.102/+0.268/+0.268 · +0.465 |
| 12320 / 1 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 44 / 44 · +0.023/+0.109/+0.169/+0.380 · +4.974 | 4 / 4 · +0.106/+0.221/+0.380/+0.380 · +0.927 |
| 18648 / 0.5 / 1 | feasibility | 1 | trace_18665 | +0.574 / -0.347 | 41 / 9 · -5.510/-0.002/+0.009/+4.113 · +4.299 | 6 / 3 · -0.153/-0.018/+0.602/+0.602 · +0.913 |
| 18648 / 0.5 / 1 | four_bypass | 1 | trace_18665 | +1.147 / -0.922 | 41 / 18 · -2.766/-0.002/+0.864/+6.833 · +17.300 | 6 / 3 · -0.273/-0.017/+1.338/+1.338 · +1.572 |
| 18648 / 1 / 1 | feasibility | 0 | — | +0.000 / +0.000 | 41 / 5 · -0.034/-0.025/+0.003/+0.052 · -0.733 | 7 / 2 · -0.029/-0.013/+0.052/+0.052 · -0.028 |
| 18648 / 1 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 41 / 25 · -0.023/+0.015/+0.036/+0.052 · +0.425 | 7 / 6 · -0.023/+0.022/+0.052/+0.052 · +0.143 |

| Policy | Aggregate target start gain | Aggregate target TTFT Δ | Net other short / long TTFT Δ | Utility by weighting in protocol order |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | +1.147 | -0.922 | +20.797 / +2.668 | -22.543 / -19.777 / -8.710 / +35.555 / -29.507 / -11.379 |
| feasibility | +0.574 | -0.347 | +1.905 / +1.410 | -2.968 / -1.929 / +2.231 / +18.867 / +0.325 / +0.821 |

[Decision counts](blocks.csv) · [Per-pair metrics](pairs.csv) · [Whole-policy metrics](policies.csv) · [Individual request differences](requests.csv)
