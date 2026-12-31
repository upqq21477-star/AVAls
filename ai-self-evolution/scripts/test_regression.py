import unittest
from copy import deepcopy
from governance import inspect, affected, unique_keys
from test_governance import fixture


class Regression(unittest.TestCase):
    def setUp(self):
        self.s, self.lock = fixture()
        self.e = self.s["effects"][0]
        self.gate = self.s["gate"]
        self.m = self.s["milestones"][0]

    def check(self, decision="blocked"):
        result = inspect(self.s, self.lock)
        self.assertEqual(result["decision"], decision, result)
        return result

    def test_no_milestones(self):
        self.s["milestones"] = []
        self.check()

    def test_unfinished_milestone(self):
        self.s["tasks"][0]["state"] = "pending"
        self.check()

    def test_forged_scope(self):
        self.m["tasks"] = ["b"]
        self.check("reject")

    def test_review_without_milestone_proof(self):
        self.m["evidence"] = "   "
        self.assertEqual(self.check()["progress"]["M1"], "review")

    def test_inferred_gain(self):
        self.e["status"] = "inference"
        self.check()

    def test_unmeasured(self):
        self.e.update(status="unknown", score=None, action="verify")
        self.check()

    def test_zero_is_not_gain(self):
        self.e["score"] = 0
        self.check()

    def test_no_gain(self):
        self.e["score"] = 0
        self.gate["improvement_verified"] = False
        self.check("no_gain")

    def test_negative_not_cancelled_by_positive(self):
        self.s["effects"].append(dict(self.e, id="N", score=-1))
        self.check()

    def test_unproven_mitigation(self):
        self.s["effects"].append(dict(self.e, id="N", score=-1, resolution="mitigated"))
        self.check()

    def test_necessary_control(self):
        self.s["effects"].append(dict(self.e, id="N", score=-1, resolution="necessary_control",
                                      resolution_evidence="log"))
        self.check("accept_candidate")

    def test_missing_required_test(self):
        self.gate["tests"].pop()
        self.check()

    def test_duplicate_test(self):
        self.gate["tests"] *= 2
        self.check()

    def test_stale_evidence(self):
        self.s["candidate"]["fingerprint"] = "new"
        self.check()

    def test_unindexed_test(self):
        self.gate["tests"][0]["evidence"] = "not-indexed"
        self.check()

    def test_failed_test(self):
        self.gate["tests"][0]["status"] = "fail"
        self.check("reject")

    def test_behavior_drift(self):
        self.s["core_checks"]["acceptance"]["status"] = "fail"
        self.check("reject")

    def test_extra_cost(self):
        self.s["budget"]["spent"] = 1
        self.check("reject")

    def test_boolean_number_confusion(self):
        self.s["contract"]["cost_limit"] = False
        self.check("reject")

    def test_duplicate_target(self):
        self.s["tasks"][1]["bindings"] *= 2
        self.check()

    def test_unknown_dep(self):
        self.s["tasks"][1]["deps"] = ["absent"]
        self.check()

    def test_transitive(self):
        tasks = deepcopy(self.s["tasks"])
        tasks.append(dict(tasks[2], id="d", deps=["b"]))
        self.assertEqual(affected(tasks, ["a"]), ["a", "b", "d"])

    def test_real_cycle(self):
        self.s["tasks"][1]["deps"].append("c")
        self.s["tasks"][2]["deps"] = ["b"]
        self.check()

    def test_duplicate_json(self):
        with self.assertRaises(ValueError):
            unique_keys([("goal", "x"), ("goal", "y")])

    def test_open_blocker(self):
        self.s["blockers"] = ["unresolved"]
        self.check()

    def test_legacy(self):
        self.s["schema_version"] = 2
        self.check()

    def test_invalid_lock(self):
        self.lock = {"goal": "x"}
        self.check()

    def test_empty_effects(self):
        self.s["effects"] = []
        self.check()

    def test_missing_output(self):
        self.s["tasks"][0]["outputs"] = {}
        self.check()

    def test_milestone_blocked(self):
        self.m["blocker"] = "waiting"
        self.assertEqual(self.check()["progress"]["M1"], "blocked")

    def test_optional_blocker(self):
        self.s["tasks"][2]["state"] = "blocked"
        self.assertEqual(self.check("accept_candidate")["progress"]["M2"], "blocked")

    def test_conflicting_verdict(self):
        self.gate["improvement_verified"] = False
        self.check()
