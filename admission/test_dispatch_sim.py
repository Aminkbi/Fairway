import unittest

from admission.dispatch_sim import Config, Request, Simulation, workload
from admission.run_dispatch import CELLS, checkpoints, measure


class DispatchSimulationTest(unittest.TestCase):
    def test_admission_swap_and_prefix_sharing(self):
        requests = (Request(0, 7, 3, 1), Request(0, 2, 3, 1))
        baseline = Simulation(requests, Config(budget=4))
        changed = baseline.fork()
        decision = baseline.step(observe=True)
        self.assertEqual((decision.older, decision.shorter), (0, 1))
        changed.step(promote=1)
        self.assertIsNone(baseline.records[1].dispatch)
        self.assertEqual(changed.records[1].dispatch, 0)
        self.assertEqual(changed.prefixes, {1: 2})
        self.assertEqual(changed.history[-1][1].hits, 1)
        for sim in (baseline, changed):
            sim.drain("fcfs")
            self.assertEqual([record.emitted for record in sim.records], [3, 3])
            self.assertEqual(sim.private, 0)
            self.assertEqual(sim.prefixes, {1: 0})
            self.assertEqual(sum(step.work for _, step in sim.history), 14)

    def test_preemption_recomputes_without_reemitting(self):
        requests = (Request(0, 10, 24, 0), Request(0, 10, 24, 1))
        sim = Simulation(requests, Config(kv=16, reuse=False))
        sim.drain("fcfs")
        self.assertGreater(sum(step.preemptions for _, step in sim.history), 0)
        self.assertGreater(sum(step.work for _, step in sim.history), 68)
        self.assertEqual([record.emitted for record in sim.records], [24, 24])
        self.assertEqual(sim.private, 0)

    def test_forked_noop_continuation_and_area_conservation(self):
        cell = CELLS[1]
        original = Simulation(workload(97100, cell.rate, 288, cell.pattern), Config(kv=cell.kv))
        snapshot, decision = next(checkpoints(original))
        a, placebo = snapshot.fork(), snapshot.fork()
        for sim in (a, placebo):
            sim.drain("fcfs")
        self.assertEqual(a.history, placebo.history)
        self.assertEqual(a.records, placebo.records)
        metrics = measure(a, snapshot, decision, 32)
        steps = range(snapshot.now, snapshot.now + 32)
        for boundary, metric in (("first", "first_token_area"), ("finish", "completion_area")):
            self.assertEqual(
                metrics[metric],
                sum(request.arrival <= time < getattr(record, boundary)
                    for time in steps for request, record in zip(a.requests, a.records)),
            )
        self.assertEqual(metrics["first_token_area"],
                         metrics["first_token_long_area"] + metrics["first_token_short_area"])
        self.assertEqual(metrics["first_token_area"],
                         metrics["visible_first_token_area"] + metrics["future_first_token_area"])

    def test_variable_clock_keeps_offered_arrivals_fixed(self):
        requests = (Request(0, 7, 3, 0), Request(0, 2, 3, 1), Request(1, 2, 3, 2))
        baseline = Simulation(requests, Config(budget=8, variable_step=True))
        changed = baseline.fork()
        baseline.step()
        changed.step(promote=1)
        for sim in (baseline, changed):
            sim.drain("fcfs")
            self.assertEqual(sim.requests, requests)
            self.assertGreaterEqual(sim.records[2].dispatch, requests[2].arrival)
            self.assertGreater(sim.records[2].first, sim.records[2].dispatch)


if __name__ == "__main__":
    unittest.main()
