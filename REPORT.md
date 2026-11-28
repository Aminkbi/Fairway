# Where long requests wait in Fairway

In 40 paired Tesla T4 replays, bypass accounted for 4.1% of the default policy’s measured head-wait batch time and 0.72% of cumulative long-request wait to first dispatch. The oldest request spent far more measured batch time waiting for running work to release budget. The first-chunk guard never activated in the two new windows, at either arrival rate. The archived pilot shows individual reservations can help under a different burst sequence.

How much of long-request start delay is spent at the head while the scheduler admits younger requests, and what happens to those requests’ start delay and other requests’ TTFT when the guard reserves a chunk?

## Mechanism and scope

Alikhani et al.’s Fairway preprint ranks the same waiting requests in two lanes. The Fast lane uses cached tokens per uncached token plus waiting time relative to a prompt-size-based patience term. The Fair lane uses arrival order. Algorithm 1 merges the lanes by uncached-work charges and resets the charges every scheduling step. Appendix A bounds work placed ahead of the oldest request in that step by its uncached work divided by the Fast-lane weight, plus the last predecessor’s work minus the first predecessor’s work. First-chunk admission also depends on the budget left after running requests, KV capacity and a free running slot. A request with uncached work near or above four full step budgets at weight 4 can be bypassed across multiple steps. [Fairway preprint, §4.4 and Appendix A](https://arxiv.org/abs/2611.02082v1)

The local guard waits for four steps in which a younger request started and the oldest waiting request did not. When the head’s estimated uncached work is at least four times the current budget left for waiting requests, the guard can move it earlier and reserve up to 64 tokens in the trace replay. Once it starts, native vLLM can give its subsequent chunks running priority. Advancing one older request can defer other first chunks. Increasing the lane weight from 4 to 6 acts earlier by charging Fast-lane picks more, with no reservation. [Guard and GPU scheduler](fairway_gpu.py) · [vLLM 0.16.0 scheduler](https://github.com/vllm-project/vllm/blob/v0.16.0/vllm/v1/core/sched/scheduler.py)

In the archived controlled T4 flood, Fairway weights 4 and 5 both served 12 full rounds of cache-hit arrivals before the cold request started. Weight 6 started it on step 0 with a 512-token chunk, and the guard at weight 4 started it on step 4 with a 256-token chunk. Against weight 4, weight 6 moved cold TTFT from 81.89 to 22.58 seconds while moving hot median TTFT from 5.39 to 32.45 seconds. The guard produced 44.17 seconds and 25.35 seconds, respectively. The controlled CPU fixture has the same weight-5/6 transition under 40 offered rounds. These are results for the specified flood and its work ratios. [GPU flood summary](results/weight-sweep/gpu-summary.csv) · [CPU fixture summary](results/weight-sweep/cpu-flood.csv)

## Archived T4 trace pilot

The pilot ran three Mooncake windows, 48 measured requests per window, under six policies. It used one Tesla T4, Qwen2.5-1.5B-Instruct, FP16 eager execution, vLLM 0.16.0 and a 512-token step budget. Prompts and trace prefix blocks were divided by four, prompts were capped at 10,240 tokens and each request generated one token. Each policy had the same eight warmup requests and a fresh prefix cache. The full-prompt cutoff for the long cohort was 2,048 scaled tokens. All policy pairs used the same trace IDs and offered times. Each policy/window combination ran once. [Pilot manifest](results/t4-mooncake/manifest.json) · [Raw pilot archive](results/t4-mooncake/colab-t4-mooncake-results.zip)

| Offset | Long / short n | Policy | Long max start (s) | Short median TTFT (s) | Max bypasses | Guards |
| ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| 0 | 15 / 33 | FCFS | 68.346 | 70.043 | 0 | 0 |
| 0 | 15 / 33 | k-LPM 8 | 70.608 | 12.988 | 3 | 0 |
| 0 | 15 / 33 | Fairway/4 | 61.181 | 4.388 | 10 | 0 |
| 0 | 15 / 33 | Fairway/6 | 61.100 | 4.393 | 7 | 0 |
| 0 | 15 / 33 | Guard/4 | 61.065 | 4.897 | 4 | 1 |
| 8,000 | 14 / 34 | FCFS | 39.691 | 17.214 | 0 | 0 |
| 8,000 | 14 / 34 | k-LPM 8 | 39.718 | 7.236 | 3 | 0 |
| 8,000 | 14 / 34 | Fairway/4 | 39.523 | 7.159 | 4 | 0 |
| 8,000 | 14 / 34 | Fairway/6 | 39.677 | 7.199 | 3 | 0 |
| 8,000 | 14 / 34 | Guard/4 | 39.601 | 7.205 | 4 | 0 |
| 16,000 | 4 / 44 | FCFS | 38.354 | 37.605 | 0 | 0 |
| 16,000 | 4 / 44 | k-LPM 8 | 38.368 | 2.495 | 2 | 0 |
| 16,000 | 4 / 44 | Fairway/4 | 38.156 | 1.241 | 6 | 0 |
| 16,000 | 4 / 44 | Fairway/6 | 37.847 | 1.181 | 7 | 0 |
| 16,000 | 4 / 44 | Guard/4 | 37.915 | 1.196 | 4 | 1 |

Each long-cohort p99 is its observed maximum under nearest-rank estimation. The pilot covers 144 distinct measured requests and 864 observations across policies. Within each window, cached-token reuse was identical across all six policies at 27.74%, 35.59% and 43.89%. Every measured request had some cached tokens, and 15, 13 and 4 requests respectively had at least 2,048 uncached tokens at admission. The heavy and hit cohorts had the same request IDs across policies in this archive. The replay processed about 0.59–0.61, 0.99 and 0.97 requests per second across policies in the three windows, including the offered arrival span and drain. [Raw pilot archive](results/t4-mooncake/colab-t4-mooncake-results.zip)

The two guarded requests received a 64-token first chunk. At offset 0, `trace_00010` started 5.183 seconds sooner and received its first token 5.225 seconds sooner than under Fairway/4. At offset 16,000, `trace_16028` started 1.233 seconds sooner and received its first token 1.217 seconds sooner. The worst long request in each window was a different request. The guard changed long maximum start by −0.115, +0.078 and −0.241 seconds, and short median TTFT by +0.509, +0.047 and −0.045 seconds. At offsets 0 and 16,000, the sum of matched TTFT differences across the other short requests was +59.398 and +63.455 request-seconds, respectively. Fairway/6 had lower maximum bypasses in two windows and higher maximum bypasses in one. Fairway/8 raised the long maximum by 9.096 seconds at offset 0 despite lowering maximum bypasses there. [Raw pilot archive](results/t4-mooncake/colab-t4-mooncake-results.zip)

Under Fairway/4, the logs record 262 head steps with a token budget labeled fully spent by running requests and 35 head steps with a younger admission while the head stayed waiting. The guard recorded 262 and 34, respectively, while the maximum per-request bypass count moved from 10, 4 and 6 to 4, 4 and 4. These are head-step counts. The archived head log has no timestamps for those steps or time in queue before becoming the head. Ingest lag is measured independently and default Fairway’s nearest-rank p99 ingest lag ranges from 0.064 to 0.749 seconds across windows. The timing data needed to measure the contribution of running-budget saturation and bypass to start delay comes from the instrumented run. [Raw pilot archive](results/t4-mooncake/colab-t4-mooncake-results.zip)

The prior CPU replay at raw offered load 1.3 used 3,872 measured requests at each of offsets 0 and 4,000. At weight 4, the guard reduced maximum bypasses from 49 and 22 to four in both windows. Long start p99 moved from 25.16 to 23.82 seconds and from 17.75 to 17.65 seconds. Short median TTFT moved from 0.96 to 1.09 seconds and stayed near 0.81 seconds in the second window. These times use fixed simulated step duration and an LRU prefix-cache abstraction. [CPU replay summary](results/weight-sweep/cpu-summary.csv)

## Paired T4 protocol

Two disjoint windows start at offsets 4,000 and 12,000 of the timestamp-sorted Mooncake trace. Each policy sees eight identical warmup requests and 48 identical measured requests per window. The five policies are FCFS, k-LPM 8, Fairway/4, Fairway/6 and Guard/4. The runner uses trace-time scales 1.0 and 0.5, pairing policies within each window, scale and repeat. It reverses case order for the second repeat and resets the cache for each case. The plan has eight blocks and 40 cases, with 96 distinct measured trace requests and 1,920 planned policy-run observations. A scale of 0.5 halves the offered arrival intervals. The absolute offered token rates alone do not establish T4 load because actual computation depends on reuse and the duration of native engine steps. [Locked protocol](fairway_paired_config.json)

| Offset | Measured n | Long / short n | Clipped n | Distinct arrival timestamps | Arrival span at scale 1.0 (s) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4,000 | 48 | 13 / 35 | 2 | 4 | 9.000 |
| 12,000 | 48 | 6 / 42 | 1 | 3 | 6.001 |

Window counts come from the pinned trace, after the replay’s prompt scaling and cap. Both windows are disjoint from the archived GPU windows. Offset 4,000 overlaps the historical CPU replay’s trace slice. The two windows represent a small sample of burst sequences. Two repeats give an observed run-to-run range for each comparison. Request IDs recur across scales, policies and repeats, so repeated policy-run observations do not increase the number of distinct workload requests. A two-repeat range is descriptive and the long-cohort p99 is again the maximum. The primary cohort stays fixed by full prompt length. Heavy-at-admission and cache-hit subsets are secondary because a policy can change membership by changing which prefixes it encounters. [Pinned Mooncake tool and agent trace](https://github.com/kvcache-ai/Mooncake/blob/3cca71daccf2a7afb8fe3f0295358f70e3a69fdb/FAST25-release/traces/toolagent_trace.jsonl)

The replay measures first dispatch and first-token latency from intended arrival. It partitions wait to first dispatch into ingress lag, time behind an older queued request, time at the head with a step’s entire token budget assigned to running work, time at the head during younger admissions, and remaining time. The three queue-position components use post-dispatch batch spans measured until the synchronous step returns. Scheduler decisions, host gaps and other scheduler blocks go into the remaining component. Summed request wait can count one wall-clock interval for multiple requests. The primary diagnostics are long-request maximum start delay, short median TTFT, maximum bypasses, cached-token fraction and drain rate. Same-block comparisons show paired deltas and component times for the longest waits. The guard analysis holds IDs fixed across policies and sums changes for disjoint groups of guarded, other short and other long requests. [Timing definitions](TIMING.md) · [Replay](fairway_trace_gpu.py) · [Paired analyzer](analyze_fairway.py)

The queue-residence audit also reconstructs the entire enqueue-to-first-head interval by replaying the queue snapshots. It assigns known pre-head host gaps to pre-head residence and reconciles the remaining host and scheduler time. The measured bypass and running-budget batch spans are identical in both views. In the all-head comparison, each scheduler step contributes its measured batch time once when its oldest request stayed queued. [Queue-residence audit](audit_fairway_wait.py)

## Paired T4 results

All eight blocks completed on a Tesla T4 with Qwen2.5-1.5B-Instruct, vLLM 0.16.0 and CUDA 12.8. The 40 cases cover 96 distinct measured requests and 1,920 policy-run observations. Each comparison uses matched request IDs, targets and runtime. [Per-case and repeat analysis](results/t4-paired/paired-analysis.md)

Default Fairway recorded 700 head-wait steps where running requests consumed the entire token budget, totaling 398.268 seconds. It recorded 66 bypass steps totaling 17.000 seconds. These were all 766 observed batches in which the oldest request at the scheduling decision remained queued, for a denominator of 415.268 seconds. Bypass made up 8.6% of those steps and 4.1% of their time. Age is ordered by offered timestamp and then trace ID. In 24 bypass steps totaling 5.800 seconds, all younger admissions had the same offered timestamp as the bypassed head. The other 42 steps included a strictly later arrival. [Head-step results](results/t4-paired/paired-analysis.md) · [Order and arrival-tie audit](results/t4-paired/ordering-check.csv)

Across 76 long-request observations under default Fairway, total start delay was 2,362.486 request-seconds. The queue-residence audit assigned 1,915.782 seconds (81.1%) to time before the request reached the head, 387.627 seconds (16.4%) to head wait during full running-budget steps and 17.000 seconds (0.72%) to head bypass. Ingest and other head time contributed 14.958 and 27.120 seconds. At offset 4,000, the slowest long request spent 96% of its delay behind an older queued request. At offset 12,000, the slowest long request spent 60–69% in full running-budget batches at the head. Neither request was bypassed. [Audited queue residence](results/t4-paired/queue-residence.csv)

![Default Fairway waiting-time breakdown by window, arrival rate and repeat.](results/t4-paired/wait-components.png)

| Offset | Scale | Fairway/4 long n per repeat | Long max start range (s) | Short median TTFT range (s) | Hit median TTFT range (s) | Long total wait across repeats (request-s) | Pre-head | Running budget | Bypass |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4,000 | 1.0 | 13 | 77.001–77.060 | 2.310–2.315 | 3.103–3.129 | 1,058.603 | 83.80% | 14.03% | 0.54% |
| 4,000 | 0.5 | 13 | 79.891–79.912 | 4.490–4.497 | 5.337–5.344 | 1,100.730 | 84.64% | 13.29% | 0.48% |
| 12,000 | 1.0 | 6 | 23.640–23.684 | 1.815–1.819 | 2.149–2.150 | 91.163 | 40.94% | 51.13% | 3.15% |
| 12,000 | 0.5 | 6 | 26.535–26.698 | 2.940–2.950 | 2.976–2.992 | 111.990 | 53.33% | 41.23% | 2.85% |

Fairway/4 reached a maximum of four head bypasses in every block. Between two and four requests per block were bypassed at least once. In the subset that reached four bypasses, three distinct long requests contribute 12 repeated observations. Bypass made up 12.8% of their summed start wait, with per-block shares of 8.5–17.5%. The guard granted zero reservations across 384 guard observations and reproduced the recorded default admission order, per-step assignments and head outcomes in all eight matched blocks. Differences between their recorded latencies measure timing variation for the same observed scheduling decisions. Guard minus default ranged from −0.119 to +0.186 seconds for the long maximum, −0.026 to +0.034 seconds for short median TTFT and −0.027 to +0.054 seconds for hit median TTFT. The archived and retrospective windows cover the reservation mechanism when it acts. [Audit and bypass counts](results/t4-paired/queue-residence.csv) · [Paired and repeat deltas](results/t4-paired/paired-analysis.md) · [Order audit](results/t4-paired/ordering-check.csv)

| Challenger vs. Fairway/4 | Long max start Δ, median [range] (s) | Short median TTFT Δ, median [range] (s) | Hit median TTFT Δ, median [range] (s) | Max bypasses across cases |
| :--- | ---: | ---: | ---: | ---: |
| FCFS | −0.340 [−2.941, +0.459] | +5.688 [+0.913, +10.732] | +13.412 [+1.175, +27.323] | 0 |
| k-LPM 8 | −0.203 [−0.465, +0.264] | −0.340 [−1.250, +0.585] | −0.184 [−1.018, +2.792] | 1–2 |
| Fairway/6 | −0.287 [−0.672, +0.010] | +0.007 [−0.008, +0.285] | +0.007 [−0.002, +0.494] | 1–4 |
| Guard/4 | −0.025 [−0.119, +0.186] | +0.013 [−0.026, +0.034] | +0.010 [−0.027, +0.054] | 4 |

The table summarizes eight matched deltas per challenger. Fairway/6 reduced maximum bypasses from four to one or two in both repeats at offset 12,000, and matched four at offset 4,000. At offset 12,000 the long maximum fell by 0.455–0.672 seconds, with small or higher short medians depending on the scale. k-LPM 8 had faster short medians in all four offset-12,000 blocks and slower short medians in all four offset-4,000 blocks. Every case had 48 of 48 cache-hit requests. The same 13 or 6 requests per case met the uncached-work cutoff, and cached-token fractions stayed at 26.41% and 47.24% across policies at the two offsets. Drain rates were about 0.48–0.50 and 1.50–1.52 requests per second, respectively, and used the full offered arrival and drain span. [Per-case cohort counts and deltas](results/t4-paired/paired-analysis.md)

## Retrospective measurement of the archived windows

After the primary protocol began, we added a paired rerun of the three original windows at their original arrival rate. It used the new timing instrumentation and compared Fairway/4 with Guard/4. All six planned blocks completed, covering 12 cases, 144 distinct measured requests and 576 policy-run observations. The second repeat at offset 0 used a fresh Tesla T4 allocation with the same recorded environment profile. Each pair ran on the same allocation. [Retrospective configuration](fairway_pilot_timing_config.json) · [Retrospective analysis](results/t4-pilot-timing/paired-analysis.md) · [Retrospective order audit](results/t4-pilot-timing/ordering-check.csv)

Each default repeat reproduced the archived counts of 262 full-running-budget steps and 35 bypass steps. In repeat 1, those steps lasted 128.724 and 10.277 seconds, respectively, out of 139.001 batch seconds while the head stayed queued. Across both repeats, 524 full-running-budget steps took 257.696 seconds and 70 bypass steps took 20.569 seconds. The latter is 7.4% of the 278.265 elapsed batch seconds at the head. At the request level, the 66 long observations had 1,610.600 cumulative seconds to first dispatch. Bypass accounted for 18.570 request-seconds (1.15%), full running budget for 238.563 (14.8%) and exact pre-head residence for 1,324.334 (82.2%). [Retrospective head counts and durations](results/t4-pilot-timing/paired-analysis.md) · [Audited queue residence](results/t4-pilot-timing/queue-residence.csv)

The guard activated four times on two distinct IDs. At offset 0, the target spent about 21% of its default start delay in bypass batches and 67% under full running budget in both repeats. At offset 16,000, the target spent 15.3% in bypass in each repeat and roughly 64% behind an older queued request. In the four active pairs combined, the targets waited 42.993 seconds under default Fairway, including 8.061 seconds in all bypass batches and 3.179 seconds in bypass batches after their fourth bypass. The guard advanced the targets by 12.474 seconds in total. Its changes to later scheduling can affect more time than the elapsed spans of the skipped bypass steps. [Target-level comparisons](results/t4-pilot-timing/paired-analysis.md) · [Audited queue residence](results/t4-pilot-timing/queue-residence.csv)

| Offset | Repeat | Guard target | Default start wait (s) | Default bypass share | Earlier target dispatch (s) | Other short n / net TTFT Δ (request-s) | Other long n / net TTFT Δ (request-s) |
| ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| 0 | 1 | `trace_00010` | 12.926 | 21.0% | 4.833 | 33 / +64.997 | 14 / +8.958 |
| 0 | 2 | `trace_00010` | 13.056 | 21.0% | 5.410 | 33 / +32.754 | 14 / −21.372 |
| 16,000 | 1 | `trace_16028` | 8.507 | 15.3% | 1.117 | 44 / +66.771 | 3 / +0.224 |
| 16,000 | 2 | `trace_16028` | 8.504 | 15.3% | 1.114 | 44 / +66.729 | 3 / −0.340 |

In the active blocks, other short requests accumulated +231.252 seconds of TTFT and other long requests accumulated −12.531 seconds. The targets’ own TTFT fell by 12.565 seconds in total. The groups are disjoint within a block and totals sum matched request differences. If the objective weights only earlier first dispatch for a guard target against aggregate TTFT for other short requests, the observed break-even assigns one second saved at a target the same value as 18.5 seconds of other-short TTFT. It ranged from 6.1 to 13.4 across the repeats at offset 0 and from 59.8 to 59.9 at offset 16,000. This comparison mixes two latency endpoints and depends on the relative value assigned to them. At offset 8,000, neither repeat activated the guard and both policies had the same recorded admission and head outcomes. Across all six pairs, guard minus default long maximum ranged from −3.144 to +0.156 seconds. At offset 0, the guard lowered the maximum in the second repeat and slightly raised it in the first. [Matched and repeated comparisons](results/t4-pilot-timing/paired-analysis.md) · [Retrospective order audit](results/t4-pilot-timing/ordering-check.csv)

## When earlier overtakes continue to occupy the GPU

A request admitted ahead of the head can still be running in a later batch. To test this possibility after the paired runs, we reconstructed the set of active requests from their first-dispatch and first-token timestamps. This reconstruction relies on synchronous, single-output-token execution with no preemption. We checked its size against vLLM's running-slot counter at every recorded decision. For every later-ranked active request in a saturated batch, we checked that the focal head was already waiting when that active request was first admitted. A batch with active requests from both sides of the age order would remain mixed. [Displacement analysis](analyze_displacement.py)

| Default Fairway, eight primary blocks | Head-wait batches | Batch seconds |
| :--- | ---: | ---: |
| A later-ranked request was newly admitted while the head stayed queued | 66 | 17.000 |
| Running work filled the budget, and every active request had previously passed this head | 56 | 11.786 |
| Running work filled the budget, and every active request ranked ahead of this head | 644 | 386.482 |
| Total | 766 | 415.268 |

Together, direct bypass and continued service of requests that had passed the head occupied **28.786 seconds, or 6.93% of blocked-head batch time**. They accounted for 1.22% of summed long-request wait. Of the 56 continuing-work batches, 52 served strictly later arrivals and four served requests tied on timestamp. No primary Fairway/4 bypass batch ended with unused token budget. The FCFS control had zero direct bypasses and zero full-budget steps occupied by later-ranked work. [Batch classifications](results/t4-paired/running-work-by-age.csv)

The same calculation is more informative for a targeted request. In the first retrospective repeat, `trace_00010` waited 12.926 seconds under default Fairway. Direct bypass occupied 2.719 seconds and continued service of earlier overtakers occupied another 3.685 seconds, together 49.5% of its wait. The reservation advanced dispatch by 4.833 seconds. For `trace_16028`, the corresponding times were 1.306 and 0.845 seconds out of 8.507 seconds (25.3%), and dispatch advanced by 1.117 seconds. These cases illustrate how a small first chunk can advance a request through subsequent running-priority batches. [Request-level exposures](results/t4-pilot-timing/head-exposure-by-request.csv) · [Matched reservation effects](results/t4-pilot-timing/paired-analysis.md)

These are observed uses of capacity. Determining how much work the head could have received at an earlier decision also requires its KV feasibility, the budget after existing commitments, and the subsequent cache and running histories. The paired FCFS runs give one measured whole-policy reference. Across the 76 matched long observations, the median same-request Fairway-minus-FCFS difference was +0.795 seconds to first dispatch. Across the 308 short observations, the median TTFT difference was −3.862 seconds. These medians cover 19 distinct long and 77 distinct short requests reused across rates and repeats. Changing an entire policy does not isolate an individual admission. [Matched FCFS trajectories](results/t4-paired/fcfs-matched-requests.csv)

## Research direction

Keep the empirical contribution and extend its measurement of admission history. Persistent service accounting already appears in VTC and DLPM, Fairway discusses carrying its lane charges between steps, and FairInference uses a shadow reference for per-tenant token latency. The evidence here supports a narrower next experiment. At each disputed admission, record the oldest request’s feasible first chunk under the same live KV state, slot availability and residual budget. On held-out bursts with both cold requests and hits, compare a policy that charges only that opportunity cost with the four-bypass guard and native vLLM cache-aware admission. A useful result would reproduce earlier starts at a specified short-request TTFT cost and hold under cache pressure. The current batches measure occupancy. They provide neither a causal per-step debit nor a general starvation bound. [Verified related work and implementation references](RELATED_WORK.md) · [Current native vLLM scheduler](https://github.com/vllm-project/vllm/blob/v0.34.0/vllm/v1/core/sched/scheduler.py#L2790)

## Reproduce the runs

Run the main experiment with the paired notebook on a Tesla T4 in Colab or the primary CLI on a T4 system with the pinned dependencies. The retrospective rerun has its own notebook and CLI. The runner validates inputs and the GPU environment and saves one ZIP per completed block. The README describes installation, file layout and resuming from exports. [Paired Colab notebook](Fairway_Paired_T4.ipynb) · [Retrospective Colab notebook](Fairway_Pilot_Timing_T4.ipynb) · [Setup and resume instructions](README.md)

```sh
python fairway_paired_gpu.py --out results/t4-paired-run
python fairway_pilot_timing_gpu.py --out results/t4-pilot-timing-run
```

The archive analyzer checks payload fingerprints for instrumented runs, matches request IDs across policies and reports missing cases. Run it once per experiment. The queue audit computes full pre-head residence from the instrumented exports, and the figure uses the audited request CSV. The original archive supports counts and paired request metrics. [Archive analyzer](analyze_fairway.py) · [Queue audit](audit_fairway_wait.py) · [Plot script](plot_fairway_wait.py)

```sh
python analyze_fairway.py results/t4-mooncake/colab-t4-mooncake-results.zip
python analyze_fairway.py results/t4-paired/fairway-paired-block-*.zip
python analyze_fairway.py results/t4-pilot-timing/fairway-pilot-timing-block-*.zip
python audit_fairway_wait.py results/t4-paired/fairway-paired-block-*.zip --out queue-residence.csv
python plot_fairway_wait.py queue-residence.csv wait-components.png
```

## Limitations and interpretation

The findings describe queue behavior in these trace windows on one GPU. They depend on the relative size of the waiting prompts, spare token budget and the burst’s cache reuse. Measured time during bypass is exposure to a scheduling outcome. The reservation can change which work runs on later steps, so a request’s change in first dispatch comes from the paired comparison. The archived start-delay timing used the beginning of the engine step that admitted a request. The instrumented measurements use the native scheduler return within that step. [Timing definitions](TIMING.md)

The paper’s evaluation uses Llama-3.1-8B on an NVIDIA RTX A6000, a 2,048-token step budget, calibrated load, a GPU-profiled patience estimate, a configured KV capacity relative to each trace, PEEK’s demand-aware eviction across policies, and engine arrivals at their intended times. It samples whole Mooncake sessions. This T4 lab uses small consecutive trace slices, native vLLM cache allocation and eviction, synchronous step-boundary ingress, a fixed 10,000-token/s patience estimate and reconstructed prefix token IDs. [Fairway preprint, §5.1 and Appendices B–C](https://arxiv.org/abs/2611.02082v1) · [Locked T4 configuration](fairway_paired_config.json)

## Attribution

Fairway is the work of Hamidreza Alikhani, Nazmul Takbir, Matin Khajavi, Rajat Bhattacharjya, Sangeetha Abdu Jyothi and Nikil Dutt. The agent workload comes from the Mooncake trace release by Ruoyu Qin et al. and the Mooncake project. The first-chunk guard is an experiment in this lab. The reproduction downloads the upstream trace at its pinned revision and verifies its SHA-256 hash. [Fairway preprint](https://arxiv.org/abs/2611.02082v1) · [Mooncake at FAST ’25](https://www.usenix.org/conference/fast25/presentation/qin) · [Mooncake trace release](https://github.com/kvcache-ai/Mooncake/tree/3cca71daccf2a7afb8fe3f0295358f70e3a69fdb/FAST25-release)
