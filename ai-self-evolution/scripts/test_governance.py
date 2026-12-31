"""Synthetic records. None of these IDs are real project evidence."""
import json
from pathlib import Path
import unittest

from governance import inspect, affected

REF = Path(__file__).resolve().parent.parent / "references"


def fixture():
    locked = json.loads((REF / "contract.example.json").read_text(encoding="utf-8"))
    s = json.loads((REF / "state.example.json").read_text(encoding="utf-8"))
    s.update(blockers=[], phase="DECIDE")
    s["tasks"][0].update(state="accepted", evidence="log", outputs={"actual_cost": 0})
    s["milestones"][0].update(evidence="log", blocker=None)
    s["evidence"] = [dict(id="log", source="synthetic.log", fingerprint="example-B")]
    for c in s["core_checks"].values():
        c.update(status="pass", evidence="log")
    s["effects"][0].update(status="verified", score=2, action="retain",
                            basis="synthetic comparison", evidence="log", cost="0 credits")
    s["gate"] = dict(baseline_locked=True, protected=True, improvement_verified=True,
                     tests=[dict(id=k, status="pass", cases=1, exit_code=0, evidence="log")
                            for k in locked["required_tests"]])
    return s, locked


class Tests(unittest.TestCase):
    def setUp(self):
        self.s, self.lock = fixture()

    def check(self, expected="blocked"):
        self.assertEqual(inspect(self.s, self.lock)["decision"], expected)

    def test_ready(self):
        self.assertEqual(inspect(self.s, self.lock)["ready"], ["b", "c"])

    def test_accept(self):
        self.check("accept_candidate")

    def test_affected(self):
        self.assertEqual(affected(self.s["tasks"], ["a"]), ["a", "b"])

    def test_drift(self):
        self.s["contract"]["goal"] = "changed"
        self.check("reject")
        self.assertEqual(inspect(self.s, self.lock)["ready"], [])

    def test_unknown(self):
        self.s["core_checks"] = {}
        self.check()

    def test_negative(self):
        self.s["effects"][0]["score"] = -2
        self.check()

    def test_cycle(self):
        self.s["tasks"][0]["deps"] = ["b"]
        self.check()

    def test_binding(self):
        self.s["tasks"][1]["bindings"] = [{"source": "c", "output": "x", "target": "y"}]
        self.check()

    def test_progress(self):
        self.assertEqual(inspect(self.s, self.lock)["progress"],
                         {"M1": "complete", "M2": "pending"})

    def test_no_evidence(self):
        self.s["tasks"][0]["evidence"] = ""
        self.check()
