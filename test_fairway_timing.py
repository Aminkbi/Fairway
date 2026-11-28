"""CPU checks for the timestamped replay's wait attribution."""

import math
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from fairway_gpu import Experiment, WaitingStep
from fairway_trace_gpu import Request, WAIT_COMPONENTS, replay, request_wait_intervals, summarize


def waiting_step(number, start, dispatch, end, waiting, admitted, event):
    budget = 0 if event == "running_used_budget" else 64
    running = 16 if event == "running_used_slots" else 1
    return WaitingStep(number, start, dispatch, waiting, admitted, event, budget, 64, running, 16,
                       64 if not budget or admitted else 0, end)


class WaitTimingTests(unittest.TestCase):
    def test_partitions_elapsed_time_by_head_status_and_outcome(self):
        steps = [
            waiting_step(0, 1, 2, 5, ("a", "b", "c"), ("c",), "bypassed"),
            waiting_step(1, 6, 7, 12, ("a", "b"), (), "running_used_budget"),
            waiting_step(2, 13, 14, 16, ("a", "b"), ("a",), "started"),
            waiting_step(3, 17, 18, 25, ("b",), (), "running_used_slots"),
            waiting_step(4, 26, 27, 28, ("b",), ("b",), "started"),
        ]
        oldest, oldest_intervals = request_wait_intervals("a", 0, 0.5, 14, steps[:3], "a", 0)
        newer, newer_intervals = request_wait_intervals("b", 0.25, 0.75, 27, steps, "b", 0)
        self.assertEqual(oldest, dict(zip(WAIT_COMPONENTS, (500, 0, 5000, 3000, 5500))))
        self.assertEqual(newer, dict(zip(WAIT_COMPONENTS, (500, 8000, 0, 0, 18250))))
        self.assertIn("became_head_at_dispatch", {row["reason"] for row in newer_intervals})
        self.assertIn("running_used_slots", {row["reason"] for row in newer_intervals})
        for rows, target, start in ((oldest_intervals, 0, 14), (newer_intervals, 0.25, 27)):
            self.assertEqual(rows[0]["start_s"], target)
            self.assertEqual(rows[-1]["end_s"], start)
            self.assertEqual([row["end_s"] for row in rows[:-1]], [row["start_s"] for row in rows[1:]])

    def test_rejects_nonmonotonic_interval(self):
        bad = waiting_step(0, 1, 0.5, 2, ("a",), ("a",), "started")
        with self.assertRaisesRegex(RuntimeError, "Inconsistent scheduler_decision boundary"):
            request_wait_intervals("a", 0, 0, 0.5, [bad], "a", 0)

    def test_replay_exports_stable_ids_and_reconciles_at_summary(self):
        experiment = Experiment()
        experiment.record_waiting = True
        experiment.budget = 64
        now = 0.0

        class Engine:
            def __init__(self):
                self.waiting = []

            def add_request(self, request_id, prompt, params, arrival_time):
                nonlocal now
                engine_id = f"opaque-{len(self.waiting)}"
                self.waiting.append((request_id, engine_id))
                now += 0.25
                experiment.enqueue_events.append((engine_id, now))

            def has_unfinished_requests(self):
                return bool(self.waiting)

            def step(self):
                nonlocal now
                step = experiment.step
                waiting = tuple(engine_id for _, engine_id in self.waiting)
                request_id, engine_id = self.waiting.pop()
                event = "bypassed" if step == 0 else "started"
                experiment.events.append(dict(request_id=engine_id, scheduler_step=step,
                                              head_bypasses=step, cached_tokens=0,
                                              first_chunk_tokens=64, reserved=False))
                experiment.waiting_steps.append(waiting_step(step, now, now + 0.125, None,
                                                              waiting, (engine_id,), event))
                experiment.step += 1
                now += 0.75
                return [SimpleNamespace(request_id=request_id, outputs=[SimpleNamespace(token_ids=[1])])]

        fake_inputs = ModuleType("vllm.inputs")
        fake_inputs.TokensPrompt = dict
        requests = [Request("old-with-dashes", 0, 256, [1] * 256, False),
                    Request("new-with-dashes", 0, 64, [2] * 64, False)]
        llm = SimpleNamespace(llm_engine=Engine(), reset_prefix_cache=lambda: True)
        with (patch.dict(sys.modules, {"vllm.inputs": fake_inputs}),
              patch("fairway_trace_gpu.perf_counter", lambda: now)):
            rows = replay(llm, None, experiment, requests, 0, "fairway", 4, 1, 10)

        oldest, newest = rows
        self.assertEqual(oldest["request_id"], "old-with-dashes")
        self.assertEqual(oldest["head_bypass_ms"], 625)
        self.assertEqual(newest["head_bypasses"], 0)
        self.assertEqual(experiment.head_events[0]["request_id"], "old-with-dashes")
        self.assertEqual(experiment.head_events[0]["admitted_request_ids"], '["new-with-dashes"]')
        self.assertEqual(experiment.events[0]["external_request_id"], "new-with-dashes")
        summary = summarize(rows, 64)
        self.assertEqual(summary["long_total_start_ms"], oldest["start_ms"])
        self.assertEqual(summary["long_total_head_bypass_ms"], 625)
        self.assertTrue(math.isclose(summary["long_total_start_ms"],
                                     sum(summary[f"long_total_{c}"] for c in WAIT_COMPONENTS)))


if __name__ == "__main__":
    unittest.main()
