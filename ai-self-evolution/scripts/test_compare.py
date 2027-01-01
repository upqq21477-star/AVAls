"""Compare outputs and accounting across independent CLI processes."""
import os
import unittest
from pathlib import Path

import avals
import learning
import test_transfer
from test_avals import Base


class Pair(Base):
    example = "tuning"
    run_job = test_transfer.Transfer.run_job
    step = test_transfer.Transfer.step
    train = test_transfer.Transfer.train
    project = test_transfer.Transfer.project
    verify = test_transfer.Transfer.verify
    export = test_transfer.Transfer.export

    def setUp(self):
        super().setUp()
        self.summary = self.d/"experience.json"
        self.original = self.old

    def pair(self, output="out", expected=0, hint=()):
        return self.step(output, expected, (*hint, "--compare"))

    def test_negative_transfer_both_pass(self):
        self.train()
        self.project("light", [2]*5)
        offer = self.run_job("advise", *self.hint)
        self.assertEqual(offer["alternative"], dict(kind="transfer", strategy="batch@5"))
        result = self.pair(hint=self.hint)
        comp = result["comparison"]
        self.assertEqual((comp["transfer_effect"], comp["reason"]), ("negative", "dominance"))
        self.assertEqual(comp["experience_sha256"], self.hint[-1])
        self.assertEqual([r["metrics"]["batches"] for r in comp["arms"]], [2, 1])
        self.assertEqual(comp["selected"], "batch@5")
        self.verify("out", [2]*5, 5)
        self.assertEqual(result["best"], avals.digest(avals.tree(self.d/"out")))
        self.assertEqual(result["baseline"], result["current"])
        info = self.run_job("advise")
        self.assertEqual(info["last_comparison"], comp)
        self.assertEqual((info["stop"], info["used"], info["remaining"]), ("target_reached", 2, 3))
        self.assertEqual(info["benefit"]["outcomes"]["not_selected"], 1)
        self.assertEqual(info["benefit"]["wins"], 1)
        self.assertAlmostEqual(info["benefit"]["seconds"], comp["measured_seconds"], places=4)
        self.assertEqual(self.export(output=self.d/"light.json")["observations"], 1)
        adopted = self.run_job("adopt", "--candidate", self.d/"out", "--expected", result["baseline"])
        self.assertEqual(adopted["current"], result["candidate"])

    def test_positive_transfer(self):
        self.train()
        weights = [3,4]*3
        self.project("similar", weights)
        result = self.pair(hint=self.hint)
        self.verify("out", weights, 3)
        comp = result["comparison"]
        self.assertEqual(comp["transfer_effect"], "positive")
        self.assertEqual(comp["reason"], "only_one_passed")
        self.assertEqual(comp["arms"][1]["decision"], "reject")
        self.assertEqual(self.run_job("advise")["benefit"]["outcomes"]["reject"], 1)
        self.assertEqual(self.export(output=self.d/"again.json")["observations"], 2)

    def test_tie_not_called_gain(self):
        self.train()
        self.project("tie", [2]*6)
        comp = self.pair(hint=self.hint)["comparison"]
        self.assertEqual((comp["transfer_effect"], comp["selected"]), ("tie", "batch@3"))
        self.verify("out", [2]*6, 3)

    def test_both_rejected_then_smaller(self):
        self.train()
        self.project("heavy", [6]*4)
        comp = self.pair(expected=3, hint=self.hint)["comparison"]
        self.assertEqual((comp["transfer_effect"], comp["selected"]), ("unknown", None))
        self.assertFalse((self.d/"out").exists())
        info = self.run_job("advise")
        self.assertEqual((info["used"], info["benefit"]["wins"]), (2, 0))
        self.assertEqual(info["source"], info["current"])
        self.assertEqual(info["next"], "batch@2")
        self.step("smaller")
        self.verify("smaller", [6]*4, 2)

    def test_no_automatic_extra_step(self):
        self.lock()
        self.step("one", 3)
        info = self.run_job("advise")
        self.assertEqual(info["used"], 1)
        self.assertIsNone(info["last_comparison"])
        self.assertEqual(info["next"], "batch@3")

    def test_explore_after_rejection(self):
        self.lock()
        self.step("one", 3)
        info = self.run_job("advise")
        self.assertEqual(info["alternative"], dict(kind="explore", strategy="batch@4"))
        comp = self.pair()["comparison"]
        self.assertEqual(comp["kind"], "explore")
        self.assertEqual(comp["transfer_effect"], "unknown")
        self.verify("out", [4]*6, 3)
        info = self.run_job("advise")
        self.assertEqual(info["used"], 3)
        self.assertIsNone(info["alternative"])
        self.pair("after", 2)

    def test_exploration_can_replace_reused_winner(self):
        self.contract["learning"].pop("ranges")
        self.contract["learning"]["strategies"] = [
            {"id": f"s{n}", "cmd": ["{python}", "tune.py", str(n)], "files": ["tune.py"]}
            for n in (2, 3)]
        self.lock()
        first = self.step("first")
        self.assertEqual(self.run_job("advise")["next"], "s2")
        out = self.run_job("step", "--compare", "--baseline", self.old, "--source", self.d/"first",
                           "--out", self.d/"final")
        self.assertEqual((out["against"], out["strategy"]), (first["candidate"], "s3"))
        self.verify("final", [4]*6, 3)
        self.assertEqual(self.run_job("advise")["benefit"]["outcomes"]["no_gain"], 1)

    def test_budget_before_writes(self):
        self.contract["learning"]["max_steps"] = 1
        self.lock()
        self.assertIsNone(self.run_job("advise")["alternative"])
        self.pair(expected=2)
        self.assertEqual(self.run_job("advise")["used"], 0)
        self.assertFalse((self.d/"out").exists())

    def test_no_comparator(self):
        self.contract["learning"]["ranges"]["batch"]["min"] = 5
        self.lock()
        self.pair(expected=2)
        self.assertEqual(self.run_job("advise")["used"], 0)

    def test_blocked_first_stops_before_second(self):
        self.write("tune.py", "raise SystemExit(1)", self.old)
        self.lock()
        out = self.pair(expected=2)
        self.assertEqual(len(out["comparison"]["arms"]), 1)
        self.assertEqual(self.run_job("advise")["used"], 1)
        self.export(2)

    def test_blocked_second_cannot_promote_first(self):
        self.write("jobs.json", "[2,2,2,2,2]", self.old)
        script = (self.old/"tune.py").read_text()
        self.write("tune.py", script+"\nif sys.argv[1]=='4': raise SystemExit(1)\n", self.old)
        self.lock()
        result = self.pair(expected=2)
        self.assertEqual(result["best"], result["baseline"])
        self.assertEqual(result["comparison"]["arms"][0]["decision"], "accept_candidate")
        self.assertFalse((self.d/"out").exists())
        info = self.run_job("advise")
        self.assertEqual(info["benefit"]["outcomes"]["blocked"], 2)
        self.assertEqual(info["remaining"], 3)
        self.export(2)

    @unittest.skipIf(os.name == "nt", "symlink support")
    def test_interrupted_second_keeps_both_slots(self):
        script = (self.old/"tune.py").read_text()
        self.write("tune.py", script+"\nif sys.argv[1]=='4': Path('bad').symlink_to('tune.py')\n", self.old)
        self.lock()
        self.pair(expected=2)
        info = self.run_job("advise")
        self.assertEqual((info["used"], info["stop"]), (2, "interrupted"))
        self.run_job("resolve", "--pending", info["pending"]["id"], "--note", "checked")
        self.assertEqual(self.run_job("advise")["remaining"], 3)

    def test_corrupt_companion_stops_adoption(self):
        self.write("jobs.json", "[2,2,2,2,2]", self.old)
        self.lock()
        result = self.pair()
        path = avals.progress_path(self.locked)
        book = avals.read_json(path)
        report = Path(str(path)+".reports")/book["attempts"][0]["report"]
        report.write_text("{}")
        self.run_job("advise", expected=2)
        self.run_job("adopt", "--candidate", self.d/"out", "--expected", result["baseline"], expected=2)
        self.export(2)
        self.assertEqual(avals.read_json(path)["current"], result["baseline"])

    def test_missing_companion(self):
        self.write("jobs.json", "[2,2,2,2,2]", self.old)
        self.lock()
        self.pair()
        path = avals.progress_path(self.locked)
        book = avals.read_json(path)
        book["attempts"].pop(0)
        avals.write_json(path, book)
        self.run_job("advise", expected=2)


class Scoring(unittest.TestCase):
    metric = [dict(id="quality", better="higher", min_gain=2),
              dict(id="cost", better="lower", role="guard")]

    def point(self, quality, cost, old=0):
        return dict(decision="accept_candidate", metrics=[
            dict(id="quality", old=old, best=old, new=quality),
            dict(id="cost", old=10, best=10, new=cost)])

    def test_guard_tradeoff(self):
        self.assertEqual(learning.compare(self.point(4, 2), self.point(7, 3), self.metric), (0, "tradeoff"))

    def test_higher_wins(self):
        self.assertEqual(learning.compare(self.point(4, 3), self.point(6, 3), self.metric), (1, "dominance"))

    def test_min_gain(self):
        self.assertEqual(learning.compare(self.point(4, 3), self.point(5, 3), self.metric),
                         (0, "no_material_gain"))

    def test_baseline_drift(self):
        self.assertEqual(learning.compare(self.point(4, 2), self.point(7, 2, 1), self.metric),
                         (None, "unstable_baseline"))
