# Mooncake ToolAgent replay sensitivity

The synthetic experiments ask whether promoting the lower-work request helps the target and the rest of the system. This supplement retains the same simulator, eligibility rule, single adjacent swap and outcome definitions. It substitutes the timestamps, input lengths, output lengths and prefix identities from the pinned Mooncake ToolAgent log. The log is used as offered ingress. Service and outcomes are computed by the simulator. [Pinned trace](https://raw.githubusercontent.com/kvcache-ai/Mooncake/3cca71daccf2a7afb8fe3f0295358f70e3a69fdb/FAST25-release/traces/toolagent_trace.jsonl) · [Model and estimands](controlled-simulation.md)

## Sample and mapping

The driver verifies the pinned SHA-256 and sorts rows by timestamp with source order breaking ties. It takes complete 36-second half-open intervals starting at 0, 72, 144 seconds and so on. The 36-second gaps prevent overlap and limit immediate serial dependence. The driver excludes any slice containing a row from the archived Mooncake, pilot, paired or feasibility studies, including their warm-up rows. Eight of 49 candidate windows overlap those offsets. The remaining 41 windows contain 10,009 unique trace rows. No slice is enriched by queue state, prefix reuse or outcomes. Cache and queue start empty per slice. The first six seconds precede eligible sampling and allow initial cache and queue buildup. Select the first eligible step in each of [6, 15), [15, 24) and [24, 33) seconds of original trace time. Continue both arms with every remaining arrival through the slice boundary and drain. The original trace row numbers of both promoted and older requests are included with each arm pair. [Sampling manifest](../artifacts/admission/trace-sim-manifest.json)

In the primary mapping, a trace arrival at relative time \(t\) milliseconds becomes simulation time \(\lceil t / 50 \rceil\). This is an offered-arrival mapping. All service, TTFT and request-area values are in simulator units. Each modeled prefill unit represents 2,048 trace prompt tokens and each simulated output token represents up to 32 trace output tokens. Both lengths are rounded up, then floored at 2 and capped at 24. The floor affects 10.6% of input lengths and 50.9% of output lengths. The cap affects 1.6% of input lengths and 1.8% of output lengths. The single shared block matches the first four 512-token trace hashes if the prompt supplies a complete 2,048-token prefix. Other requests receive unique prefixes. Additional shared suffixes remain private in this model. The outputs preserve coarse length differences and workload timing, with substantial loss of granularity for short outputs. All configurations have the same 8-unit work budget and 8 running slots. [Workload measurements](../artifacts/admission/trace-sim-workloads.csv)

The primary cell uses 40 KV blocks and FCFS continuation. The other cells use 96 blocks, halve the intervals between offered arrivals by mapping 100 trace milliseconds to one simulator unit, or use matched cache-hit-first continuation on the primary cell's exact FCFS states. Earlier allocations and arrivals match through each branch within a pair. Both capacity and arrival scaling can change the eligible population across cells. The capacity cells' equal site counts do not imply equal branch identities.

All four configurations yielded three eligible decisions per retained window for 123 pairs per cell. The analysis first averages within a time window, then averages the 41 window values equally. The 2,000-draw percentile bootstrap resamples 216-second epochs holding up to three retained windows together. There are 17 epochs with observations. Pointwise intervals describe variation across temporal groups in this one trace, which may remain dependent. The sample yields no estimate of between-trace uncertainty.

## Results

| Follow-up, primary 40-block replay | Change in summed pre-first-token area | Pointwise 95% interval |
| --- | ---: | ---: |
| 8 time units | −0.98 | [−1.25, −0.71] |
| 32 time units | −1.31 | [−3.83, +1.24] |
| 128 time units | +0.70 | [−4.93, +6.09] |
| Drain | +6.76 | [+1.20, +12.66] |

At 40 blocks, focal TTFT fell by 2.25 [1.59, 3.01] time units and older TTFT rose by 0.75 [0.54, 1.02]. At 23.6% [16.7%, 30.2%] of sites, focal TTFT improved while summed TTFT worsened through drain. The visible-request area effect was −0.13 [−3.73, +3.36] request-time units and the new-arrival contribution was +6.89 [+2.55, +11.34]. The area of all requests through drain also increased for completion by +7.06 [+0.91, +13.28]. Both drain goodput intervals spanned zero. At two decisions, the visible cohort improved and the aggregate worsened, a strict sign change at 1.6% [0.0%, 3.8%] of sites. The mean contribution of new arrivals is more precisely measured than the rate of those individual reversals in this trace. [Pair summaries](../artifacts/admission/trace-sim-summary.csv)

At 96 blocks, the whole-workload drain first-token area fell by 0.72 [0.44, 0.97] request-time units, even though focal gain and system harm co-occurred in 8.9% [4.5%, 13.3%] of decisions. The drain estimate under compressed arrivals was −7.03 [−63.17, +47.49] and under matched locality continuation was −7.55 [−22.97, +8.09] request-time units. A primary replay drains at mean time 742.6, with the last offered arrival at time 689.3 on average and 26.6 preemptions per replay. The 96-block configuration averaged no preemptions. Pressure differences provide context for the outcome changes. The modeled preemption, cache and timing assumptions remain possible explanations for why these cells differ. [Raw pair outcomes](../artifacts/admission/trace-sim-pairs.csv.gz) · [Workload measurements](../artifacts/admission/trace-sim-workloads.csv)

## Reproduction

Run from the repository root using the Python standard library. The driver downloads the trace from the pinned URL if the local input is absent, then checks its SHA-256 before reading it.

```bash
python3 -m admission.run_trace_dispatch
```

The manifest records the input hash, mapping configuration, retained and excluded windows, and output checksums. This replay uses one real arrival and request-mark source in a simplified finite simulation. It offers no estimate of native service time or production incidence. [Driver](../admission/run_trace_dispatch.py) · [Manifest](../artifacts/admission/trace-sim-manifest.json)
