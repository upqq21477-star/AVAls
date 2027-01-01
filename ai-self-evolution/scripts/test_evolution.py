"""跨程序重跑原先的誤判情境，每項都使用隔離副本。"""
import json
from pathlib import Path

import avals
from test_avals import Base


class Rounds(Base):
    example = "data"

    def status(self):
        code, out = self.cli("status", self.locked, "--expect-lock", self.lock_id)
        self.assertEqual(code, 0, out)
        return out

    def adopt(self, current, expected_code):
        code, out = self.cli("adopt", self.locked, "--expect-lock", self.lock_id,
                             "--expected", current, "--candidate", self.new)
        self.assertEqual(code, expected_code, out)
        return out

    def test_three_rounds(self):
        cleaned = (self.new / "people.csv").read_text(encoding="utf-8")
        self.write("people.csv", cleaned + "小明,0911\n" * 3, self.old)
        win = self.check("accept_candidate")
        self.write("people.csv", cleaned + "小明,0911\n" * 2)
        lose = self.check("reject", lock=False)
        self.assertEqual(lose["metrics"][0]["best"], 0)
        self.assertEqual(lose["best"], win["candidate"])
        self.assertEqual(self.status()["rounds"], 2)
        self.adopt(win["current"], 2)
        self.write("people.csv", cleaned)
        self.assertTrue(self.check("no_gain", lock=False)["reverified"])
        self.adopt("過期的現行版", 2)
        self.assertEqual(self.adopt(win["current"], 0)["current"], win["candidate"])
        self.assertEqual(self.status()["peaks"]["重複列數"], 0)
        self.adopt(win["current"], 2)

    def test_return_baseline(self):
        self.check("accept_candidate")
        self.write("people.csv", (self.old / "people.csv").read_text(encoding="utf-8"))
        self.check("reject", lock=False)

    def test_changed_report_blocks_adopt_and_new_check(self):
        win = self.check("accept_candidate")
        Path(win["report"]).write_text("{}", encoding="utf-8")
        self.adopt(win["current"], 2)
        self.check("blocked", lock=False)

    def test_lost_progress(self):
        self.lock()
        avals.progress_path(self.locked).unlink()
        self.check("blocked", lock=False)

    def test_corrupt_best(self):
        self.check("accept_candidate")
        path = avals.progress_path(self.locked)
        book = avals.read_json(path)
        book["peaks"]["重複列數"] = 500
        avals.write_json(path, book)
        self.check("blocked", lock=False)

    def test_same_count_replacement(self):
        body = (self.new / "people.csv").read_text(encoding="utf-8")
        self.write("people.csv", body.replace("小華,0922", "小林,0944"))
        self.assertIn("成員一致", str(self.check("reject")["reasons"]))

    def test_changed_phone(self):
        body = (self.new / "people.csv").read_text(encoding="utf-8")
        self.write("people.csv", body.replace("0922", "0944"))
        self.check("reject")

    def test_reordered_rows(self):
        rows = (self.new / "people.csv").read_text(encoding="utf-8").splitlines()
        self.write("people.csv", "\n".join(rows[:1] + rows[1:][::-1]) + "\n")
        self.check("accept_candidate")

    def test_missing_goal(self):
        self.contract["metrics"].append(dict(self.contract["metrics"][1], id="額外目標",
                                             role="goal", min_gain=1))
        self.check("no_gain")

    def test_hard_target(self):
        self.contract["metrics"][1]["target"] = 4
        self.check("reject")

    def test_independent_lock_required(self):
        self.lock()
        code, out = self.cli("check", self.locked, "--baseline", self.old, "--candidate", self.new)
        self.assertEqual((code, out["decision"]), (2, "blocked"))

    def test_overwrite_prevention(self):
        old = self.old / "people.csv"
        before = old.read_bytes()
        self.check("blocked", "--report", old)
        self.assertEqual(old.read_bytes(), before)

    def test_competing_writer(self):
        self.lock()
        with avals.exclusive(avals.progress_path(self.locked)):
            self.check("blocked", lock=False)
        self.assertEqual(self.status()["rounds"], 0)


class FailureEvidence(Base):
    def test_no_cases_before_exit(self):
        self.judge("tests/runner.py", "from price import total\n"
                   "if total([10],50)<0: raise SystemExit('AssertionError: -40 != 0')\n"
                   "import unittest, tests.test_price\nunittest.main(module=tests.test_price)\n")
        self.contract["tests"][1]["cmd"] = ["{python}", "-m", "tests.runner"]
        result = self.check("blocked")
        old = avals.read_json(result["report"])["tests"][1]["baseline"]
        self.assertEqual((old["cases"], old["status"]), (0, "too_few_cases"))

    def test_import_error(self):
        self.write("price.py", "def incomplete(\n", self.old)
        result = self.check("blocked")
        old = avals.read_json(result["report"])["tests"][1]["baseline"]
        self.assertEqual(old["status"], "test_error")

    def test_other_failure(self):
        self.contract["tests"][1]["expected_failure"] = "另一個錯誤"
        self.check("blocked")

    def test_missing_failure_signature(self):
        del self.contract["tests"][1]["expected_failure"]
        self.lock(ok=False)

    def test_same_fix_not_rewarded_twice(self):
        self.check("accept_candidate")
        self.write("notes.txt", "沒有改變行為")
        self.check("no_gain", lock=False)

    def test_unmapped_condition(self):
        self.contract["done_when"]["未檢查的要求"] = ["不存在的 ID"]
        self.lock(ok=False)

    def test_old_schema(self):
        self.contract["schema_version"] = 4
        self.lock(ok=False)

    def test_plan_cycle(self):
        self.contract["plan"] = {"a": ["b"], "b": ["a"]}
        self.lock(ok=False)


class Review(Base):
    example = "article"

    def test_replaced_contract(self):
        r = self.check("blocked")
        p = self.d / "approval.json"
        avals.write_json(p, dict(lock=r["lock"], against=r["against"], candidate=r["candidate"],
                                 approved=["讀起來通順"]))
        self.contract["goal"] = "核對另一項通知"
        self.check("blocked", "--approvals", p)

    def test_legacy_approval(self):
        r = self.check("blocked")
        p = self.d / "approval.json"
        avals.write_json(p, dict(candidate=r["candidate"], approved=["讀起來通順"]))
        self.check("blocked", "--approvals", p, lock=False)

    def test_wrong_reference(self):
        r = self.check("blocked")
        p = self.d / "approval.json"
        avals.write_json(p, dict(candidate=r["candidate"], approved=["讀起來通順"],
                                 lock=r["lock"], against="其他版本"))
        self.check("blocked", "--approvals", p, lock=False)

    def test_approval_alone_does_not_prove_gain(self):
        new = (self.new / "notice.md").read_text(encoding="utf-8")
        self.write("notice.md", new + " ", self.old)
        r = self.check("blocked")
        p = self.d / "approval.json"
        approval = dict(candidate=r["candidate"], approved=["讀起來通順"],
                        lock=r["lock"], against=r["against"])
        avals.write_json(p, approval)
        self.check("no_gain", "--approvals", p, lock=False)
        avals.write_json(p, dict(approval, improved=approval["approved"]))
        self.check("accept_candidate", "--approvals", p, lock=False)


class Dependencies(Base):
    def setUp(self):
        super().setUp()
        self.contract.update(plan={"a": [], "b": ["a"], "c": ["b"], "d": []}, required_tasks=["c"])
        self.state = self.d / "state.json"
        self.rows = []
        for name, deps in self.contract["plan"].items():
            self.write(name, "value")
            known = avals.inspect_tasks({"tasks": self.rows}, self.new)["proofs"]
            self.rows.append(dict(id=name, state="accepted", deps=deps,
                                  evidence={name: avals.file_sha(self.new / name)},
                                  upstream={d: known[d] for d in deps}))
        self.save()

    def save(self):
        self.state.write_text(json.dumps({"tasks": self.rows}), encoding="utf-8")

    def test_refresh_only_parent(self):
        self.write("a", "new input")
        self.rows[0]["evidence"]["a"] = avals.file_sha(self.new / "a")
        self.save()
        result = self.check("blocked", "--state", self.state)["tasks"]
        self.assertEqual(result["accepted"], ["a", "d"])
        self.assertEqual(set(result["stale"]), {"b", "c"})
        self.assertEqual(result["ready"], ["b"])
        for i, dep in [(1, "a"), (2, "b")]:
            self.rows[i]["upstream"][dep] = result["inputs"][self.rows[i]["id"]][dep]["proof"]
            self.save()
            _, result = self.cli("tasks", self.state, "--root", self.new)
        self.check("accept_candidate", "--state", self.state, lock=False)

    def test_detached_parent(self):
        self.rows[1].update(deps=[], upstream={})
        self.save()
        self.check("reject", "--state", self.state)

    def test_missing_snapshot(self):
        self.rows[1].pop("upstream")
        self.save()
        self.check("blocked", "--state", self.state)

    def test_empty_evidence(self):
        self.write("a", "")
        self.rows[0]["evidence"]["a"] = avals.file_sha(self.new / "a")
        self.save()
        self.check("blocked", "--state", self.state)

    def test_adopt_stale_plan(self):
        win = self.check("accept_candidate", "--state", self.state)
        self.rows[0].update(state="pending")
        self.save()
        code, _ = self.cli("adopt", self.locked, "--expect-lock", self.lock_id, "--candidate",
                           self.new, "--expected", win["current"], "--state", self.state)
        self.assertEqual(code, 2)

    def test_handoff(self):
        self.check("accept_candidate", "--state", self.state)
        args = ("status", self.locked, "--expect-lock", self.lock_id, "--state", self.state,
                "--candidate", self.new)
        p = avals.progress_path(self.locked)
        before = p.read_bytes()
        code, out = self.cli(*args)
        self.assertEqual((code, out["matches_best"], out["remaining"]), (0, True, []))
        self.write("a", "replacement")
        code, out = self.cli(*args)
        self.assertEqual((code, out["matches_best"], out["remaining"]), (0, False, ["c"]))
        self.assertEqual(out["tasks"]["accepted"], ["d"])
        self.assertEqual(out["tasks"]["next"], "a")
        self.assertEqual(before, p.read_bytes())

    def test_status_refuses_disconnected_plan(self):
        self.lock()
        self.rows[1].update(deps=[], upstream={})
        self.save()
        code, _ = self.cli("status", self.locked, "--expect-lock", self.lock_id,
                           "--state", self.state, "--candidate", self.new)
        self.assertEqual(code, 2)
