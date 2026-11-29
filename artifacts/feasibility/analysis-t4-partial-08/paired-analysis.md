# Fairway feasibility paired analysis

Start gain is default minus intervention. TTFT change is intervention minus default. All figures are in seconds. Other-request cells show count / harmed count, then minimum, median, nearest-rank p90 and maximum, and the net request-seconds. Positive utility favors the intervention.

Incomplete T4 checkpoint for block 8. This diagnostic scores the completed pair arms. Whole-policy comparisons use complete blocks.

## t4 · enriched

1 blocks, 154 default head decisions, 15 observed bypasses, and 14 eligible decisions (14/154 (9.1%) of head decisions). Matched 2/3 selected pairs on 2 distinct targets, with 2 pairs completed. Misses below refer to the stratified sample of matched pairs.
Default bypasses include 13 tied-timestamp admissions (2,710 tokens) and 11 strictly later admissions (473 tokens), with tie data for 15/15 bypass steps.

The capped head-first chunk was feasible at 33 default head decisions. On eligible bypasses the first-pick preview certified 11/14 and left 3/14 uncertified.

Native capped allocation outcomes were feasible 33, running used budget 121.

| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | Native activations on policy’s own trajectory | Distinct activated targets |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | 3/154 (1.9%) | 3/14 (21.4%) | — | — |
| feasibility | 8/154 (5.2%) | 8/14 (57.1%) | — | — |

2/2 matched decisions advanced the target by at least 100 ms. First dispatch was later in 0 pairs and target TTFT worsened in 1 pairs. Overall target start gain was +0.903 s and target TTFT change was -0.073 s. Net other short / long TTFT change was +99.031 / +106.336 request-s.

For the dispatch threshold alone, the four-bypass rule flagged 0/2 and the feasibility rule flagged 0/2 meaningful advances.

| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |
| --- | ---: | ---: | ---: | ---: |
| 1/1/1 | 1/2 | -205.294 | 0 / 1 / 0 | 0 / 1 / 0 |
| 4/1/1 | 1/2 | -205.074 | 0 / 1 / 0 | 0 / 1 / 0 |
| 16/1/1 | 1/2 | -204.193 | 0 / 1 / 0 | 0 / 1 / 0 |
| 64/1/1 | 0/2 | -200.670 | 0 / 0 / 0 | 0 / 0 / 0 |
| 16/2/1 | 1/2 | -303.225 | 0 / 1 / 0 | 0 / 1 / 0 |
| 16/1/2 | 0/2 | -310.530 | 0 / 0 / 0 | 0 / 0 / 0 |

Of the 1 feasibility misses at the reference weighting, 1 had uncertified preview and 1 had zero prior bypasses. These reasons can overlap. At 0 of these decisions, the current running allocation included work from a previously admitted later-ranked request.

The maximum absolute launch-time difference at the selected decision was 0.025 s across 2 pairs. Among 26 request-pair observations completed before that decision in both arms, the maximum absolute TTFT difference was 0.089 s.

| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | --- | ---: | ---: | --- | --- |
| 17080 / 0.5 / 1 | 14 / 0 | trace_17092 | +0.610 | +0.007 | 31 / 15 · -0.213/-0.003/+0.011/+0.248 · -0.376 | 16 / 11 · -0.133/+0.012/+0.084/+0.087 · +0.156 |
| 17080 / 0.5 / 1 | 21 / 1 | trace_17096 | +0.293 | -0.081 | 32 / 7 · -0.197/-0.046/+16.110/+18.344 · +99.407 | 15 / 4 · -6.233/-0.082/+33.215/+33.345 · +106.180 |

[Decision counts](blocks.csv) · [Per-pair metrics](pairs.csv) · [Whole-policy metrics](policies.csv) · [Individual request differences](requests.csv)
