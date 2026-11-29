# Studies and evidence

The study follows two questions. The first measures where long requests wait and when a bypass-count guard acts. The second instruments the live first-chunk decision and asks whether that information identifies worthwhile reservations on unseen windows. [Methods](methods.md) · [Related work](related-work.md)

The portable archives retain measured times relative to case start, scheduler decisions, configuration and engine fingerprints. They replace per-allocation identifiers with local archive IDs. Their manifests bind the packaged records to those IDs. [Artifact builder](../build_reproducibility_artifacts.py)

## Experiments

| Study | Design | Evidence |
| --- | --- | --- |
| Archived T4 pilot | Offsets 0, 8,000 and 16,000, six policies and one run per condition. Two reservations prompted an instrumented follow-up. | [Pilot manifest](../artifacts/t4-mooncake/manifest.json) · [Raw pilot](../artifacts/t4-mooncake/colab-t4-mooncake-results.zip) |
| Paired T4 timing | Forty cases across offsets 4,000 and 12,000, scales 1.0 and 0.5, five policies and two order-reversed repeats. The experiment fixed its settings before measuring outcomes. | [Configuration](../fairway_paired_config.json) · [Manifest](../artifacts/t4-paired/manifest.json) · [Paired analysis](../artifacts/t4-paired/paired-analysis.md) |
| Retrospective T4 timing | Twelve cases revisiting the three pilot windows at original rate, with two policies and two repeats. The prior positive and negative pilot outcomes were known. Offset 0 repeat two used a separate T4 runtime with the same recorded profile. | [Configuration](../fairway_pilot_timing_config.json) · [Manifest](../artifacts/t4-pilot-timing/manifest.json) · [Paired analysis](../artifacts/t4-pilot-timing/paired-analysis.md) |
| First-chunk simulator | Seven development conditions across the five previously studied windows and eight holdout conditions. Probe ablation and all 37 selected one-shot pairs met the allocation and first-divergence checks. | [Frozen protocol](../FEASIBILITY_PROTOCOL_2026-11-28.md) · [Development results](../artifacts/feasibility/analysis-development/paired-analysis.md) · [Holdout results](../artifacts/feasibility/analysis-holdout/paired-analysis.md) |
| First-chunk T4 | One development block, seven complete holdout blocks and two additional matched pairs in partial block 8. Collection stopped at the 120-minute free-compute limit. Second repeats did not start. | [Configuration](../fairway_feasibility_config.json) · [Manifest](../artifacts/feasibility/t4/manifest.json) · [Complete blocks](../artifacts/feasibility/analysis-t4/paired-analysis.md) · [Partial block analysis](../artifacts/feasibility/analysis-t4-partial-08/paired-analysis.md) |

## Initial measurement

In the primary default-Fairway cases, 76 long-request observations accumulated 2,362.486 request-seconds to first dispatch. The queue audit attributed 1,915.782 seconds (81.1%) to waiting behind an older request, 387.627 seconds (16.4%) to waiting at the head during full running-budget batches, and 17.000 seconds (0.72%) to bypass at the head. The four-bypass guard made zero reservations and reproduced the default allocation order in those eight paired blocks. Across separate blocked-head batch spans, 56 batches lasting 11.786 seconds ran entirely on requests previously admitted ahead of the head. FCFS recorded zero such batches. [Queue residence](../artifacts/t4-paired/queue-residence.csv) · [Order audit](../artifacts/t4-paired/ordering-check.csv) · [Running work by age](../artifacts/t4-paired/running-work-by-age.csv)

The retrospective guard made four reservations on two distinct requests. Across the active pairs, targets advanced first dispatch by 12.474 seconds and reduced TTFT by 12.565 seconds. Other short requests had a net increase of 231.252 request-seconds of TTFT, while other long requests had a net decrease of 12.531 request-seconds. One guarded request’s first-dispatch gain ranged from 4.833 to 5.410 seconds across repeats. The other ranged from 1.114 to 1.117 seconds. These are paired comparisons of whole policies. [Retrospective target and repeat effects](../artifacts/t4-pilot-timing/paired-analysis.md)

## First-chunk follow-up

The holdout windows were fixed from trace inputs before execution. The ordinary offsets are 12,320 and 18,648. The enriched offsets are 13,664 and 17,080. Each condition uses original or doubled offered rate. On T4, the development observation control agreed with all 161 native batches, and all three one-shot pairs first diverged at their intended decision. [Window features](../artifacts/feasibility/window-features.json) · [T4 development archive](../artifacts/feasibility/t4/fairway-feasibility-block-00.zip)

| Completed T4 holdout cohort | Eligible default decisions | Matched pairs / distinct targets | Total earlier dispatch / target TTFT change (s) | Other short / long TTFT change (request-s) | Worthwhile at equal / reference weights |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 18 / 212 head decisions | 7 / 4 | +5.319 / −4.292 | +92.903 / +3.597 | 0 / 2 |
| Enriched | 39 / 536 head decisions | 9 / 4 | +7.442 / −5.895 | +59.250 / +18.313 | 1 / 2 |

All 16 pairs in the complete holdout blocks matched through the target decision and advanced first dispatch by at least 100 ms. Two interventions increased the target’s TTFT. Both triggers missed every sampled opportunity that met the reference objective, which sets the target’s TTFT weight at 16 and every other request’s at one. The two reference-positive ordinary decisions involved the same request at two rates, and each preceded its first bypass. The frozen decision required at least two distinct ordinary targets. Default Fairway is retained. [Per-pair TTFT distributions, trigger counts and six weightings](../artifacts/feasibility/analysis-t4/paired-analysis.md) · [Request-level changes](../artifacts/feasibility/analysis-t4/requests.csv)

Partial block 8 covers offset 17,080 at doubled rate. Two pairs passed matching. The intervention at step 39 and all whole-policy arms in that block were unfinished. Blocks 9–16 were never started. Run-to-run variation at a fixed native holdout condition remains unverified. [Partial checkpoint](../artifacts/feasibility/t4/fairway-feasibility-partial-08.zip) · [Collection manifest](../artifacts/feasibility/t4/manifest.json)

## Historical notebooks

Run the builders from the repository root to regenerate the controlled and trace pilot, primary timing and retrospective timing notebooks. The retrospective builder uses the generated primary notebook as its template. The archived data describe the versions used at collection time. [Pilot builder](../build_notebook.py) · [Primary builder](../build_paired_notebook.py) · [Retrospective builder](../build_pilot_timing_notebook.py)

```sh
python build_notebook.py
python build_paired_notebook.py
python build_pilot_timing_notebook.py
```
