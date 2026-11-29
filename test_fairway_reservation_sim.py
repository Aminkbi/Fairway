import unittest

from fairway_lab import Prompt
from fairway_reservation_sim import Config, KVCache, run_block, verify_pair


class ReservationSimulatorTests(unittest.TestCase):
    def setUp(self):
        prefix = tuple(range(1, 17))
        warm = Prompt("warm", 0, 257, prefix)
        head = Prompt("head", 0, 1_024, tuple(range(100, 164)))
        later = [Prompt(f"later-{i}", i * 100, 320, prefix + tuple(range(300 + 4 * i, 304 + 4 * i)))
                 for i in range(6)]
        self.config = Config(budget=64, step_ms=100, reserve_tokens=16)
        self.data = run_block(dict(offset=0, cohort="test", time_scale=1, repeat=1),
                              [warm, head, *later], 1, self.config, [[0, 0], [1, 3], [4, None]])

    def test_observer_and_one_shot_match_until_target_decision(self):
        runs = self.data["runs"]
        baseline = runs["baseline"]
        self.assertEqual(baseline["history"], runs["observation_off"]["history"])
        self.assertEqual(baseline["requests"], runs["observation_off"]["requests"])
        self.assertEqual([(p["step"], p["prior_bypasses"]) for p in self.data["pairs"]], [(0, 0), (1, 1), (4, 4)])
        first = baseline["decisions"][0]
        self.assertEqual(first["same_timestamp_admissions"], ["later-0"])
        self.assertEqual(first["later_admissions"], [("later-0", 64)])
        self.assertEqual(first["head_feasible_tokens"], 16)
        for pair in self.data["pairs"]:
            self.assertTrue(pair["matched"])
            treatment = runs[pair["intervention_run"]]
            self.assertEqual([r["step"] for r in treatment["decisions"] if r["activated"]], [pair["step"]])

    def test_triggers_only_apply_at_their_expected_steps(self):
        runs = self.data["runs"]
        self.assertEqual([r["step"] for r in runs["four_bypass"]["decisions"] if r["activated"]], [4])
        self.assertEqual([r["step"] for r in runs["feasibility"]["decisions"] if r["activated"]], [1])

    def test_divergence_before_an_intended_decision_is_rejected(self):
        baseline = self.data["runs"]["baseline"]
        treatment = self.data["runs"]["one_shot_1"]
        treatment["history"][0] = {**treatment["history"][0], "allocations": []}
        self.assertEqual(verify_pair(baseline, treatment, baseline["decisions"][1]),
                         (False, "history_or_decision_state_mismatch"))

    def test_positive_chunk_depends_on_slots_and_evictable_kv(self):
        cache = KVCache(2)
        warm = Prompt("warm", 0, 16, (1,))
        later = Prompt("later", 0, 33, (1, 2))
        blocks = cache.allocate(warm, (), 0, 16)
        hits = cache.cached(later)
        self.assertEqual(hits, blocks)
        self.assertEqual(cache.first_grant(17, hits, 17, 1), (0, 2))
        self.assertEqual(cache.first_grant(17, hits, 16, 0), (0, 1))
        self.assertEqual(cache.first_grant(17, hits, 16, 1), (16, 1))
        cache.release(blocks)
        self.assertEqual(cache.first_grant(17, hits, 16, 1), (16, 2))


if __name__ == "__main__":
    unittest.main()
