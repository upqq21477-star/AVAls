"""Run actual CLI processes. Strategy trials operate on disposable teaching data only."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import avals
import learning
from test_avals import Base, TOOL


class Learning(Base):
    example = "learning"

    def advise(self, expected=0):
        code, out = self.cli("advise", self.locked, "--expect-lock", self.lock_id)
        self.assertEqual(code, expected, out)
        return out

    def step(self, name, expected, source=None):
        code, out = self.cli("step", self.locked, "--expect-lock", self.lock_id,
                             "--baseline", self.old, "--source", source or self.old,
                             "--out", self.d/name)
        self.assertEqual((code, out["decision"]), (avals.EXIT[expected], expected), out)
        return out

    def test_learning_reuse_and_stop(self):
        self.lock()
        initial = avals.tree(self.old)
        self.assertEqual(self.advise()["next"], "drop-last")
        self.step("bad", "reject")
        self.assertEqual(self.advise()["next"], "dedupe")
        first = self.step("one", "accept_candidate")
        self.assertEqual(self.advise()["next"], "dedupe")
        self.step("stale", "blocked")
        self.assertFalse((self.d/"stale").exists())
        best = self.step("two", "accept_candidate", self.d/"one")
        summary = self.advise()
        self.assertEqual((summary["stop"], summary["next"]), ("target_reached", None))
        self.assertEqual(summary["metrics"]["重複列數"]["delta"], -2)
        self.assertEqual(summary["metrics"]["人數"]["delta"], 0)
        self.assertEqual(summary["benefit"]["wins"], 2)
        self.assertEqual(summary["benefit"]["observed_steps"], 3)
        self.assertIsNone(summary["benefit"]["tokens"])
        self.assertIsNone(summary["benefit"]["fees"])
        self.assertEqual(first["candidate"], best["against"])
        self.assertEqual(summary["current"], avals.digest(initial))
        self.step("finished", "blocked", self.d/"two")
        self.assertEqual(initial, avals.tree(self.old))

    def test_lock_isolation(self):
        self.lock()
        self.step("one", "reject")
        self.lock()
        self.assertEqual(self.advise()["used"], 0)
        self.assertEqual(self.advise()["next"], "drop-last")

    def test_env_change(self):
        self.contract["env_allow"] = ["AVALS_FIXTURE"]
        with patch.dict(os.environ, AVALS_FIXTURE="one"):
            self.lock()
            self.step("one", "reject")
        with patch.dict(os.environ, AVALS_FIXTURE="two"):
            summary = self.advise()
            self.assertEqual((summary["next"], summary["excluded_steps"], summary["used"]),
                             ("drop-last", 1, 1))

    def test_no_command_from_manual_label(self):
        self.lock()
        shutil.copytree(self.old, self.new)
        self.write("people.csv", "name,phone\n")
        self.check("reject", "--strategy", "dedupe", lock=False)
        self.assertEqual(self.advise()["choices"][1]["evaluated"], 0)

    def test_total_budget(self):
        self.contract["learning"]["max_steps"] = 1
        self.lock()
        self.step("bad", "reject")
        self.assertEqual(self.advise()["stop"], "step_limit")
        self.step("second", "blocked")
        self.assertFalse((self.d/"second").exists())

    def test_no_gain_exhausts_options(self):
        self.write("clean.py", "pass\n", self.old)
        self.lock()
        self.step("one", "no_gain")
        self.step("two", "no_gain")
        self.assertEqual(self.advise()["stop"], "exhausted")

    def test_infrastructure_failure_not_learned_as_rejection(self):
        self.write("clean.py", "raise SystemExit(1)\n", self.old)
        self.lock()
        self.step("bad", "blocked")
        summary = self.advise()
        self.assertEqual(summary["choices"][0]["blocked"], 1)
        self.assertEqual(summary["choices"][0]["evaluated"], 0)
        self.assertEqual(summary["used"], 1)
        self.assertIsNone(summary["benefit"]["seconds_per_win"])

    def test_protected_method(self):
        self.write("clean.py", "open('clean.py','w').write('pass')\n", self.old)
        self.lock()
        self.assertIn("clean.py", str(self.step("bad", "reject")["reasons"]))

    def test_modified_report(self):
        self.lock()
        r = self.step("bad", "reject")
        Path(r["report"]).write_text("{}", encoding="utf-8")
        self.advise(2)
        self.step("second", "blocked")

    def test_bad_summary(self):
        self.lock()
        self.step("one", "reject")
        p = avals.progress_path(self.locked)
        book = avals.read_json(p)
        book["attempts"][0]["strategy"] = "dedupe"
        avals.write_json(p, book)
        self.advise(2)

    def test_already_at_goal(self):
        self.contract["learning"]["until"]["重複列數"] = 2
        self.lock()
        self.step("done", "blocked")
        self.assertEqual(self.advise()["used"], 0)
        self.assertFalse((self.d/"done").exists())

    def test_interrupted_and_resolved(self):
        self.write("clean.py", "from pathlib import Path\nPath('bad').symlink_to('clean.py')\n", self.old)
        if os.name == "nt":
            self.skipTest("requires local symlink support")
        self.lock()
        self.step("interrupted", "blocked")
        plan = self.advise()
        self.assertEqual(plan["stop"], "interrupted")
        self.step("next", "blocked")
        args = ("resolve", self.locked, "--expect-lock", self.lock_id, "--note", "已檢查副作用")
        self.assertEqual(self.cli(*args, "--pending", "wrong")[0], 2)
        self.assertEqual(self.cli(*args, "--pending", plan["pending"]["id"])[0], 0)
        self.assertEqual(self.advise()["used"], 1)
        self.assertIsNone(self.advise()["pending"])

    def test_path_and_source_guards(self):
        self.lock()
        self.step("job/old/nested", "blocked")
        self.step("job", "blocked")
        self.write("clean.py", "pass", self.old)
        self.step("changed", "blocked")
        self.assertEqual(self.advise()["used"], 0)

    def test_bad_policy(self):
        original = json.dumps(self.contract)
        for patch_data in (dict(max_steps=True), dict(max_steps=0), dict(until={}),
                           dict(until={"其他":1}), dict(strategies=[]), dict(unknown=1)):
            self.contract = json.loads(original)
            self.contract["learning"].update(patch_data)
            self.lock(ok=False)

    def test_forbidden_methods(self):
        original = json.dumps(self.contract)
        for cmd in (["{python}", "-c", "print(1)"], ["bash", "clean.py"],
                    ["{python}", "missing.py"], ["{python}", "clean.py", "dedupe"]):
            self.contract = json.loads(original)
            self.contract["learning"]["strategies"][0]["cmd"] = cmd
            self.lock(ok=False)

    def test_plan_cannot_be_bypassed(self):
        self.contract.update(plan={"required":[]}, required_tasks=["required"])
        self.lock(ok=False)


class Policy(unittest.TestCase):
    def test_old_evidence_expires(self):
        rows = []
        def attempt(n, m, ok):
            rows.append(dict(against=n, candidate=n+1 if ok else -1, strategy=m,
                             decision="accept_candidate" if ok else "reject"))
        attempt(0, "x", True)
        attempt(1, "x", False)
        attempt(1, "y", True)
        self.assertEqual(learning.feedback(rows, 2)["mode"], "reuse_first")
        attempt(2, "y", False)
        attempt(2, "x", True)
        self.assertEqual(learning.feedback(rows, 3)["mode"], "switch_first")
        attempt(3, "x", True)
        self.assertEqual(learning.feedback(rows, 4)["mode"], "reuse_first")

    def test_repeated_failure_deduplicates_versions(self):
        row = dict(strategy="a", decision="reject", seconds=0, against="old", candidate="bad",
                   failure=["fail"], reasons=["fail"], report="log")
        def choose(second):
            return learning.rank([{"id":"a"}], [row, second], "new", 2)["next"]
        self.assertEqual(choose(row), "a")
        self.assertIsNone(choose(dict(row, candidate="other")))

    def test_independent_challenge(self):
        proc = subprocess.run([sys.executable, "-B", str(TOOL.with_name("audit.py")),
                               "--candidate", str(TOOL)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(len(out["checks"]), 4)
        self.assertLess(out["learned_steps"], out["control_steps"])

    def test_disabled_feedback_fails_external_challenge(self):
        import audit
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            shutil.copy(TOOL, folder)
            code = TOOL.with_name("learning.py").read_text(encoding="utf-8")
            (folder/"learning.py").write_text(code+"\ndef feedback(rows, source):\n"
                "    return dict(mode='reuse_first', recent=[], previous=None)\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "未根據失效經驗調整選法"):
                audit.changing_task(folder/TOOL.name, folder)

    def test_claimed_switch_without_changed_behavior(self):
        import audit
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            shutil.copy(TOOL, folder)
            code = TOOL.with_name("learning.py").read_text(encoding="utf-8")
            mutated = code.replace('if policy["mode"] == "switch_first":', 'if False:')
            self.assertNotEqual(code, mutated)
            (folder/"learning.py").write_text(mutated, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "宣告換方法卻未在下一輪直接改善"):
                audit.changing_task(folder/TOOL.name, folder)
