"""CPU checks for the T4 replay matcher and export binding."""
import copy
from pathlib import Path
import tempfile
import unittest

from fairway_feasibility_gpu import (
    allocation_state, check_observation, check_pair, choose_targets, digest,
    export, json_bytes, validate_export,
)


def scheduler_row(step, ids, *, cache, enqueues=()):
    return dict(step=step, head_id="head", waiting_ids=["head", "later"], running_ids=[],
                default_order=["later", "head"], residual_tokens=64, free_slots=8,
                free_kv_blocks=100, head_uncached_tokens=320, prior_bypasses=step,
                cache_sha256=cache, allocations=[[rid, 64] for rid in ids],
                admitted=[dict(id=rid, tokens=64) for rid in ids],
                ingress=dict(step=step, enqueue_ids=list(enqueues), decision_offset_s=step / 2))


class PairedReplayTests(unittest.TestCase):
    def setUp(self):
        trace = [scheduler_row(0, (), cache="0", enqueues=("head", "later")),
                 scheduler_row(1, ("later",), cache="1"), scheduler_row(2, ("head",), cache="2")]
        self.discovery = dict(scheduler_trace=trace, decisions=[], injection_armed=False,
                              requests=[dict(request_id="head", first_step=2, reserved=False,
                                             first_chunk_tokens=64)])
        self.control = copy.deepcopy(self.discovery)
        self.treatment = copy.deepcopy(self.discovery)
        self.treatment["injection_armed"] = True
        self.treatment["requests"][0].update(first_step=1, reserved=True)
        self.treatment["scheduler_trace"][1] = scheduler_row(1, ("head",), cache="1")
        self.target = dict(self.discovery["scheduler_trace"][1], reserve_tokens=64)

    def test_match_requires_reservation_at_the_intended_first_divergence(self):
        result = check_pair(self.discovery, self.control, self.treatment, self.target)
        self.assertTrue(result["matched"])
        self.assertEqual(result["first_divergence_step"], 1)
        self.treatment["scheduler_trace"][0]["ingress"]["enqueue_ids"].reverse()
        result = check_pair(self.discovery, self.control, self.treatment, self.target)
        self.assertFalse(result["matched"])
        self.assertIn("ingress", result["reason"])

    def test_match_requires_same_cache_at_target(self):
        self.treatment["scheduler_trace"][1]["cache_sha256"] = "different"
        result = check_pair(self.discovery, self.control, self.treatment, self.target)
        self.assertFalse(result["matched"])
        self.assertIn("cache", result["reason"])

    def test_observation_requires_same_allocation_and_positive_native_check(self):
        head_first = dict(self.discovery["scheduler_trace"][2], default_order=["head", "later"],
                          validated_first_allocation=True, head_native_feasible=True)
        self.discovery["decisions"].append(head_first)
        result = check_observation(self.discovery, self.control)
        self.assertTrue(result["matched"])
        self.assertEqual(result["native_grant_checks"], 1)
        head_first["validated_first_allocation"] = False
        self.assertFalse(check_observation(self.discovery, self.control)["matched"])
        head_first["validated_first_allocation"] = True
        self.control["scheduler_trace"][2]["allocations"][0][1] = 8
        self.assertFalse(check_observation(self.discovery, self.control)["matched"])
        self.assertNotEqual(allocation_state(self.discovery["scheduler_trace"][2]),
                            allocation_state(self.control["scheduler_trace"][2]))

    def test_earliest_one_shot_per_frozen_bin(self):
        decisions = [dict(step=step, prior_bypasses=prior, eligible=eligible)
                     for step, (prior, eligible) in enumerate([(0, True), (0, True), (1, False),
                                                               (3, True), (4, True), (5, True)])]
        self.assertEqual([row["step"] for row in choose_targets(decisions)], [0, 3, 4])

    def test_archive_binds_runtime_and_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "result.zip"
            block = dict(block=0, requests=[], pairs=[])
            runtime = {"profile": "Tesla T4"}
            binding = dict(block={"block": 0}, runtime=runtime, runtime_id=digest(json_bytes(runtime)))
            export(directory, path, block, binding)
            self.assertEqual(validate_export(path, binding)[0], block)
            with self.assertRaisesRegex(ValueError, "Incompatible"):
                validate_export(path, dict(binding, block={"block": 1}))


if __name__ == "__main__":
    unittest.main()
