"""End-to-end failure cases for the file inventory and the out-of-workspace checkpoint."""
import os
import shutil
from pathlib import Path
from unittest.mock import patch
import unittest

import avals
import guard
from test_avals import Base


class Guarded(Base):
    def setUp(self):
        super().setUp()
        self.external = self.d/"owner"
        env = patch.dict(os.environ, AVALS_LEDGER_DIR=str(self.external))
        env.start()
        self.addCleanup(env.stop)

    def run_cli(self, action, *args, expected=0):
        code, out = self.cli(action, self.locked, "--expect-lock", self.lock_id, *args)
        self.assertEqual(expected, code, out)
        return out


class Progress(Guarded):
    example = "learning"

    def trial(self, name, expected):
        return self.run_cli("step", "--baseline", self.old, "--source", self.old,
                            "--out", self.d/name, expected=expected)

    def test_restore_whole_old_bundle(self):
        self.lock()
        snapshot = self.d/"old-snapshot"
        snapshot.mkdir()
        for file in [self.locked, avals.progress_path(self.locked)]:
            shutil.copy(file, snapshot)
        self.trial("bad", 3)
        self.trial("good", 0)
        active = self.locked
        self.locked = snapshot/active.name
        for command in ("status", "advise"):
            self.assertIn("進度倒退", str(self.run_cli(command, expected=2)["reasons"]))
        self.trial("repeat", 2)
        self.assertFalse((self.d/"repeat").exists())
        self.locked = active
        plan = self.run_cli("advise")
        self.assertEqual((plan["used"], plan["remaining"], plan["next"]), (2, 2, "dedupe"))

    def test_excluded_failure_needs_review(self):
        self.contract["env_allow"] = ["AVALS_GUARD_SCOPE"]
        with patch.dict(os.environ, AVALS_GUARD_SCOPE="old"):
            self.lock()
            self.trial("first", 3)
        with patch.dict(os.environ, AVALS_GUARD_SCOPE="new"):
            plan = self.run_cli("advise")
            review = plan["retry_review"]
            self.assertEqual(list(review["failures"]), ["drop-last"])
            self.trial("repeat", 2)
            self.assertFalse((self.d/"repeat").exists())
            args = ("--baseline", self.old, "--source", self.old, "--out", self.d/"reviewed")
            self.run_cli("step", *args, "--reviewed-retry", "wrong", expected=2)
            self.assertEqual(self.run_cli("advise")["used"], 1)
            retry = self.run_cli("step", *args, "--reviewed-retry", review["id"], expected=3)
            self.assertEqual(avals.read_json(retry["report"])["reviewed_retry"], review)
            self.assertEqual(self.run_cli("advise")["next"], "dedupe")

    def test_comparison_cannot_skip_review(self):
        self.contract["env_allow"] = ["AVALS_GUARD_SCOPE"]
        with patch.dict(os.environ, AVALS_GUARD_SCOPE="old"):
            self.lock()
            self.trial("first", 3)
        with patch.dict(os.environ, AVALS_GUARD_SCOPE="new"):
            plan = self.run_cli("advise")
            self.run_cli("step", "--compare", "--baseline", self.old, "--source", self.old,
                         "--out", self.d/"pair", expected=2)
            self.assertEqual(self.run_cli("advise")["used"], 1)
            self.assertEqual(plan["next"], "drop-last")

    def test_missing_checkpoint_not_recreated(self):
        self.lock()
        marker = self.external/(self.lock_id+".json")
        marker.unlink()
        self.trial("blocked", 2)
        self.assertFalse(marker.exists())

    def test_modified_checkpoint(self):
        self.lock()
        marker = self.external/(self.lock_id+".json")
        self.trial("first", 3)
        avals.write_json(marker, avals.read_json(marker) | {"revision": 0})
        self.run_cli("advise", expected=2)

    def test_handoff_with_separate_checkpoint(self):
        self.lock()
        self.trial("bad", 3)
        other = self.d/"other-owner"
        with patch.dict(os.environ, AVALS_LEDGER_DIR=str(other)):
            self.run_cli("status", expected=2)
            other.mkdir()
            shutil.copy(self.external/(self.lock_id+".json"), other)
            self.assertEqual(self.run_cli("advise")["next"], "dedupe")

    def test_parallel_copy_cannot_write(self):
        self.lock()
        with avals.exclusive(self.external/(self.lock_id+".json")):
            self.trial("parallel", 2)
        self.assertEqual(self.run_cli("advise")["used"], 0)

    def test_ledger_inside_original(self):
        with patch.dict(os.environ, AVALS_LEDGER_DIR=str(self.old/"owner")):
            self.lock(ok=False)
        self.assertFalse((self.old/"owner").exists())

    def test_interrupted_write_blocks(self):
        self.lock()
        path = avals.progress_path(self.locked)
        shutil.copy(path, str(path)+".next")
        self.trial("repeat", 2)
        self.assertFalse((self.d/"repeat").exists())

    def test_automatic_deletion(self):
        self.write("clean.py", "from pathlib import Path\nPath('extra').unlink()\n", self.old)
        self.write("extra", "keep", self.old)
        self.lock()
        self.assertEqual(self.trial("bad", 3)["diff"]["removed"], ["extra"])


class Inventory(Guarded):
    def permit(self, result, mapping):
        file = self.d/"approval.json"
        avals.write_json(file, {k: result[k] for k in ("lock", "against", "candidate")}
                         | dict(approved=[], removed=mapping))
        return file

    def test_legacy_file_missing(self):
        self.write("legacy-feature.txt", "keep", self.old)
        rejected = self.check("reject")
        self.assertEqual(rejected["test_cases"], 0)
        self.assertEqual(rejected["diff"]["removed"], ["legacy-feature.txt"])
        grant = self.permit(rejected, {"legacy-feature.txt": None})
        self.check("accept_candidate", "--approvals", grant, lock=False)
        self.assertTrue(self.check("no_gain", lock=False)["reverified"])

    def test_rename_approval_and_target(self):
        self.write("a", "content", self.old)
        self.write("b", "content")
        rejected = self.check("reject")
        grant = self.permit(rejected, {"a": "missing"})
        self.check("reject", "--approvals", grant, lock=False)
        self.permit(rejected, {"a": "b"})
        self.check("accept_candidate", "--approvals", grant, lock=False)

    def test_approval_not_reusable(self):
        self.write("a", "keep", self.old)
        rejected = self.check("reject")
        grant = self.permit(rejected, {"a": None})
        self.write("extra", "changed")
        self.check("reject", "--approvals", grant, lock=False)

    def test_approval_cannot_remove_tests(self):
        file = "tests/test_price.py"
        (self.new/file).unlink()
        grant = self.permit(self.check("reject"), {file: None})
        self.check("reject", "--approvals", grant, lock=False)

    def test_new_best_addition_must_survive(self):
        self.write("extra", "keep")
        best = self.check("accept_candidate")
        (self.new/"extra").unlink()
        bad = self.check("reject", lock=False)
        self.assertEqual(bad["diff"]["removed"], ["extra"])
        self.assertEqual(bad["best"], best["candidate"])

    def test_rewind_adoption_even_with_same_attempt_count(self):
        win = self.check("accept_candidate")
        path = avals.progress_path(self.locked)
        before = path.read_bytes()
        self.run_cli("adopt", "--candidate", self.new, "--expected", win["current"])
        path.write_bytes(before)
        self.run_cli("status", expected=2)

    def test_rejected_evidence_is_required(self):
        self.write("extra", "keep", self.old)
        rejected = self.check("reject")
        Path(rejected["report"]).unlink()
        self.run_cli("status", expected=2)

    def test_enforce_declaration(self):
        self.contract["require_declared_diff"] = True
        self.check("blocked")
        path = self.d/"diff.json"
        declared = dict(added=[], changed=[], removed=[])
        avals.write_json(path, declared)
        bad = self.check("reject", "--declared-diff", path, lock=False)
        self.assertEqual(bad["diff"]["changed"], ["price.py"])
        avals.write_json(path, declared | {"changed": ["price.py"]})
        self.check("accept_candidate", "--declared-diff", path, lock=False)

    def test_forbid_report_stage_collision(self):
        self.lock()
        path = str(avals.progress_path(self.locked))+".next"
        self.check("blocked", "--report", path, lock=False)
        self.assertFalse(Path(path).exists())
        self.run_cli("status")

    def test_legacy_lock(self):
        previous = avals.lock(self.contract, self.old)
        self.lock_id = avals.digest(previous)
        avals.write_json(self.locked, previous)
        avals.write_json(avals.progress_path(self.locked), avals.initial(previous))
        self.assertIsNone(self.run_cli("status")["checkpoint"])
        self.check("accept_candidate", lock=False)
        path = avals.progress_path(self.locked)
        old_book = avals.read_json(path)
        old_book.pop("inventory")
        avals.write_json(path, old_book)
        best = self.d/"best"
        shutil.copytree(self.new, best)
        self.write("a", "new")
        self.check("blocked", lock=False)
        self.check("no_gain", "--best-source", best, lock=False)


class Release(unittest.TestCase):
    def setUp(self):
        self.old = {guard.SCRIPTS+f: f for f in (*guard.ENGINES, "test_learning.py")}
        self.old[guard.SCRIPTS+"audit.py"] = guard.AUDIT

    def test_self_grading_rejected(self):
        for file in ("test_learning.py", "audit.py"):
            new = self.old | {guard.SCRIPTS+file: "modified"}
            with self.assertRaises(ValueError):
                guard.preflight(self.old, new, guard.compare(self.old, new), {})

    def test_undeclared_engine_change(self):
        new = self.old | {guard.SCRIPTS+"avals.py": "modified"}
        with self.assertRaises(ValueError):
            guard.preflight(self.old, new, guard.compare(self.old, self.old), {})
        guard.preflight(self.old, new, guard.compare(self.old, new), {})
