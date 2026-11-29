# Fairway feasibility paired analysis

Start gain is default minus intervention. TTFT change is intervention minus default. All figures are in seconds. Other-request cells show count / harmed count, then minimum, median, nearest-rank p90 and maximum, and the net request-seconds. Positive utility favors the intervention.

## simulator · development

7 blocks, 779 default head decisions, 69 observed bypasses, and 69 eligible decisions (69/779 (8.9%) of head decisions). Matched 17/17 selected pairs on 8 distinct targets, with 17 pairs completed. Misses below refer to the stratified sample of matched pairs.
Default bypasses include 52 tied-timestamp admissions (7,891 tokens) and 111 strictly later admissions (14,036 tokens), with tie data for 69/69 bypass steps.

The capped head-first chunk was feasible at 167 default head decisions. On eligible bypasses the first-pick preview certified 22/69 and left 47/69 uncertified.

| Trigger | Proposals on default head decisions | Proposals on eligible bypasses | Native activations on policy’s own trajectory | Distinct activated targets |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | 12/779 (1.5%) | 12/69 (17.4%) | 3/779 (0.4%) | 3 |
| feasibility | 14/779 (1.8%) | 14/69 (20.3%) | 10/788 (1.3%) | 8 |

17/17 matched decisions advanced the target by at least 100 ms. First dispatch was later in 0 pairs and target TTFT worsened in 0 pairs. Overall target start gain was +37.168 s and target TTFT change was -35.696 s. Net other short / long TTFT change was +595.056 / +1.104 request-s.

For the dispatch threshold alone, the four-bypass rule flagged 3/17 and the feasibility rule flagged 1/17 meaningful advances.

| TTFT weights (target/short/long) | Worthwhile pairs | Total utility | Four-bypass hits / misses / other flags | Feasibility hits / misses / other flags |
| --- | ---: | ---: | ---: | ---: |
| 1/1/1 | 0/17 | -560.464 | 0 / 0 / 3 | 0 / 0 / 1 |
| 4/1/1 | 2/17 | -453.376 | 0 / 2 / 3 | 0 / 2 / 1 |
| 16/1/1 | 5/17 | -25.024 | 2 / 3 / 1 | 0 / 5 / 1 |
| 64/1/1 | 16/17 | +1688.384 | 3 / 13 / 0 | 0 / 16 / 1 |
| 16/2/1 | 3/17 | -620.080 | 1 / 2 / 2 | 0 / 3 / 1 |
| 16/1/2 | 5/17 | -26.128 | 2 / 3 / 1 | 0 / 5 / 1 |

Of the 5 feasibility misses at the reference weighting, 5 had uncertified preview and 2 had zero prior bypasses. These reasons can overlap. At 3 of these decisions, the current running allocation included work from a previously admitted later-ranked request.

| Offset / scale / repeat | Step / prior bypasses | Target | Start gain | Target TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | --- | ---: | ---: | --- | --- |
| 0 / 1 / 1 | 0 / 0 | trace_00008 | +1.840 | -1.840 | 33 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 14 / 1 · +0.000/+0.000/+0.000/+4.048 · +4.048 |
| 0 / 1 / 1 | 17 / 1 | trace_00010 | +7.728 | -7.728 | 33 / 17 · +0.000/+0.368/+4.784/+7.360 · +80.592 | 14 / 1 · -2.944/+0.000/+0.000/+5.152 · +2.208 |
| 0 / 1 / 1 | 20 / 4 | trace_00010 | +6.624 | -6.624 | 33 / 8 · +0.000/+0.000/+4.784/+7.360 · +39.008 | 14 / 1 · -2.944/+0.000/+0.000/+5.152 · +2.208 |
| 4000 / 0.5 / 1 | 2 / 0 | trace_04013 | +3.680 | -3.680 | 35 / 20 · +0.000/+2.208/+6.256/+7.360 · +94.208 | 12 / 0 · -3.680/+0.000/+0.000/+0.000 · -3.680 |
| 4000 / 0.5 / 1 | 3 / 1 | trace_04013 | +3.312 | -3.312 | 35 / 18 · +0.000/+2.576/+5.888/+7.360 · +84.272 | 12 / 0 · -3.312/+0.000/+0.000/+0.000 · -3.312 |
| 4000 / 0.5 / 1 | 6 / 4 | trace_04013 | +2.208 | -2.208 | 35 / 9 · +0.000/+0.000/+5.520/+5.520 · +41.584 | 12 / 0 · -1.840/+0.000/+0.000/+0.000 · -1.840 |
| 4000 / 1 / 1 | 2 / 0 | trace_04013 | +1.472 | -1.472 | 35 / 11 · -1.472/+0.000/+5.520/+7.360 · +43.056 | 12 / 0 · -2.944/+0.000/+0.000/+0.000 · -2.944 |
| 4000 / 1 / 1 | 3 / 1 | trace_04013 | +1.104 | -1.104 | 35 / 9 · -1.104/+0.000/+5.520/+7.360 · +33.120 | 12 / 0 · -2.576/+0.000/+0.000/+0.000 · -2.576 |
| 8000 / 1 / 1 | 0 / 0 | trace_08008 | +1.840 | -1.472 | 34 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 13 / 1 · +0.000/+0.000/+0.000/+4.784 · +4.784 |
| 8000 / 1 / 1 | 19 / 1 | trace_08011 | +1.104 | -1.104 | 34 / 13 · -8.832/+0.000/+2.208/+3.680 · +19.136 | 13 / 4 · -0.736/+0.000/+1.104/+1.104 · +3.312 |
| 12000 / 0.5 / 1 | 19 / 0 | trace_12033 | +0.736 | -0.736 | 42 / 8 · +0.000/+0.000/+2.944/+5.520 · +28.704 | 5 / 0 · -0.736/+0.000/+0.000/+0.000 · -0.736 |
| 12000 / 0.5 / 1 | 20 / 1 | trace_12033 | +0.368 | -0.368 | 42 / 4 · +0.000/+0.000/+0.000/+2.208 · +8.464 | 5 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12000 / 1 / 1 | 19 / 0 | trace_12033 | +0.736 | -0.736 | 42 / 6 · +0.000/+0.000/+2.208/+5.520 · +22.448 | 5 / 0 · -0.368/+0.000/+0.000/+0.000 · -0.368 |
| 12000 / 1 / 1 | 20 / 1 | trace_12033 | +0.368 | -0.368 | 42 / 4 · +0.000/+0.000/+0.000/+2.208 · +8.464 | 5 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 16000 / 1 / 1 | 10 / 0 | trace_16022 | +1.104 | -0.736 | 44 / 7 · -1.472/+0.000/+5.152/+6.992 · +31.648 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 16000 / 1 / 1 | 11 / 1 | trace_16022 | +0.736 | -0.368 | 44 / 10 · -0.736/+0.000/+2.944/+6.992 · +31.648 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 16000 / 1 / 1 | 33 / 4 | trace_16028 | +2.208 | -1.840 | 44 / 4 · +0.000/+0.000/+0.000/+7.360 · +28.704 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |

### Whole-policy comparisons

Each policy’s target group contains the requests it actually reserved. Groups can differ across policies. Latency changes in GPU runs with zero reservations include replay variation.

| Offset / scale / repeat | Policy | Activations | Target IDs | Target start gain / TTFT Δ | Other short TTFT Δ | Other long TTFT Δ |
| --- | --- | ---: | --- | ---: | --- | --- |
| 0 / 1 / 1 | feasibility | 3 | trace_00010, trace_00016, trace_00035 | +6.992 / -6.624 | 33 / 6 · +0.000/+0.000/+2.576/+14.352 · +34.224 | 12 / 1 · -1.840/+0.000/+0.000/+7.360 · +5.520 |
| 0 / 1 / 1 | four_bypass | 1 | trace_00010 | +6.624 / -6.624 | 33 / 8 · +0.000/+0.000/+4.784/+7.360 · +39.008 | 14 / 1 · -2.944/+0.000/+0.000/+5.152 · +2.208 |
| 4000 / 0.5 / 1 | feasibility | 1 | trace_04027 | +0.736 / -0.736 | 35 / 1 · +0.000/+0.000/+0.000/+5.152 · +5.152 | 12 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 4000 / 0.5 / 1 | four_bypass | 1 | trace_04013 | +2.208 / -2.208 | 35 / 9 · +0.000/+0.000/+5.520/+5.520 · +41.584 | 12 / 0 · -1.840/+0.000/+0.000/+0.000 · -1.840 |
| 4000 / 1 / 1 | feasibility | 1 | trace_04027 | +1.472 / -1.472 | 35 / 2 · +0.000/+0.000/+0.000/+5.152 · +10.304 | 12 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 4000 / 1 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 35 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 13 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 8000 / 1 / 1 | feasibility | 0 | — | +0.000 / +0.000 | 34 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 14 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 8000 / 1 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 34 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 14 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12000 / 0.5 / 1 | feasibility | 1 | trace_12044 | +2.944 / -2.944 | 42 / 1 · +0.000/+0.000/+0.000/+7.360 · +7.360 | 5 / 1 · +0.000/+0.000/+7.360/+7.360 · +7.360 |
| 12000 / 0.5 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 42 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 6 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 12000 / 1 / 1 | feasibility | 1 | trace_12044 | +4.416 / -4.416 | 42 / 2 · +0.000/+0.000/+0.000/+11.040 · +19.872 | 5 / 1 · -1.104/+0.000/+4.784/+4.784 · +3.680 |
| 12000 / 1 / 1 | four_bypass | 0 | — | +0.000 / +0.000 | 42 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 | 6 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |
| 16000 / 1 / 1 | feasibility | 3 | trace_16022, trace_16028, trace_16029 | +5.152 / -4.416 | 44 / 16 · -0.736/+0.000/+7.360/+18.032 · +107.088 | 1 / 0 · -1.104/-1.104/-1.104/-1.104 · -1.104 |
| 16000 / 1 / 1 | four_bypass | 1 | trace_16028 | +2.208 / -1.840 | 44 / 4 · +0.000/+0.000/+0.000/+7.360 · +28.704 | 3 / 0 · +0.000/+0.000/+0.000/+0.000 · +0.000 |

| Policy | Aggregate target start gain | Aggregate target TTFT Δ | Net other short / long TTFT Δ | Utility by weighting in protocol order |
| --- | ---: | ---: | ---: | ---: |
| four_bypass | +11.040 | -10.672 | +109.296 / +0.368 | -98.992 / -66.976 / +61.088 / +573.344 / -48.208 / +60.720 |
| feasibility | +21.712 | -20.608 | +184.000 / +15.456 | -178.848 / -117.024 / +130.272 / +1119.456 / -53.728 / +114.816 |

[Decision counts](blocks.csv) · [Per-pair metrics](pairs.csv) · [Whole-policy metrics](policies.csv) · [Individual request differences](requests.csv)
