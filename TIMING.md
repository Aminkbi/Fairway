# Waiting-time measurement

All elapsed durations use a single monotonic clock within each replay case. The origin anchors the request’s scaled trace offset. A scheduler hook records successful enqueue and samples the return from the native scheduler before the engine executes the batch. The latter is the first dispatch for each request receiving work in that batch. The return of the synchronous `engine.step()` supplies the batch end and the first-token observation for any request that produces a token.

Age order uses intended arrival followed by request ID. Another request admitted ahead of the head can share its trace timestamp and rank later by ID. Each row’s `start_ms` is the time from the intended arrival to first dispatch and equals the sum of five components.

| Component | Measured interval |
| --- | --- |
| `ingest_lag_ms` | Intended arrival to successful scheduler enqueue, including time spent waiting for a synchronous step to finish and processing the request before the queue insertion. |
| `pre_head_ms` | Time during a dispatched batch when an older request remains in the waiting queue. |
| `head_running_budget_ms` | Time during a batch when the same oldest request is still waiting and existing running requests used all token budget before the waiting queue could be considered. |
| `head_bypass_ms` | Time during a batch when the oldest request is still waiting and at least one younger request received its first chunk. |
| `other_wait_ms` | Scheduler CPU time, gaps between scheduler calls, running-slot saturation, other observed blocks, and batch time for a request that became the oldest at dispatch. That newly exposed head receives its own outcome at the next scheduler decision. |

`wait-intervals.csv` records adjacent, nonoverlapping spans with a component, reason, scheduler step, and start and end times relative to the case origin. `head-steps.csv` records the age-ordered queue at scheduler entry, new admissions, oldest remaining request, running slots and token budget, and the scheduler and engine boundaries. The replay checks interval order, reconciliation to first dispatch, and agreement between admission and head-step logs. Aggregate component totals can be compared with the corresponding aggregate `start_ms`. Component percentiles describe individual distributions and are reported separately.

The component durations are elapsed wall-clock associations with observed scheduling decisions. They include synchronous engine overhead within the measured batch. The amount of time a request would have saved under a different policy requires a paired comparison of whole request trajectories. TTFT also includes time after the first dispatch.

## Exact residence before becoming the head

The offline queue audit uses the same enqueue and first-dispatch timestamps as the live logger. Requests enter in nondecreasing age order, using the trace request ID to break equal timestamps. At each scheduler decision the audit reconstructs the waiting set from those boundaries, checks its full ordering against the native snapshot, and checks dispatch membership and the next head. For request *i*, the end of pre-head residence is the latest first dispatch among older requests, bounded below by its own enqueue and above by its own first dispatch. A request can receive its first chunk while an older request still waits. In that case all of its post-enqueue wait was before the head.

The resulting `pre_head_residence_ms` includes the short host and scheduler gaps when an older request was present. The audit independently sums head-running-budget and head-bypass batch durations, then assigns the balance of head residence to `head_other_ms`. Ingestion, full pre-head residence, running-budget exposure, bypass exposure and other head residence reconcile to each request's measured wait within 0.000001 ms. `bypass_ms_after_four` is the portion of bypass exposure in a request's fifth and subsequent bypass steps. Earlier bypass exposure is part of the history that can trigger a reservation. Neither subtotal represents a counterfactual time saving. [Queue audit](audit_fairway_wait.py)
