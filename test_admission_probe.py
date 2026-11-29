"""Exercise the feasibility probe, optionally with the pinned native scheduler source."""

import ast
from contextlib import nullcontext
from hashlib import sha256
from math import ceil
import os
from pathlib import Path
import time
from types import SimpleNamespace
import unittest

from fairway_admission_probe import ProbeExperiment, _extend_scheduler, first_allocation, kv_fingerprint
from fairway_gpu import instrument_schedule


class Queue(list):
    add_request = list.append

    def peek_request(self):
        return self[0]

    def pop_request(self):
        return self.pop(0)


class Block(SimpleNamespace):
    def __init__(self, block_id, block_hash=None, ref_cnt=0):
        super().__init__(block_id=block_id, block_hash=block_hash, ref_cnt=ref_cnt, is_null=False)


class FullAttention:
    def __init__(self):
        self.req_to_blocks = {}

    def get_num_blocks_to_allocate(self, *, request_id, num_tokens, new_computed_blocks,
                                   total_computed_tokens, **_):
        hits, = new_computed_blocks
        already_assigned = len(self.req_to_blocks.get(request_id, ()))
        return max(0, ceil(num_tokens / 16) - len(hits) - already_assigned) + sum(b.ref_cnt == 0 for b in hits)

    def get_blocks(self, request_id):
        return (self.req_to_blocks.get(request_id, ()),)


class Pool:
    def __init__(self, blocks=500, base_id=0):
        self.free = [Block(base_id + i) for i in range(blocks)]
        self.free_block_queue = SimpleNamespace(get_all_free_blocks=lambda: self.free.copy())
        self.cached_block_hash_to_block = SimpleNamespace(_cache={})

    def get_num_free_blocks(self):
        return len(self.free)


class KV:
    log_stats = False

    def __init__(self, blocks=500):
        self.block_pool = Pool(blocks)
        self.coordinator = FullAttention()
        self.coordinator.single_type_managers = (self.coordinator,)

    def get_computed_blocks(self, request):
        return SimpleNamespace(blocks=(request.hits,)), len(request.hits) * 16

    def allocate_slots(self, request, num_new_tokens, num_new_computed_tokens=0,
                       new_computed_blocks=None, **_):
        table = self.coordinator.req_to_blocks.setdefault(request.request_id, [])
        hits = [] if new_computed_blocks is None else list(new_computed_blocks.blocks[0])
        total = request.num_computed_tokens + num_new_computed_tokens + num_new_tokens
        count = ceil(total / 16) - len(table) - len(hits)
        needed = count + sum(block.ref_cnt == 0 for block in hits)
        if needed > len(self.block_pool.free):
            return None
        for block in hits:
            if block.ref_cnt == 0:
                self.block_pool.free.remove(block)
            block.ref_cnt += 1
        new = self.block_pool.free[:count]
        del self.block_pool.free[:count]
        for block in new:
            block.ref_cnt += 1
            if block.block_hash is not None:
                del self.block_pool.cached_block_hash_to_block._cache[block.block_hash]
                block.block_hash = None
        table.extend(hits + new)
        return self.get_blocks(request.request_id)

    def get_blocks(self, request_id):
        table, = self.coordinator.get_blocks(request_id)
        return SimpleNamespace(get_block_ids=lambda: ([b.block_id for b in table],))

    def get_num_common_prefix_blocks(self, _):
        return [0]


STATUS = SimpleNamespace(WAITING="waiting", RUNNING="running", PREEMPTED="preempted",
                         WAITING_FOR_REMOTE_KVS="remote", WAITING_FOR_FSM="fsm",
                         WAITING_FOR_STREAMING_REQ="streaming")


def request(request_id, tokens, arrival=0.0, hits=()):
    return SimpleNamespace(request_id=request_id, num_tokens=tokens, num_prompt_tokens=tokens,
                           num_preemptions=0, num_computed_tokens=0, arrival_time=arrival, status=STATUS.WAITING,
                           num_cached_tokens=-1, has_encoder_inputs=False, hits=hits)


class Scheduler:
    max_model_len = 10241
    max_num_scheduled_tokens = 64
    max_num_running_reqs = 16
    scheduler_config = SimpleNamespace(long_prefill_token_threshold=0, enable_chunked_prefill=True,
                                       async_scheduling=False)
    connector = ec_connector = lora_config = None
    is_encoder_decoder = need_mamba_block_aligned_split = use_eagle = log_stats = use_v2_model_runner = False
    kv_cache_config = SimpleNamespace(kv_cache_groups=(object(),))
    max_num_encoder_input_tokens = num_lookahead_tokens = 0
    policy = "fcfs"
    encoder_cache_manager = SimpleNamespace(get_freed_mm_hashes=lambda: [])

    def __init__(self, experiment, blocks=500):
        self.experiment = experiment
        self.kv_cache_manager = KV(blocks)
        self.waiting = Queue()
        self.running = []
        self.prev_step_scheduled_req_ids = set()
        self.finished_req_ids = set()

    def schedule(self):
        self._fairway_reservation = None
        self._fairway_oldest = None
        self._fairway_waiting_snapshot = sorted(self.waiting, key=lambda r: (r.arrival_time, r.request_id))
        result = self._native_schedule()
        admitted = {r.req_id for r in result.scheduled_new_reqs}
        if admitted and self._fairway_oldest not in admitted:
            self.experiment.bypasses[self._fairway_oldest] += 1
        self.experiment.step += 1
        return result

    def _native_schedule(self):
        budget = self.max_num_scheduled_tokens
        self._fairway_prepare_waiting(budget)
        admitted = []
        tokens = {}
        while self.waiting and budget and len(self.running) < self.max_num_running_reqs:
            entry = self.waiting.peek_request()
            blocks, cached = self.kv_cache_manager.get_computed_blocks(entry)
            demand = self._fairway_cap(entry.request_id, min(entry.num_tokens - cached, budget))
            if self.kv_cache_manager.allocate_slots(entry, demand, cached, blocks) is None:
                break
            self.running.append(self.waiting.pop_request())
            admitted.append(SimpleNamespace(req_id=entry.request_id, num_computed_tokens=cached))
            tokens[entry.request_id] = demand
            budget -= demand
        return SimpleNamespace(scheduled_new_reqs=admitted, num_scheduled_tokens=tokens)

    def _fairway_cap(self, request_id, demand):
        if self._fairway_reservation and request_id == self._fairway_reservation[0]:
            return min(demand, self._fairway_reservation[1])
        return demand

    def _make_cached_request_data(self, *_):
        return None

    def _update_after_schedule(self, _):
        pass


NATIVE_SCHEDULER_PATH = os.environ.get("FAIRWAY_NATIVE_SCHEDULER_SOURCE")
if NATIVE_SCHEDULER_PATH:
    source = Path(NATIVE_SCHEDULER_PATH).read_text()
    scheduler_class = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == "Scheduler")
    method = next(n for n in scheduler_class.body if isinstance(n, ast.FunctionDef) and n.name == "schedule")
    schedule_source = "".join(source.splitlines(keepends=True)[method.lineno - 1:method.end_lineno])
    if sha256(schedule_source.encode()).hexdigest() != "f04d9272afa9ff8bb2597772845c6eab78847c61ebf567b15ddc75780fef5a08":
        raise ValueError("Scheduler source does not match the pinned historical manifests")
    native = instrument_schedule(schedule_source)
    namespace = dict(SchedulerOutput=SimpleNamespace, create_request_queue=lambda _: Queue(),
                     record_function_or_nullcontext=lambda _: nullcontext(), RequestStatus=STATUS,
                     NewRequestData=SimpleNamespace(from_request=lambda req, *_: SimpleNamespace(
                         req_id=req.request_id, num_computed_tokens=req.num_computed_tokens)),
                     time=time)
    exec(compile(native, NATIVE_SCHEDULER_PATH, "exec"), namespace)
    Scheduler._native_schedule = namespace["schedule"]


class AdmissionProbeTests(unittest.TestCase):
    def fixture(self, *, blocks=500, probe=True, tokens=64, policy="fairway"):
        experiment = ProbeExperiment()
        experiment.record_admission_probe = probe
        experiment.reserve_tokens = 16
        experiment.decision_clock = lambda _: 0.0
        experiment.begin(policy, 4)
        scheduler = _extend_scheduler(Scheduler, experiment, FullAttention, STATUS.WAITING)(experiment, blocks)
        pool = scheduler.kv_cache_manager.block_pool
        warm_block = pool.free[0]
        warm_block.block_hash = b"warm"
        pool.cached_block_hash_to_block._cache[warm_block.block_hash] = warm_block
        scheduler.waiting.extend((request("a", 1024), request("b", tokens + 16, hits=(warm_block,)),
                                  request("c", 96, 1.0)))
        return experiment, scheduler

    def test_observation_preserves_native_order_and_chunks(self):
        off, scheduler_off = self.fixture(probe=False)
        on, scheduler_on = self.fixture()
        scheduler_off.schedule()
        scheduler_on.schedule()
        self.assertEqual(on.scheduler_trace[0]["allocations"], off.scheduler_trace[0]["allocations"])
        self.assertEqual(on.scheduler_trace[0]["admitted"], off.scheduler_trace[0]["admitted"])
        row = on.admission_decisions[0]
        self.assertEqual(row["expected_first"], ["b", 64, 16])
        self.assertTrue(row["validated_first_allocation"])
        self.assertTrue(row["validated_bypass_prediction"])
        self.assertTrue(row["admitted"][0]["same_arrival_as_head"])
        self.assertTrue(row["predicted_bypass"])
        self.assertFalse(row["feasibility_would_act"])

    def test_last_slot_and_unknown_bypass(self):
        full, scheduler = self.fixture(tokens=32)
        scheduler.max_num_running_reqs = 1
        scheduler.schedule()
        self.assertTrue(full.admission_decisions[0]["predicted_bypass"])
        unresolved, scheduler = self.fixture(tokens=32)
        scheduler.schedule()
        self.assertIsNone(unresolved.admission_decisions[0]["predicted_bypass"])

    def test_capped_head_fits_when_native_uncapped_head_cannot(self):
        experiment, scheduler = self.fixture(blocks=3, tokens=8)
        experiment.decision_hook = lambda decision: decision["step"] == 0
        scheduler.schedule()
        row = experiment.admission_decisions[0]
        self.assertEqual(row["head_positive_tokens"], 48)
        self.assertEqual(row["head_native_tokens"], 64)
        self.assertFalse(row["head_native_feasible"])
        self.assertEqual(row["reservation"], ["a", 16])

    def test_old_guard_and_feasibility_reservation_are_distinct(self):
        first, scheduler = self.fixture(policy="fairway-feasible")
        first.bypasses["a"] = 1
        scheduler.schedule()
        self.assertEqual(first.admission_decisions[0]["reservation"], ["a", 16])
        self.assertFalse(first.admission_decisions[0]["guard_would_act"])
        legacy, scheduler = self.fixture(policy="fairway-guard")
        legacy.bypasses["a"] = 4
        scheduler.schedule()
        self.assertEqual(legacy.admission_decisions[0]["reservation"], ["a", 16])
        self.assertTrue(legacy.admission_decisions[0]["guard_would_act"])

    def test_capacity_accounts_for_reclaimable_prefix_hits_and_chunking(self):
        _, scheduler = self.fixture(blocks=4)
        block = scheduler.kv_cache_manager.block_pool.free[0]
        probe = request("d", 1024, hits=(block,))
        blocks, cached = scheduler.kv_cache_manager.get_computed_blocks(probe)
        self.assertEqual(first_allocation(scheduler, probe, cached, blocks, 64, 1, 4), (64, 5, "kv_blocks"))
        self.assertEqual(first_allocation(scheduler, probe, cached, blocks, 64, 0, 4),
                         (0, None, "running_used_slots"))
        self.assertEqual(first_allocation(scheduler, probe, cached, blocks, 0, 1, 4),
                         (0, None, "running_used_budget"))
        scheduler.scheduler_config = SimpleNamespace(long_prefill_token_threshold=0, enable_chunked_prefill=False)
        self.assertEqual(first_allocation(scheduler, probe, cached, blocks, 64, 1, 4, cap=16),
                         (0, None, "chunked_prefill_disabled"))
        scheduler.scheduler_config.long_prefill_token_threshold = 16
        self.assertEqual(first_allocation(scheduler, probe, cached, blocks, 64, 1, 4), (16, 2, "feasible"))

    def test_cache_fingerprint_ignores_physical_ids_and_retains_eviction_order(self):
        managers = [KV(6), KV(6)]
        for manager, base in zip(managers, (0, 100), strict=True):
            manager.block_pool = Pool(6, base)
            block = manager.block_pool.free[0]
            block.block_hash = b"prefix"
            manager.block_pool.cached_block_hash_to_block._cache[block.block_hash] = block
        stable = str
        first = kv_fingerprint(managers[0], (), stable)
        self.assertEqual(first, kv_fingerprint(managers[1], (), stable))
        managers[1].block_pool.free.reverse()
        self.assertNotEqual(first, kv_fingerprint(managers[1], (), stable))


if __name__ == "__main__":
    unittest.main()
