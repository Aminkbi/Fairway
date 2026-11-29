# Fairway feasibility paired analysis

Start gain is default minus intervention. TTFT change is intervention minus default. All figures are in seconds. Other-request cells show count / harmed count, then minimum, median, nearest-rank p90 and maximum, and the net request-seconds. Positive utility favors the intervention.

## simulator · enriched

4 blocks, 690 default head decisions, 54 observed bypasses, and 53 eligible decisions (53/690 (7.7%) of head decisions). Matched 12/12 selected pairs on 7 distinct targets, with 12 pairs completed. Misses below refer to the stratified sample of matched pairs.
Default bypasses include 43 tied-timestamp admissions (8,487 tokens) and 46 strictly later admissions (7,287 tokens), with tie data for 54/54 bypass steps.

The capped head-first chunk was feasible at 127 default head decisions. On eligible bypasses the first-pick preview certified 34/53 and left 19/53 uncertified.

| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | Native activations on policy’s own trajectory | Distinct activated targets |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | 10/690 (1.4%) | 10/53 (18.9%) | 5/690 (0.7%) | 4 |
| feasibility | 24/690 (3.5%) | 24/53 (45.3%) | 12/708 (1.7%) | 7 |

12/12 matched decisions advanced the target by at least 100 ms. First dispatch was later in 0 pairs and target TTFT worsened in 0 pairs. Overall target start gain was +16.560 s and target TTFT change was -13.984 s. Net other short / long TTFT change was +133.952 / +84.640 request-s.

For the dispatch threshold alone, the four-bypass rule flagged 4/12 and the feasibility rule flagged 4/12 meaningful advances.

| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |
| --- | ---: | ---: | ---: | ---: |
| 1/1/1 | 1/12 | -204.608 | 0 / 1 / 4 | 0 / 1 / 4 |
| 4/1/1 | 1/12 | -162.656 | 0 / 1 / 4 | 0 / 1 / 4 |
| 16/1/1 | 5/12 | +5.152 | 3 / 2 / 1 | 2 / 3 / 2 |
| 64/1/1 | 9/12 | +676.384 | 3 / 6 / 1 | 3 / 6 / 1 |
| 16/2/1 | 4/12 | -128.800 | 3 / 1 / 1 | 2 / 2 / 2 |
| 16/1/2 | 5/12 | -79.488 | 3 / 2 / 1 | 2 / 3 / 2 |

Of the 3 feasibility misses at the reference weighting, 3 had uncertified preview and 1 had zero prior bypasses. These reasons can overlap. At 2 of these decisions, the current running allocation included work from a previously admitted later-ranked request.

| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | --- | ---: | ---: | --- | --- |
| 13664 / 0.5 / 1 | 10 / 0 | trace_13676 | +0.736 | -0.736 | 30 / 4 · -0.736/+0.000/+1.840/+9.568 · +28.336 | 17 / 0 · -0.736/+0.000/+0.000/+0.000 · -0.736 |
| 13664 / 0.5 / 1 | 11 / 1 | trace_13676 | +0.368 | -0.368 | 30 / 2 · -0.368/+0.000/+0.000/+9.568 · +10.304 | 17 / 0 · -0.368/+0.000/+0.000/+0.000 · -0.368 |
| 13664 / 0.5 / 1 | 42 / 4 | trace_13681 | +0.368 | +0.000 | 30 / 1 · +0.000/+0.000/+0.000/+2.208 · +2.208 | 17 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 13664 / 1 / 1 | 10 / 0 | trace_13676 | +0.368 | -0.368 | 30 / 2 · -9.568/+0.000/+0.000/+2.208 · -49.680 | 17 / 2 · +0.000/+0.000/+0.736/+1.840 · +2.576 |
| 13664 / 1 / 1 | 38 / 1 | trace_13681 | +1.104 | -0.736 | 30 / 4 · +0.000/+0.000/+2.208/+2.576 · +9.568 | 17 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 13664 / 1 / 1 | 102 / 4 | trace_13693 | +1.104 | -1.104 | 30 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 17 / 1 · +0.000/+0.000/+0.000/+7.360 · +7.360 |
| 17080 / 0.5 / 1 | 14 / 0 | trace_17092 | +0.368 | +0.000 | 31 / 2 · +0.000/+0.000/+0.000/+0.368 · +0.736 | 16 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 17080 / 0.5 / 1 | 21 / 1 | trace_17096 | +0.368 | +0.000 | 32 / 7 · -0.368/+0.000/+6.992/+9.568 · +46.736 | 15 / 4 · -8.832/+0.000/+19.136/+19.504 · +43.424 |
| 17080 / 0.5 / 1 | 39 / 4 | trace_17102 | +4.784 | -4.784 | 32 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 15 / 3 · -3.312/+0.000/+15.824/+18.032 · +32.384 |
| 17080 / 1 / 1 | 7 / 0 | trace_17091 | +2.944 | -2.576 | 32 / 16 · -1.472/+0.552/+3.680/+4.416 · +42.688 | 15 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 17080 / 1 / 1 | 8 / 1 | trace_17091 | +2.576 | -2.208 | 32 / 14 · -1.840/+0.000/+3.680/+4.048 · +37.168 | 15 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 17080 / 1 / 1 | 11 / 4 | trace_17091 | +1.472 | -1.104 | 32 / 3 · -1.104/+0.000/+0.000/+2.944 · +5.888 | 15 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |

### Whole-policy comparisons

Each policy’s target group contains the requests it actually reserved. Groups can differ across policies. Latency changes in GPU runs with zero reservations include replay variation.

| Offset / scale / repeat | Policy | Activations | Target IDs | Target start gain / TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | ---: | --- | ---: | --- | --- |
| 13664 / 0.5 / 1 | feasibility | 4 | trace_13676, trace_13681, trace_13683, trace_13693 | +4.416 / -3.680 | 30 / 9 · -0.368/+0.000/+2.576/+9.568 · +32.752 | 14 / 1 · -1.472/+0.000/+0.000/+16.192 · +11.776 |
| 13664 / 0.5 / 1 | four_bypass | 1 | trace_13681 | +0.368 / +0.000 | 30 / 1 · +0.000/+0.000/+0.000/+2.208 · +2.208 | 17 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 13664 / 1 / 1 | feasibility | 2 | trace_13681, trace_13693 | +2.576 / -2.208 | 30 / 2 · +0.000/+0.000/+0.000/+6.992 · +9.200 | 16 / 1 · -1.472/+0.000/+0.000/+16.192 · +12.144 |
| 13664 / 1 / 1 | four_bypass | 1 | trace_13693 | +1.104 / -1.104 | 30 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 17 / 1 · +0.000/+0.000/+0.000/+7.360 · +7.360 |
| 17080 / 0.5 / 1 | feasibility | 3 | trace_17102, trace_17110, trace_17129 | +13.616 / -12.880 | 32 / 4 · +0.000/+0.000/+4.048/+6.992 · +22.448 | 13 / 4 · -6.256/+0.000/+26.496/+30.544 · +68.448 |
| 17080 / 0.5 / 1 | four_bypass | 1 | trace_17102 | +4.784 / -4.784 | 32 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 15 / 3 · -3.312/+0.000/+15.824/+18.032 · +32.384 |
| 17080 / 1 / 1 | feasibility | 3 | trace_17102, trace_17110, trace_17129 | +13.616 / -12.880 | 32 / 4 · +0.000/+0.000/+4.048/+6.992 · +22.448 | 13 / 4 · -6.256/+0.000/+26.496/+30.544 · +68.448 |
| 17080 / 1 / 1 | four_bypass | 2 | trace_17091, trace_17102 | +6.256 / -5.888 | 32 / 3 · -1.104/+0.000/+0.000/+2.944 · +5.888 | 14 / 3 · -3.312/+0.000/+15.824/+18.032 · +32.384 |

| Policy | Aggregate target start gain | Aggregate target TTFT Δ | Net other short / long TTFT Δ | Utility by weighting in protocol order |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | +12.512 | -11.776 | +8.096 / +72.128 | -68.448 / -33.120 / +108.192 / +673.440 / +100.096 / +36.064 |
| feasibility | +34.224 | -31.648 | +86.848 / +160.816 | -216.016 / -121.072 / +258.704 / +1777.808 / +171.856 / +97.888 |

## simulator · ordinary

4 blocks, 214 default head decisions, 23 observed bypasses, and 21 eligible decisions (21/214 (9.8%) of head decisions). Matched 8/8 selected pairs on 3 distinct targets, with 8 pairs completed. Misses below refer to the stratified sample of matched pairs.
Default bypasses include 26 tied-timestamp admissions (3,844 tokens) and 32 strictly later admissions (3,523 tokens), with tie data for 23/23 bypass steps.

The capped head-first chunk was feasible at 79 default head decisions. On eligible bypasses the first-pick preview certified 5/21 and left 16/21 uncertified.

| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | Native activations on policy’s own trajectory | Distinct activated targets |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | 4/214 (1.9%) | 4/21 (19.0%) | 1/214 (0.5%) | 1 |
| feasibility | 1/214 (0.5%) | 1/21 (4.8%) | 1/214 (0.5%) | 1 |

8/8 matched decisions advanced the target by at least 100 ms. First dispatch was later in 0 pairs and target TTFT worsened in 0 pairs. Overall target start gain was +8.464 s and target TTFT change was -8.464 s. Net other short / long TTFT change was +118.496 / +5.888 request-s.

For the dispatch threshold alone, the four-bypass rule flagged 1/8 and the feasibility rule flagged 0/8 meaningful advances.

| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |
| --- | ---: | ---: | ---: | ---: |
| 1/1/1 | 0/8 | -115.920 | 0 / 0 / 1 | 0 / 0 / 0 |
| 4/1/1 | 0/8 | -90.528 | 0 / 0 / 1 | 0 / 0 / 0 |
| 16/1/1 | 6/8 | +11.040 | 0 / 6 / 1 | 0 / 6 / 0 |
| 64/1/1 | 8/8 | +417.312 | 1 / 7 / 0 | 0 / 8 / 0 |
| 16/2/1 | 0/8 | -107.456 | 0 / 0 / 1 | 0 / 0 / 0 |
| 16/1/2 | 6/8 | +5.152 | 0 / 6 / 1 | 0 / 6 / 0 |

Of the 6 feasibility misses at the reference weighting, 6 had uncertified preview and 4 had zero prior bypasses. These reasons can overlap. At 4 of these decisions, the current running allocation included work from a previously admitted later-ranked request.

| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | --- | ---: | ---: | --- | --- |
| 12320 / 0.5 / 1 | 20 / 0 | trace_12351 | +1.104 | -1.104 | 44 / 9 · -1.104/+0.000/+2.208/+2.944 · +16.560 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12320 / 0.5 / 1 | 21 / 1 | trace_12351 | +0.736 | -0.736 | 44 / 6 · -1.104/+0.000/+1.104/+2.576 · +9.568 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12320 / 1 / 1 | 20 / 0 | trace_12351 | +1.104 | -1.104 | 44 / 9 · -1.104/+0.000/+2.208/+2.576 · +15.456 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12320 / 1 / 1 | 21 / 1 | trace_12351 | +0.736 | -0.736 | 44 / 6 · -1.104/+0.000/+1.104/+2.576 · +9.200 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 18648 / 0.5 / 1 | 2 / 0 | trace_18659 | +0.368 | -0.368 | 41 / 3 · -0.368/+0.000/+0.000/+2.208 · +3.680 | 6 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 18648 / 0.5 / 1 | 9 / 1 | trace_18665 | +2.576 | -2.576 | 41 / 15 · -2.576/+0.000/+2.576/+7.360 · +38.272 | 6 / 2 · -0.368/+0.000/+2.208/+2.208 · +2.944 |
| 18648 / 0.5 / 1 | 12 / 4 | trace_18665 | +1.472 | -1.472 | 41 / 6 · -2.576/+0.000/+1.104/+7.360 · +20.608 | 6 / 2 · -0.368/+0.000/+2.208/+2.208 · +2.944 |
| 18648 / 1 / 1 | 2 / 0 | trace_18659 | +0.368 | -0.368 | 41 / 3 · +0.000/+0.000/+0.000/+1.840 · +5.152 | 6 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |

### Whole-policy comparisons

Each policy’s target group contains the requests it actually reserved. Groups can differ across policies. Latency changes in GPU runs with zero reservations include replay variation.

| Offset / scale / repeat | Policy | Activations | Target IDs | Target start gain / TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | ---: | --- | ---: | --- | --- |
| 12320 / 0.5 / 1 | feasibility | 0 | — | +0.000 / +0.000 | 44 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 4 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12320 / 0.5 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 44 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 4 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12320 / 1 / 1 | feasibility | 0 | — | +0.000 / +0.000 | 44 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 4 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12320 / 1 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 44 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 4 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 18648 / 0.5 / 1 | feasibility | 1 | trace_18665 | +0.736 / -0.736 | 41 / 4 · -5.152/+0.000/+0.000/+4.784 · +6.624 | 6 / 2 · -0.368/+0.000/+1.104/+1.104 · +1.840 |
| 18648 / 0.5 / 1 | four_bypass | 1 | trace_18665 | +1.472 / -1.472 | 41 / 6 · -2.576/+0.000/+1.104/+7.360 · +20.608 | 6 / 2 · -0.368/+0.000/+2.208/+2.208 · +2.944 |
| 18648 / 1 / 1 | feasibility | 0 | — | +0.000 / +0.000 | 41 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 7 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 18648 / 1 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 41 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 7 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |

| Policy | Aggregate target start gain | Aggregate target TTFT Δ | Net other short / long TTFT Δ | Utility by weighting in protocol order |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | +1.472 | -1.472 | +20.608 / +2.944 | -22.080 / -17.664 / +0.000 / +70.656 / -20.608 / -2.944 |
| feasibility | +0.736 | -0.736 | +6.624 / +1.840 | -7.728 / -5.520 / +3.312 / +38.640 / -3.312 / +1.472 |

[Decision counts](blocks.csv) · [Per-pair metrics](pairs.csv) · [Whole-policy metrics](policies.csv) · [Individual request differences](requests.csv)
