"""Run the same locked workflow with and without gratuitous forwarding."""
import json
import shutil

import avals
from test_avals import Base


class Native(Base):
    example = "native"

    def setUp(self):
        super().setUp()
        shutil.copytree(self.old, self.new)

    def route(self, *steps):
        self.write("route.json", json.dumps(["compute", *steps, "check", "authorize", "deliver"]))

    def trial(self, out, expected):
        rc, row = self.cli("step", self.locked, "--expect-lock", self.lock_id, "--baseline",
                           self.old, "--source", self.old, "--out", self.d/out)
        self.assertEqual((rc, row["decision"]), (avals.EXIT[expected], expected), row)
        return row

    def plan(self):
        rc, row = self.cli("advise", self.locked, "--expect-lock", self.lock_id)
        self.assertEqual(rc, 0, row)
        return row

    def test_same_product_priority_then_stop(self):
        self.lock()
        self.assertEqual(self.plan()["next"], "departments")
        bad = self.trial("bad", "reject")
        self.assertEqual(bad["test_cases"], 2)
        self.assertEqual([r["score"] for r in bad["effects"]], [-2, 2])
        plan = self.plan()
        self.assertEqual(plan["policy"]["native_repair"]["previous_choice"], "copy_only")
        self.assertEqual(plan["next"], "direct")
        good = self.trial("good", "accept_candidate")
        self.assertEqual(good["strategy"], "direct")
        self.assertEqual([r["score"] for r in good["effects"]], [1, 2])
        self.assertEqual(self.plan()["stop"], "target_reached")
        self.assertEqual(good["current"], avals.digest(avals.tree(self.old)))

    def test_no_cancellation_even_with_permissive_guard(self):
        self.contract.pop("learning")
        self.contract["ai_native"]["transfers"].pop("repair")
        self.contract["metrics"][0].update(role="guard", max_loss=3)
        self.route("forward", "forward")
        bad = self.check("reject")
        self.assertEqual([r["score"] for r in bad["effects"]], [-1, 2])
        self.assertEqual(bad["gains"], ["copies"])
        self.assertIn("AI 效益退步", bad["reasons"][0])

    def test_zero_is_not_gain(self):
        self.route("copy_report", "forward")
        self.assertEqual([r["score"] for r in self.check("no_gain")["effects"]], [0, 0])

    def test_omitting_authorization_or_verification_cannot_win(self):
        for missing in ("authorize", "check"):
            self.write("route.json", json.dumps([x for x in
                       ("compute", "check", "authorize", "deliver") if x != missing]))
            result = self.check("reject")
            self.assertEqual(result["gains"], ["transfers", "copies"])
            self.assertIn("controls", result["reasons"][0])

    def test_unknown_does_not_pass(self):
        self.route()
        self.contract["metrics"][0]["cmd"][-1] = "missing"
        unknown = self.check("blocked")["effects"][0]
        self.assertIsNone(unknown["score"])
        self.assertEqual(unknown["status"], "unknown")

    def test_no_fabricated_score_or_unlock(self):
        rule = self.contract["ai_native"]["transfers"]
        for key, value in (("score", 2), ("major", True), ("major", 0),
                           ("axis", "reuse"), ("repair", "unapproved")):
            self.contract["ai_native"]["transfers"] = dict(rule, **{key: value})
            self.lock(False)
        self.contract["ai_native"] = {"unmeasured": rule}
        self.lock(False)

    def test_benefit_and_rolling_best(self):
        rule = dict(axis="reuse", unit="items", major=2)
        for value, score in [(1, -2), (2, -1), (3, 0), (4, 1), (5, 2), (-1, None)]:
            effect = avals.native_effect(rule, dict(id="reuse", old=1, best=3, new=value))
            self.assertEqual(effect["score"], score)

    def test_repair_cannot_reopen_tried_blocked_or_stale_methods(self):
        rows = [dict(against="here", decision="reject", report="r", strategy="bad",
                     effects=[dict(id="x", score=-1, repair="a"), dict(id="y", score=-2, repair="b")])]
        for reason, blocked, source, choice in (("untried", 0, "here", "b"),
                ("untried", 1, "here", "a"), ("tried_on_source", 0, "here", "a"),
                ("untried", 0, "elsewhere", "normal")):
            plan = dict(choices=[dict(strategy="a", reason="untried", blocked=0),
                                 dict(strategy="b", reason=reason, blocked=blocked)],
                        policy={}, next="normal")
            avals.prioritize_repairs(plan, rows, source)
            self.assertEqual(plan["next"], choice)

    def test_budget_wins_over_repair(self):
        self.contract["learning"]["max_steps"] = 1
        self.lock()
        self.trial("one", "reject")
        plan = self.plan()
        self.assertEqual((plan["next"], plan["stop"]), (None, "step_limit"))

    def test_judge_is_protected(self):
        self.route()
        self.write("run.py", "print(0)")
        result = self.check("reject")
        self.assertTrue(all(e["score"] is None for e in result["effects"]))
