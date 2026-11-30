# Research log

## 30 November 2026

| Decision | Evidence and consequence |
| --- | --- |
| Reproduce the first-chunk study before choosing a direction | All 74 historical checksums verified and 15 historical simulator blocks reproduced byte for byte. Most of the pooled 81.1% pre-head waiting share came from one of two windows. The historical model matched native head/admission sequences in only four of 14 comparisons. The archival study remains a scoped native result and a source of hypotheses. |
| Drop guard tuning as the primary question | The original intervention yielded four sample positives under its reference weighting and neither trigger found them. A timing-placebo diagnostic changes one other utility sign. The archive gives inadequate support for another trigger proposal. |
| Narrow the literature claim | HAServe already compares feasible immediate actions against a common continuation and scores pending TTFT. Vahidi examines opportunity and recommendation erasure and paired whole-module trajectories. Duru already demonstrates delay redistribution between admission and execution. Study the signed effect of one executed waiting-order change on future arrivals, with identical offered inputs and a common policy within each pair. |
| Test a controlled model first | Compare the two continuations after one feasible adjacent swap. Track dispatch, first token, completion, TPOT, SLO counts and resource pressure. Use a seed bootstrap rather than treating multiple branches of the same workload as independent. |
| Challenge the observed focal gain | The tight-KV cell produced frequent preemption. Added an exploratory intermediate-capacity cell and a same-state expansion in both arms after the branch, plus same-state locality continuation. The expansion reduced the focal gain and removed observed dispatch/TTFT reversals, while the joint private gain and aggregate loss remained possible. |
| Test the visible cohort directly | Report the exact first-token wait decomposition for arrivals before and after the branch. In the tight-KV synthetic model the direction can differ. Mean all-request effects through drain remain uncertain. |
| Replace synthetic arrivals and marks for a sensitivity check | Retained 41 objectively spaced Mooncake windows excluding historical offsets. In the 40-block replay the sign of mean aggregate area changes with follow-up; future arrivals contribute an increase of 6.89 request-time units at drain. The 96-block result goes the other way. The sample contains one trace and therefore estimates within-trace variation only. |
| Review design independently | The reviewer asks for a native same-version comparison, sham branches, an open-loop clock and validation of mixed-output effects. The CPU swaps and native competition gate select different populations. Both sets use transparent eligibility and both report their denominators. |

[Historical audit](fairway-audit.md) · [Literature](literature-review.md) · [Controlled model](controlled-simulation.md) · [Trace sensitivity](mooncake-replay.md) · [Independent review](peer-review.md)

## Ferdowsi Cloud

Times are local to Tehran on 30 November. The 32 GB selection was system RAM. The RTX 3090 plan includes 24 GB VRAM, 16 vCPUs and a 150 GB disk. The dashboard quoted 728,500 IRR per hour.

- Confirmed the 3090 order at 11:13. The instance was observed active at 11:21. The timed budget started at confirmation for a conservative cutoff.
- Direct SSH timed out despite the default TCP/22 firewall rule. The public web console intermittently returned HTTP 503 and required password login when reached. SSH through the existing local proxy authenticated with the research-specific key and confirmed the RTX 3090, driver 595.80 and CUDA driver capability 13.2.
- The initial remote package install timed out on external indexes. Switched to the Runflare mirror after verifying its vLLM wheel hash agreed with PyPI. The direct mirror installed vLLM 0.16.0 and Torch 2.9.1+cu128. Staged the official Qwen model and verified its SHA-256. The first engine startup found missing Python development headers. Extracted the Ubuntu package in the experiment directory and set the include path for the retry.
- The dependency-free CUDA timing run completed all 17 cases and saved 80 shuffled repetitions for each case. It measured synthetic scalar kernels. It did not provide transformer or serving execution measurements.

[CUDA timings](../artifacts/admission/gpu-microbench-3090.json) · [Native pilot commands](native-pilot.md)
- The corrected include path let Triton compile its Python binding. Both 32-pair native matrices then completed. The logical-step matrix prompted a 20 ms fixed post-branch arrival protocol, based on the logical-step median batch time. All 64 pairs passed matching and all exports agreed byte for byte with the remote hashes before cleanup. Fixed-future baseline repeats often diverged in later allocations, so the native result is scoped as a pilot with timing variability.
- Deleted the temporary instance with the user's approval at 12:07 Tehran time, 53 minutes and 27 seconds after accepting the order. The dashboard subsequently showed no GPU servers. No account top-up was performed.
