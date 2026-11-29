"""Read-only waiting-stage feasibility for the pinned vLLM trace replay."""

from __future__ import annotations

from hashlib import sha256
import json
from time import time

from fairway_gpu import GUARD_AFTER, Experiment, make_scheduler
from fairway_lab import Admission, admission_order, reserve_first_chunk


class ProbeExperiment(Experiment):
    def __init__(self):
        super().__init__()
        self.record_waiting = True
        self.record_admission_probe = False
        self.admission_decisions: list[dict] = []
        self.scheduler_trace: list[dict] = []
        self.decision_hook = None
        self.decision_clock = None
        self.stable_id = lambda request_id: request_id

    def begin(self, policy: str, weight: int) -> None:
        super().begin(policy, weight)
        self.admission_decisions.clear()
        self.scheduler_trace.clear()


def kv_fingerprint(manager, running, stable_id):
    """Hash allocator metadata in eviction order, independent of physical IDs."""
    pool = manager.block_pool
    block_roles = {}
    free_hashes = []
    for index, block in enumerate(pool.free_block_queue.get_all_free_blocks()):
        if block.block_hash is not None:
            block_roles[block.block_id] = ("free", index)
            free_hashes.append((index, block.block_hash.hex()))

    running_tables = []
    for request in running:
        table, = manager.coordinator.get_blocks(request.request_id)
        block_refs = []
        for block in table:
            if block.is_null:
                block_refs.append(None)
                continue
            role = block_roles.setdefault(block.block_id, ("active", len(block_roles)))
            block_refs.append((role, block.ref_cnt, None if block.block_hash is None else block.block_hash.hex()))
        running_tables.append((stable_id(request.request_id), request.num_computed_tokens,
                               request.num_tokens, block_refs))

    # Duplicate prefix blocks can carry the same hash. vLLM uses the first
    # member of that hash's ordered map, so the index order also matters.
    lookup = []
    for key, blocks in sorted(pool.cached_block_hash_to_block._cache.items()):
        if isinstance(blocks, dict):
            ids = blocks
        else:
            ids = (blocks.block_id,)
        lookup.append((key.hex(), [block_roles[block_id] for block_id in ids]))
    payload = (pool.get_num_free_blocks(), free_hashes, running_tables, lookup)
    return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def first_allocation(scheduler, request, cached, blocks, budget, free_slots, free_blocks, cap=None):
    """Evaluate vLLM's first waiting allocation for supported new text requests."""
    configured_limit = scheduler.scheduler_config.long_prefill_token_threshold
    if budget == 0:
        return 0, None, "running_used_budget"
    if free_slots == 0:
        return 0, None, "running_used_slots"
    if request.num_tokens > scheduler.max_model_len:
        return 0, None, "model_length"
    demand = request.num_tokens - cached
    if configured_limit > 0:
        demand = min(demand, configured_limit)
    if not scheduler.scheduler_config.enable_chunked_prefill and demand > budget:
        return 0, None, "chunked_prefill_disabled"
    demand = min(demand, budget)
    if cap is not None:
        demand = min(demand, cap)
    if demand <= 0:
        return 0, None, "no_positive_work"

    # This is the native allocator's read-only capacity check. A cached block
    # with refcount zero consumes free capacity when the request pins it.
    # Full attention never frees skipped blocks before this check.
    total = cached + demand
    needed = scheduler.kv_cache_manager.coordinator.get_num_blocks_to_allocate(
        request_id=request.request_id, num_tokens=min(total, scheduler.max_model_len),
        new_computed_blocks=blocks.blocks, num_encoder_tokens=0,
        total_computed_tokens=cached, num_tokens_main_model=total,
    )
    return demand, needed, "feasible" if needed <= free_blocks else "kv_blocks"


def max_positive_chunk(scheduler, request, cached, blocks, budget, free_slots, free_blocks, native):
    """Largest positive cap that fits, even when the ordinary allocation fails."""
    demand, _, reason = native
    if reason != "kv_blocks":
        return demand if reason == "feasible" else 0

    low, high = 0, demand - 1
    while low < high:
        mid = (low + high + 1) // 2
        _, _, reason = first_allocation(scheduler, request, cached, blocks, budget, free_slots,
                                        free_blocks, cap=mid)
        if reason == "feasible":
            low = mid
        else:
            high = mid - 1
    return low


def make_probe_scheduler(experiment: ProbeExperiment):
    from vllm.v1.core.single_type_kv_cache_manager import FullAttentionManager
    from vllm.v1.request import RequestStatus

    return _extend_scheduler(make_scheduler(experiment), experiment, FullAttentionManager, RequestStatus.WAITING)


def _extend_scheduler(base_scheduler, experiment, attention_type, waiting_status):
    class AdmissionProbeScheduler(base_scheduler):
        def _fairway_prepare_waiting(self, budget: int) -> None:
            if not experiment.collecting:
                return
            requests = self._fairway_waiting_snapshot
            slots = self.max_num_running_reqs - len(self.running)
            self._fairway_budget = budget
            self._fairway_running_slots = len(self.running)
            decision = self._probe_decision
            decision.update(residual_tokens=budget, free_slots=slots,
                            waiting_ids=[experiment.stable_id(r.request_id) for r in requests],
                            running_ids=[experiment.stable_id(r.request_id) for r in self.running])
            if not requests:
                return
            decision["head_id"] = decision["waiting_ids"][0]

            probe = experiment.record_admission_probe
            if probe:
                self._validate_probe_scope(requests)
            if not probe and (budget == 0 or slots == 0):
                return

            prefix = {}
            candidates = []
            scored_requests = requests if budget and slots else requests[:1]
            for request in scored_requests:
                if request.num_computed_tokens or request.num_preemptions:
                    raise RuntimeError("The controlled experiment unexpectedly resumed a preempted request")
                blocks, cached = self.kv_cache_manager.get_computed_blocks(request)
                prefix[request.request_id] = (cached, blocks)
                candidates.append(Admission(
                    request.request_id, request.arrival_time, cached,
                    max(1, request.num_prompt_tokens - cached),
                    max(1, 3 * request.num_prompt_tokens / 10_000),
                ))

            oldest = candidates[0]
            if budget and slots:
                self._fairway_oldest = oldest.request_id
                clock = experiment.decision_clock
                now = time() if clock is None else clock(experiment.step)
                policy = "fairway" if experiment.policy == "fairway-feasible" else experiment.policy
                order = admission_order(candidates, policy, now, experiment.admission_count, experiment.weight)
            else:
                order = []
            decision["default_order"] = [experiment.stable_id(r.request_id) for r in order]

            prior_bypasses = experiment.bypasses[oldest.request_id]
            oversize = bool(budget and slots and oldest.work >= experiment.weight * budget)
            guard_order, guard_cap = order, 0
            if oversize and prior_bypasses >= GUARD_AFTER:
                guard_order, guard_cap = reserve_first_chunk(order, oldest, budget, experiment.reserve_tokens)
            by_id = {request.request_id: request for request in scored_requests}
            if probe:
                self._observe_feasibility(decision, by_id, prefix, oldest, order, prior_bypasses, oversize, guard_cap)
            if not order:
                return

            if experiment.policy == "fairway-guard" and guard_cap:
                order = guard_order
                self._fairway_reservation = (oldest.request_id, guard_cap)
            if experiment.policy == "fairway-feasible" and decision.get("feasibility_would_act"):
                self._fairway_reservation = (oldest.request_id, decision["reserve_tokens"])
                order = [oldest, *(r for r in order if r != oldest)]
            if experiment.decision_hook is not None and experiment.decision_hook(decision):
                if not decision.get("reserve_feasible"):
                    raise RuntimeError("Counterfactual requested an infeasible capped head allocation")
                self._fairway_reservation = (oldest.request_id, decision["reserve_tokens"])
                order = [oldest, *(r for r in order if r != oldest)]

            self.waiting.clear()
            for candidate in order:
                self.waiting.add_request(by_id[candidate.request_id])

        def _validate_probe_scope(self, requests) -> None:
            manager = self.kv_cache_manager
            managers = manager.coordinator.single_type_managers
            if (len(managers) != 1 or type(managers[0]) is not attention_type or manager.log_stats
                    or self.connector is not None or self.ec_connector is not None or self.lora_config
                    or self.is_encoder_decoder or self.need_mamba_block_aligned_split
                    or self.scheduler_config.async_scheduling or self.use_eagle):
                raise RuntimeError("Admission probe requires the pinned synchronous full-attention text engine")
            if any(r.status != waiting_status or r.has_encoder_inputs for r in requests):
                raise RuntimeError("Admission probe requires new text requests in the native WAITING state")

        def _observe_feasibility(self, decision, by_id, prefix, oldest, order, prior_bypasses, oversize, guard_cap):
            budget, slots = decision["residual_tokens"], decision["free_slots"]
            free_blocks = self.kv_cache_manager.block_pool.get_num_free_blocks()
            request = by_id[oldest.request_id]
            cached, blocks = prefix[oldest.request_id]
            native = first_allocation(self, request, cached, blocks, budget, slots, free_blocks)
            max_chunk = max_positive_chunk(self, request, cached, blocks, budget, slots, free_blocks, native)
            reserve, reserve_blocks, reserve_reason = first_allocation(
                self, request, cached, blocks, budget, slots, free_blocks, cap=experiment.reserve_tokens,
            )
            first = None
            bypass = False
            if order:
                next_id = order[0].request_id
                next_cached, next_blocks = prefix[next_id]
                tokens, _, reason = first_allocation(self, by_id[next_id], next_cached, next_blocks,
                                                     budget, slots, free_blocks)
                if reason == "feasible":
                    first = [experiment.stable_id(next_id), tokens, next_cached]
                    if next_id != oldest.request_id:
                        bypass = True if tokens == budget or slots == 1 else None
            decision.update(
                free_kv_blocks=free_blocks, head_prompt_tokens=request.num_prompt_tokens,
                head_cached_tokens=cached, head_uncached_tokens=oldest.work,
                prior_bypasses=prior_bypasses, oversize=oversize,
                head_native_tokens=native[0], head_required_kv_blocks=native[1],
                head_native_reason=native[2], head_native_feasible=native[2] == "feasible",
                head_positive_tokens=max_chunk, reserve_tokens=reserve, reserve_required_kv_blocks=reserve_blocks,
                reserve_reason=reserve_reason, reserve_feasible=reserve_reason == "feasible",
                expected_first=first, predicted_bypass=bypass, guard_would_act=bool(guard_cap),
                feasibility_would_act=bool(bypass and oversize and prior_bypasses >= 1
                                           and reserve_reason == "feasible"),
                cache_sha256=kv_fingerprint(self.kv_cache_manager, self.running, experiment.stable_id),
            )

        def schedule(self):
            if not experiment.collecting:
                return super().schedule()
            stable = experiment.stable_id
            decision = dict(step=experiment.step, waiting_ids=[], head_id=None, running_ids=[],
                            default_order=[], residual_tokens=None, free_slots=None)
            self._probe_decision = decision
            result = super().schedule()
            waiting = self._fairway_waiting_snapshot
            head = waiting[0] if waiting else None
            admitted = []
            waiting_arrivals = {r.request_id: r.arrival_time for r in waiting}
            for r in result.scheduled_new_reqs:
                tied = waiting_arrivals[r.req_id] == head.arrival_time
                admitted.append(dict(id=stable(r.req_id), tokens=result.num_scheduled_tokens[r.req_id],
                                     cached_tokens=r.num_computed_tokens, same_arrival_as_head=tied,
                                     later_than_head=r.req_id != head.request_id))
            reserved_id, requested = self._fairway_reservation or (None, 0)
            decision.update(admitted=admitted,
                            allocations=[[stable(rid), tokens] for rid, tokens in result.num_scheduled_tokens.items()],
                            bypassed=bool(head and admitted and all(r["later_than_head"] for r in admitted)),
                            reservation_requested=[stable(reserved_id), requested] if reserved_id else None,
                            reservation=[stable(reserved_id), result.num_scheduled_tokens[reserved_id]]
                            if reserved_id in result.num_scheduled_tokens else None)
            if head and experiment.record_admission_probe:
                self._validate_admission(decision)
                experiment.admission_decisions.append(decision)
            experiment.scheduler_trace.append(decision)
            return result

        def _validate_admission(self, decision) -> None:
            if decision["reservation_requested"]:
                if experiment.policy != "fairway-guard":
                    expected = [decision["head_id"], decision["reserve_tokens"]]
                    if decision["reservation"] != expected:
                        raise RuntimeError("Native engine did not grant the certified head-first reservation")
                return
            admitted = decision["admitted"]
            actual = ([admitted[0]["id"], admitted[0]["tokens"], admitted[0]["cached_tokens"]]
                      if admitted else None)
            if actual != decision["expected_first"]:
                raise RuntimeError("vLLM first allocation disagrees with the read-only probe")
            expected = decision["predicted_bypass"]
            if expected is not None and expected != decision["bypassed"]:
                raise RuntimeError("vLLM waiting allocation disagrees with the certified bypass preview")
            decision["validated_first_allocation"] = True
            decision["validated_bypass_prediction"] = expected is not None

    return AdmissionProbeScheduler
