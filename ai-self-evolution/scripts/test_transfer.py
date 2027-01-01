"""Run the released CLI in independent workspaces, then verify its output separately."""
import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

import avals
from test_avals import Base


class Transfer(Base):
    example = "tuning"

    def setUp(self):
        super().setUp()
        self.summary = self.d / "experience.json"
        self.original = self.old
        self.hint = ()

    def run_job(self, action, *args, expected=0):
        code, out = self.cli(action, self.locked, "--expect-lock", self.lock_id, *args)
        self.assertEqual(code, expected, out)
        return out

    def step(self, name, expected=0, hint=()):
        return self.run_job("step", "--baseline", self.old, "--source", self.old,
                            "--out", self.d / name, *hint, expected=expected)

    def export(self, expected=0, output=None):
        return self.run_job("distill", "--baseline", self.old, "--out", output or self.summary,
                            expected=expected)

    def train(self):
        self.lock()
        self.step("too-big", 3)
        self.step("right")
        out = self.export()
        self.assertEqual(out["observations"], 2)
        self.assertEqual(out["sha256"], avals.file_sha(self.summary))
        self.hint = ("--experience", self.summary, "--expect-experience", out["sha256"])

    def project(self, name, weights):
        self.old = self.d/name
        shutil.copytree(self.original, self.old)
        self.write("jobs.json", json.dumps(weights), self.old)
        self.lock()

    def verify(self, name, weights, expected_size):
        folder = self.d/name
        size = avals.read_json(folder/"batch.json")["size"]
        self.assertEqual(size, expected_size)
        self.assertEqual(avals.read_json(folder/"jobs.json"), weights)
        loads = [sum(weights[i:i+size]) for i in range(0, len(weights), size)]
        self.assertLessEqual(max(loads), 12)
        self.assertLessEqual(len(loads), 2)
        self.assertEqual(avals.read_json(self.old/"batch.json")["size"], 1)

    def test_generation_and_search(self):
        self.lock()
        self.assertEqual(avals.read_json(self.locked)["contract"], self.contract)
        self.assertEqual(self.step("bad", 3)["strategy"], "batch@5")
        plan = self.run_job("advise")
        self.assertEqual(plan["next"], "batch@3")
        self.assertEqual(plan["choices"][2]["selection"], "lower_midpoint")
        result = self.step("good")
        self.verify("good", [4]*6, 3)
        self.assertEqual(result["current"], result["baseline"])
        self.assertEqual(self.run_job("advise")["stop"], "target_reached")

    def test_control_same_target_with_and_without_history(self):
        self.train()
        weights = [3, 4, 3, 4, 3, 4]
        self.project("B", weights)
        self.step("cold1", 3)
        cold = self.step("cold2")
        self.assertEqual(self.run_job("advise")["used"], 2)
        self.project("C", weights)
        plan = self.run_job("advise", *self.hint)
        self.assertEqual((plan["used"], plan["next"], plan["benefit"]["wins"]), (0, "batch@3", 0))
        self.assertTrue(plan["experience"]["applied"])
        self.assertEqual(plan["policy"]["without_experience"], "batch@5")
        warm = self.step("warm1", hint=self.hint)
        self.assertEqual(warm["trial"]["experience_sha256"], self.hint[-1])
        self.assertEqual(self.run_job("advise")["used"], 1)
        self.assertEqual(warm["candidate"], cold["candidate"])
        self.assertEqual(warm["current"], cold["baseline"])
        self.verify("warm1", weights, 3)

    def test_bad_transfer_does_not_override_local_data(self):
        self.train()
        weights = [6]*4
        self.project("heavy", weights)
        bad = self.step("over", 3, self.hint)
        self.assertEqual((bad["strategy"], bad["best"]), ("batch@3", bad["baseline"]))
        self.assertIn("overflow", str(bad["reasons"]))
        plan = self.run_job("advise", *self.hint)
        self.assertFalse(plan["experience"]["applied"])
        self.assertEqual(plan["next"], "batch@2")
        good = self.step("smaller", hint=self.hint)
        self.assertNotIn("experience_sha256", good["trial"])
        self.verify("smaller", weights, 2)
        self.assertEqual(self.export(output=self.d/"new.json")["observations"], 2)

    def test_transfer_can_stop_at_worse_but_feasible_result(self):
        self.train()
        self.project("light", [2]*5)
        cold = self.step("optimal")
        self.lock()
        warm = self.step("feasible", hint=self.hint)
        self.assertEqual([x["metrics"][0]["new"] for x in (cold, warm)], [1, 2])
        self.verify("feasible", [2]*5, 3)

    def test_summary_has_no_content_or_executable_arguments(self):
        self.train()
        body = self.summary.read_text()
        for value in ("tune.py", "jobs.json", "batch", "python", str(self.d), "4,4,4", "overflow"):
            self.assertNotIn(value, body)
        summary = json.loads(body)
        self.assertEqual(len(summary["counts"]), 2)
        self.assertEqual(sum(row["reject"] for row in summary["counts"].values()), 1)
        self.run_job("advise", *self.hint, expected=2)
        self.export(2)
        self.assertEqual(self.summary.read_text(), body)
        self.export(2, self.old/"oops.json")
        self.assertFalse((self.old/"oops.json").exists())

    def test_source_evidence_required(self):
        self.lock()
        result = self.step("bad", 3)
        self.step("good")
        Path(result["report"]).write_text("{}")
        self.export(2)
        self.assertFalse(self.summary.exists())

    def test_blocked_and_manual_are_not_experience(self):
        self.write("tune.py", "raise SystemExit(1)", self.old)
        self.lock()
        self.step("failed", 2)
        self.export(2)
        shutil.copytree(self.old, self.new)
        self.write("batch.json", '{"size":3}')
        self.check("accept_candidate", "--strategy", "batch@3", lock=False)
        self.export(2)

    def test_no_gain_is_not_a_win(self):
        self.write("tune.py", "pass", self.old)
        self.lock()
        self.step("same", 4)
        self.export()
        counts = list(avals.read_json(self.summary)["counts"].values())
        self.assertEqual(counts, [dict(accept_candidate=0, reject=0, no_gain=1)])
        self.lock()
        plan = self.run_job("advise", "--experience", self.summary, "--expect-experience",
                            avals.file_sha(self.summary))
        self.assertEqual(plan["next"], "batch@4")
        self.assertEqual(plan["choices"][0]["reason"], "untried")

    def test_reject_incompatible_scope(self):
        self.train()
        for filename in ("tune.py", "measure.py"):
            p = self.old/filename
            body = p.read_text()
            p.write_text(body+"\n")
            self.lock()
            self.run_job("advise", *self.hint, expected=2)
            p.write_text(body)
        self.contract["learning"]["until"]["batches"] = 1
        self.lock()
        self.step("wrong", 2, self.hint)
        self.assertFalse((self.d/"wrong").exists())
        self.assertEqual(self.run_job("advise")["used"], 0)

    def test_environment_exclusion(self):
        self.contract["env_allow"] = ["AVALS_TRANSFER_TEST"]
        with patch.dict(os.environ, AVALS_TRANSFER_TEST="secret-a"):
            self.train()
        with patch.dict(os.environ, AVALS_TRANSFER_TEST="secret-b"):
            self.export(2, self.d/"later.json")
            self.lock()
            self.run_job("advise", *self.hint, expected=2)
        self.assertNotIn("secret-a", self.summary.read_text())

    def test_tampering_and_missing_hash(self):
        self.train()
        self.lock()
        for args in [self.hint[:2], self.hint[2:]]:
            self.run_job("advise", *args, expected=2)
        self.summary.write_bytes(self.summary.read_bytes()+b" ")
        self.step("bad", 2, self.hint)
        self.assertFalse((self.d/"bad").exists())

    def test_invalid_data_even_with_matching_hash(self):
        self.train()
        self.lock()
        original = self.summary.read_text()
        for invalid in [True, -1, 100, 1.5, "3"]:
            data = json.loads(original)
            next(iter(data["counts"].values()))["reject"] = invalid
            avals.write_json(self.summary, data)
            self.run_job("advise", *self.hint[:-1], avals.file_sha(self.summary), expected=2)
        data = json.loads(original)
        data["cmd"] = ["unapproved"]
        avals.write_json(self.summary, data)
        self.run_job("advise", *self.hint[:-1], avals.file_sha(self.summary), expected=2)

    def test_inputs_are_per_project_and_immutable(self):
        self.write("tune.py", "open('jobs.json','w').write('[1]')", self.old)
        self.lock()
        self.assertIn("jobs.json", str(self.step("changed", 3)["reasons"]))
        for name in ("missing", "measure.py", "tune.py"):
            self.contract["learning"]["inputs"] = [name]
            self.lock(ok=False)
        self.contract["learning"]["inputs"] = ["jobs.json"]
        self.contract["protected"] = ["jobs.json"]
        self.lock(ok=False)

    def test_bad_ranges(self):
        policy = self.contract["learning"]
        spec = policy["ranges"]["batch"]
        for change in [dict(min=True), dict(max=33), dict(step=0), dict(max=0),
                       dict(step=3), dict(extra=1)]:
            policy["ranges"]["batch"] = spec | change
            self.lock(ok=False)
        policy["ranges"] = {"other":spec}
        self.lock(ok=False)

    def test_placeholder_is_one_argument_only(self):
        method = self.contract["learning"]["strategies"][0]
        for cmd in [["{python}", "tune.py"], ["{python}", "tune.py", "x{value}"],
                    ["{python}", "tune.py", "{value}", "{value}"]]:
            method["cmd"] = cmd
            self.lock(ok=False)

    def test_duplicate_id_or_command(self):
        methods = self.contract["learning"]["strategies"]
        for name, value in [("batch@1", "6"), ("another", "3")]:
            methods[:] = [methods[0], dict(methods[0], id=name, cmd=["{python}", "tune.py", value])]
            self.lock(ok=False)

    def test_evidence_does_not_cross_budget(self):
        self.contract["learning"]["max_steps"] = 1
        self.lock()
        self.step("one", 3)
        summary = self.export()
        self.lock()
        hint = ("--experience", self.summary, "--expect-experience", summary["sha256"])
        self.step("two", 3, hint)
        self.assertEqual(self.run_job("advise", *hint)["stop"], "step_limit")
        self.step("three", 2, hint)
        self.assertFalse((self.d/"three").exists())

    def test_non_monotonic_search_preserves_untried_values(self):
        self.write("tune.py", "import sys\nopen('batch.json','w').write("
                   "'{\"size\":3}' if sys.argv[1]=='4' else '{\"size\":6}')", self.old)
        self.lock()
        attempts = [self.step(f"attempt{i}", 3 if i < 4 else 0)["strategy"] for i in range(5)]
        self.assertEqual(attempts, ["batch@5", "batch@3", "batch@2", "batch@1", "batch@4"])
        self.verify("attempt4", [4]*6, 3)
