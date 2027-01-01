"""Offline verification using ephemeral test identities only."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import review


def sample():
    score = dict(batches=2, steps=3, rejects=1)
    return dict(training=score.copy(), **{m: dict(cases={k: score.copy() for k in review.CASES})
                                        for m in review.MODES})


class Performance(unittest.TestCase):
    def test_hidden_loss_with_same_total(self):
        data = sample()
        data["experience"]["cases"]["similar"]["steps"] += 1
        data["experience"]["cases"]["light"]["steps"] -= 1
        result = review.compare(sample(), data)
        self.assertEqual(*result["totals"].values())
        self.assertEqual(result["regressions"], [dict(case="experience/similar", field="steps", old=3, new=4)])

    def test_regression_in_quality_rejections_and_training(self):
        old, new = sample(), sample()
        old["compare"]["cases"]["heavy"]["batches"] = 1
        new["local"]["cases"]["tie"]["rejects"] = 2
        new["training"]["steps"] = 4
        self.assertEqual({x["field"] for x in review.compare(old, new)["regressions"]}, set(review.SCORES))

    def test_missing_case_or_unknown_value(self):
        for x in (None, False, -1, 1.5):
            new = sample()
            new["local"]["cases"]["tie"]["rejects"] = x
            with self.assertRaises(ValueError):
                review.compare(sample(), new)
        del new["local"]["cases"]["tie"]
        with self.assertRaises(ValueError):
            review.compare(sample(), new)

    def test_fewer_rejections_allowed(self):
        data = sample()
        data["compare"]["cases"]["heavy"]["rejects"] = 0
        self.assertFalse(review.compare(sample(), data)["regressions"])


class Owner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.tool = self.d/"trusted/review.py"
        self.tool.parent.mkdir()
        shutil.copyfile(review.SELF, self.tool)
        self.report = self.d/"report"
        self.sig = self.d/"report.sig"
        self.allowed = self.tool.with_name("allowed_signers")
        self.key = self.generate("test")
        self.allowed.write_text("avals-owner "+(self.d/"test.pub").read_text())
        bindings = {}
        for name in ("baseline", "candidate"):
            path = self.d/name
            path.mkdir()
            (path/"never_run.py").write_text("raise RuntimeError() # "+name)
            bindings[name] = review.fingerprint(review.manifest(path))
        # Synthetic evidence for signature protocol tests, never published as a release.
        logs = {k: dict(code=0) for k in ("guard", "baseline", "candidate", "lock", "better",
                                         "upgrade", "clean", "end")}
        logs.update(rejected=dict(code=3), unreviewed=dict(code=2))
        audit = dict(decision="pass", checks=["error_learning", "iteration", "optimization", "policy_gain"])
        tests = dict(count=161, skipped=0, ids=list(range(161)))
        logs["guard"]["stdout"] = json.dumps(dict(bindings, decision="pass", tests=161,
            audit=dict(code=0, stdout=json.dumps(audit)), regression=dict(code=0, stdout=json.dumps(tests))))
        rows = dict(lock=dict(lock="test"), rejected=dict(decision="reject", report="old.json"),
                    better=dict(decision="accept_candidate"), unreviewed=dict(reasons=["retry_review"]),
                    upgrade=dict(used=2, excluded_steps=2, remaining=2, next="drop-last",
                                 retry_alternative="dedupe", retry_review=dict(
                                     failures={"drop-last": dict(report="old.json")})),
                    clean=dict(decision="accept_candidate", strategy="dedupe"),
                    end=dict(used=3, remaining=1, stop="target_reached"))
        for k, data in rows.items():
            logs[k]["stdout"] = json.dumps(data)
        for name in bindings:
            logs[name]["stdout"] = json.dumps(sample())
        self.data = dict(bindings, reviewer=review.sha(self.tool.read_bytes()), schema=review.NS,
                         decision="awaiting_review", runs=logs, performance=review.compare(sample(), sample()))

    def generate(self, name):
        file = self.d/name
        subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", file], check=True)
        return file

    def sign(self, key=None, ns=review.NS):
        self.report.write_text(json.dumps(self.data))
        subprocess.run(["/usr/bin/ssh-keygen", "-q", "-Y", "sign", "-f", key or self.key,
                        "-n", ns, self.report], check=True)

    def check(self, expected="blocked"):
        p = subprocess.run([sys.executable, "-I", "-B", self.tool, "verify", "--baseline", self.d/"baseline",
                            "--candidate", self.d/"candidate", "--report", self.report, "--signature", self.sig],
                           capture_output=True, text=True)
        self.assertEqual(0 if expected == "approved" else 2, p.returncode, p.stdout+p.stderr)
        self.assertEqual(expected, json.loads(p.stdout)["decision"])

    def test_signature_and_tree(self):
        self.sign()
        self.check("approved")
        (self.d/"candidate/new").write_text("changed")
        self.check()

    def test_changed_baseline(self):
        self.sign()
        (self.d/"baseline/never_run.py").write_text("changed")
        self.check()

    def test_unsigned_and_missing_signers(self):
        self.report.write_text(json.dumps(self.data))
        self.check()
        self.sign()
        self.allowed.unlink()
        self.check()

    def test_wrong_signer(self):
        self.sign(self.generate("other"))
        self.check()

    def test_wrong_purpose(self):
        self.sign(ns="other")
        self.check()

    def test_report_reformatted(self):
        self.sign()
        self.report.write_text(self.report.read_text()+"\n")
        self.check()

    def test_signed_block_cannot_pass(self):
        self.data["decision"] = "blocked"
        self.sign()
        self.check()

    def test_missing_migration(self):
        del self.data["runs"]["upgrade"]
        self.sign()
        self.check()

    def test_signed_regression_cannot_pass(self):
        bad = sample()
        bad["compare"]["cases"]["heavy"]["steps"] += 1
        self.data["runs"]["candidate"]["stdout"] = json.dumps(bad)
        self.data["performance"] = review.compare(sample(), bad)
        self.sign()
        self.check()
