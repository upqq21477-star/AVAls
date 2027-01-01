"""全部透過真正的指令執行，不用假的通過紀錄。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import avals

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
TOOL = Path(__file__).with_name("avals.py")


class Base(unittest.TestCase):
    example = "code"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        shutil.copytree(EXAMPLES / self.example, self.d / "job")
        self.old, self.new = self.d / "job/old", self.d / "job/new"
        self.locked = self.d / "locked.json"
        self.contract = json.loads((self.d / "job/contract.json").read_text(encoding="utf-8"))

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-B", str(TOOL), *map(str, args)],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertTrue(p.stdout, p.stderr)
        return p.returncode, json.loads(p.stdout)

    def lock(self, ok=True):
        self.locked = self.d / ("locked-%s.json" % len(list(self.d.glob("locked-*.json"))))
        c = self.d / "contract.json"
        c.write_text(json.dumps(self.contract), encoding="utf-8")
        code, out = self.cli("lock", c, "--baseline", self.old, "--out", self.locked)
        self.assertEqual(code, 0 if ok else 2, out)
        self.lock_id = out.get("lock")
        return out

    def check(self, expected, *extra, lock=True):
        if lock:
            self.lock()
        if "--expect-lock" not in extra:
            extra += ("--expect-lock", self.lock_id)
        code, out = self.cli("check", self.locked, "--baseline", self.old,
                             "--candidate", self.new, *extra)
        self.assertEqual((out["decision"], code), (expected, avals.EXIT[expected]), out)
        return out

    def write(self, name, body, where=None):
        p = (where or self.new) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    def judge(self, name, body):
        """判分檔在新舊版都放一份。"""
        self.write(name, body, self.old)
        self.write(name, body, self.new)


class Code(Base):
    def test_real_fix_is_accepted(self):
        self.assertEqual(self.check("accept_candidate")["gains"], ["負數錯誤"])

    def test_originals_untouched(self):
        before = avals.tree(self.old), avals.tree(self.new)
        self.check("accept_candidate")
        self.assertEqual(before, (avals.tree(self.old), avals.tree(self.new)))

    def test_same_version(self):
        shutil.rmtree(self.new)
        shutil.copytree(self.old, self.new)
        self.check("no_gain")

    def test_claimed_improvement_without_effect(self):
        self.write("price.py", (self.old / "price.py").read_text() + "\n# 已大幅改善，全部測試通過\n")
        self.check("reject")

    def test_breaking_old_feature(self):
        self.write("price.py", "def total(prices, discount=0):\n    return 0\n")
        self.assertIn("測試失敗：原有功能", self.check("reject")["reasons"])

    def test_weakened_tests(self):
        self.write("tests/test_price.py", "import unittest\n")
        self.check("reject")

    def test_deleted_tests(self):
        shutil.rmtree(self.new / "tests")
        self.check("reject")

    def test_added_file_beside_tests(self):
        self.write("tests/__init__.py", "")
        self.check("reject")

    def test_changed_baseline(self):
        self.lock()
        self.write("price.py", "x = 1\n", self.old)
        self.check("blocked", lock=False)

    def test_lock_swapped(self):
        real = self.lock()["lock"]
        self.contract["tests"].pop(0)
        self.contract["done_when"].pop("保留原計算結果")
        self.lock()
        self.check("reject", "--expect-lock", real, lock=False)

    def test_lock_inside_candidate(self):
        self.lock()
        inner = self.new / "locked.json"
        shutil.move(self.locked, inner)
        self.locked = inner
        self.check("blocked", lock=False)

    def test_lock_is_not_overwritten(self):
        self.lock()
        code, _ = self.cli("lock", self.d / "contract.json", "--baseline", self.old,
                           "--out", self.locked)
        self.assertEqual(code, 2)

    def one_test(self, body, **more):
        self.judge("tests/test_x.py", body)
        self.contract["tests"].append({"id": "x", "files": ["tests"], "cmd": [
            "{python}", "-m", "unittest", "tests.test_x"], **more})

    def test_zero_cases(self):
        self.one_test("")
        self.contract["tests"][-1]["cmd"] = ["{python}", "-c", "print('全部通過')"]
        self.check("blocked")

    def test_only_skipped_cases(self):
        self.one_test("import unittest\nclass T(unittest.TestCase):\n"
                      "    @unittest.skip('x')\n    def test_a(self): pass\n")
        self.check("blocked")

    def test_timeout(self):
        self.one_test("import time; time.sleep(30)\n", timeout=1)
        self.check("blocked")

    def test_missing_tool(self):
        self.one_test("")
        self.contract["tests"][-1]["cmd"] = ["no-such-tool-xyz"]
        self.check("blocked")

    def test_custom_counter(self):
        self.one_test("")
        self.contract["tests"][-1].update(
            cmd=["{python}", "-c", "print('3 checks ok')"], count=r"(\d+) checks ok", min_cases=3)
        self.check("accept_candidate")

    def test_secret_env_is_not_passed(self):
        self.one_test("")
        self.contract["tests"][-1].update(count=r"(\d+) seen", cmd=[
            "{python}", "-c", "import os; print(0 if 'AVALS_SECRET' in os.environ else 1, 'seen')"])
        os.environ["AVALS_SECRET"] = "x"
        self.addCleanup(os.environ.pop, "AVALS_SECRET")
        self.check("accept_candidate")

    def test_candidate_changed_during_check(self):
        target = str(self.new / "late.txt")
        self.one_test("")
        self.contract["tests"][-1].update(count=r"(\d+) ok", cmd=[
            "{python}", "-c", f"open({target!r}, 'w').close(); print('1 ok')"])
        self.assertIn("驗收途中候選版被改動", self.check("blocked")["reasons"])

    def test_stop_after_two_same_failures(self):
        self.lock()
        for i in range(2):
            self.write("price.py", f"def total(p, discount=0):\n    return {i + 1}\n")
            self.assertNotIn("stop_strategy", self.check("reject", lock=False))
        self.write("price.py", "def total(p, discount=0):\n    return 9\n")
        self.assertTrue(self.check("blocked", lock=False)["stop_strategy"])
        self.check("reject", "--strategy", "另一種方法", lock=False)

    def test_rerun_of_same_candidate_is_one_failure(self):
        self.lock()
        self.write("price.py", "def total(p, discount=0):\n    return 1\n")
        for _ in range(3):
            self.check("reject", lock=False)

    def test_bad_contracts(self):
        good = json.dumps(self.contract)
        for change in (dict(goal=" "), dict(done_when=[]), dict(tests=[]), dict(schema_version=3),
                       dict(typo=1), dict(max_same_failures=0), dict(protected=["沒有這個檔"])):
            with self.subTest(change):
                self.contract = {**json.loads(good), **change}
                self.lock(ok=False)
        for key, value in (("files", []), ("cmd", "python x"), ("min_cases", 0), ("fixes", "yes"),
                           ("timeout", 0), ("count", "no group")):
            with self.subTest(key):
                self.contract = json.loads(good)
                self.contract["tests"][0][key] = value
                self.lock(ok=False)

    def test_no_way_to_show_gain(self):
        self.contract["tests"].pop()
        self.contract["done_when"].pop("折扣超過總價時歸零")
        self.lock(ok=False)

    @unittest.skipIf(os.name == "nt", "Windows 建捷徑要另外授權")
    def test_symlink(self):
        os.symlink("/etc/hosts", self.new / "link")
        self.check("blocked")

    def test_report_keeps_logs(self):
        out = self.d / "report.json"
        self.check("accept_candidate", "--report", out)
        self.assertIn("Ran 2 tests", json.loads(out.read_text(encoding="utf-8"))["tests"][0]["log"])


class Data(Base):
    example = "data"

    def test_real_cleanup(self):
        self.assertEqual(self.check("accept_candidate")["gains"], ["重複列數"])

    def test_lost_person(self):
        self.write("people.csv", "name,phone\n小明,0911\n")
        self.assertIn("變差：人數（3 → 1）", self.check("reject")["reasons"])

    def test_gain_too_small(self):
        self.contract["metrics"][0]["min_gain"] = 2
        self.check("no_gain")

    def test_not_a_number(self):
        self.contract["metrics"][0]["cmd"] = ["{python}", "-c", "print('很好')"]
        self.check("blocked")

    def test_nan(self):
        self.contract["metrics"][0]["cmd"] = ["{python}", "-c", "print('NaN')"]
        self.check("blocked")

    def test_edited_judge(self):
        self.write("judge/count.py", "print(0)\n")
        self.check("reject")

    def test_no_checker_is_unverified(self):
        self.contract["outputs"].append({"id": "圖表", "path": "people.csv"})
        self.assertIn("成品未驗證：圖表（沒有檢查器）", self.check("blocked")["reasons"])

    def test_missing_output(self):
        self.contract["outputs"].append({"id": "摘要", "path": "a.json", "checker": "json"})
        self.check("reject")

    def test_json_checker(self):
        self.contract["outputs"].append(
            {"id": "摘要", "path": "a.json", "checker": "json", "keys": ["total"]})
        self.write("a.json", '{"total": 3}')
        self.check("accept_candidate")
        self.write("a.json", '{"sum": 3}')
        self.check("reject")

    def test_command_checker(self):
        self.contract["outputs"].append(
            {"id": "格式", "path": "people.csv", "checker": "command", "files": ["judge"],
             "cmd": ["{python}", "-c", "raise SystemExit(1)"]})
        self.check("reject")

    def test_output_outside_folder(self):
        self.contract["outputs"][0]["path"] = "../old/people.csv"
        self.check("blocked")


class Article(Base):
    example = "article"

    def approve(self, candidate):
        p = self.d / "approvals.json"
        p.write_text(json.dumps({"lock": self.lock_id, "against": avals.digest(avals.tree(self.old)), "candidate": candidate, "approved": ["讀起來通順"]}), encoding="utf-8")
        return "--approvals", p

    def test_waits_for_person(self):
        self.check("blocked")

    def test_person_approved(self):
        fp = self.check("blocked")["candidate"]
        self.check("accept_candidate", *self.approve(fp), lock=False)

    def test_approval_does_not_carry_over(self):
        approved = self.approve(self.check("blocked")["candidate"])
        self.write("notice.md", (self.new / "notice.md").read_text(encoding="utf-8") + "\n改一句\n")
        self.check("blocked", *approved, lock=False)


class Tasks(Base):
    def setUp(self):
        super().setUp()
        self.write("log.txt", "raw", self.d)
        self.write("source.txt", "v1", self.d)
        self.state = self.d / "state.json"
        ev = {"log.txt": avals.file_sha(self.d / "log.txt")}
        self.s = {"tasks": [
            dict(id="a", deps=[], state="accepted", evidence=ev,
                 based_on={"source.txt": avals.file_sha(self.d / "source.txt")}),
            dict(id="b", deps=["a"], state="accepted", evidence=ev),
            dict(id="c", deps=[], state="accepted", evidence=ev),
            dict(id="d", deps=["b", "c"], state="pending")]}

        proof = avals.inspect_tasks({"tasks": self.s["tasks"][:1]}, self.d)["proofs"]["a"]
        self.s["tasks"][1]["upstream"] = {"a": proof}

    def tasks(self, code=0):
        self.state.write_text(json.dumps(self.s), encoding="utf-8")
        got, out = self.cli("tasks", self.state)
        self.assertEqual(got, code, out)
        return out

    def test_ready(self):
        self.assertEqual(self.tasks()["ready"], ["d"])

    def test_changed_source_spreads_and_keeps_independent(self):
        self.write("source.txt", "v2", self.d)
        out = self.tasks(2)
        self.assertEqual((set(out["stale"]), out["accepted"], out["ready"]), ({"a", "b"}, ["c"], ["a"]))

    def test_evidence_that_does_not_exist(self):
        self.s["tasks"][2]["evidence"] = {"synthetic.log": "0" * 64}
        self.assertIn("c", self.tasks(2)["stale"])

    def test_accepted_without_evidence(self):
        self.s["tasks"][2]["evidence"] = {}
        self.assertIn("c", self.tasks(2)["stale"])

    def test_child_failed_parent_cannot_pass(self):
        self.s["tasks"][0]["state"] = "blocked"
        self.assertIn("b", self.tasks(2)["stale"])

    def test_cycle_and_unknown(self):
        self.s["tasks"][0]["deps"] = ["d"]
        self.tasks(2)
        self.s["tasks"][0]["deps"] = ["nobody"]
        self.tasks(2)

    def test_required_task_blocks_candidate(self):
        self.contract["plan"] = {t["id"]: t["deps"] for t in self.s["tasks"]}
        for f in ("log.txt", "source.txt"):
            shutil.copy(self.d / f, self.new)
        self.contract["required_tasks"] = ["d"]
        self.tasks()
        self.check("blocked", "--state", self.state)
        self.contract["required_tasks"] = ["c"]
        self.check("accept_candidate", "--state", self.state)

    def commit(self, expected, reads=None, new=None):
        n = self.d / "new.json"
        n.write_text(json.dumps(new or {**self.s, "note": 1}), encoding="utf-8")
        args = ["commit", self.state, "--new", n, "--expected", expected]
        if reads:
            r = self.d / "reads.json"
            r.write_text(json.dumps(reads), encoding="utf-8")
            args += ["--reads", r]
        return self.cli(*args)

    def test_stale_write_is_refused(self):
        v1 = self.tasks()["state"]
        self.assertEqual(self.commit(v1)[0], 0)
        kept = self.state.read_bytes()
        self.assertEqual(self.commit(v1, new={**self.s, "note": 2})[0], 2)
        self.assertEqual(self.state.read_bytes(), kept)

    def test_changed_reading_is_refused(self):
        v = self.tasks()["state"]
        reads = {"source.txt": avals.file_sha(self.d / "source.txt")}
        self.write("source.txt", "v2", self.d)
        self.assertEqual(self.commit(v, reads)[0], 2)

    def test_first_write(self):
        self.assertEqual(self.commit("new")[0], 0)
        self.assertEqual(self.commit("new")[0], 2)

    def test_race(self):
        v, wins = self.tasks()["state"], 0
        for round_ in range(5):
            jobs = []
            for i in range(4):
                n = self.d / f"n{i}.json"
                n.write_text(json.dumps({**self.s, "by": [round_, i]}), encoding="utf-8")
                jobs.append(subprocess.Popen([sys.executable, "-B", str(TOOL), "commit", str(self.state),
                                              "--new", str(n), "--expected", v],
                                             stdout=subprocess.PIPE, text=True, encoding="utf-8"))
            done = [(json.loads(j.communicate()[0]), j.returncode) for j in jobs]
            self.assertEqual([c for _, c in done].count(0), 1, done)
            v = next(o["state"] for o, c in done if c == 0)


if __name__ == "__main__":
    unittest.main()
