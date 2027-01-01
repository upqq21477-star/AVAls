"""Verify the decision, the trial cost and the saved artifact independently."""
import os
from unittest.mock import patch
from unittest import TestCase

import avals
import learning
from test_guard import Guarded


class Auto(Guarded):
    example = "learning"

    def configure(self, duplicates=7, budget=5, challenger="fast"):
        methods = self.contract["learning"]
        methods["max_steps"] = budget
        methods["strategies"][0]["id"] = methods["strategies"][0]["cmd"][-1] = "one"
        methods["strategies"][1]["id"] = methods["strategies"][1]["cmd"][-1] = challenger
        f = self.old/"people.csv"
        f.write_text(f.read_text()+"小明,0911\n"*(duplicates-2))
        self.original = f.read_bytes()
        (self.old/"clean.py").write_text("""from pathlib import Path
import sys
file = Path("people.csv")
lines = file.read_text().splitlines()
if sys.argv[1] == "fast":
    lines = list(dict.fromkeys(lines))
elif sys.argv[1] == "unsafe":
    lines = list(dict.fromkeys(lines))[:-1]
else:
    for i, line in enumerate(lines):
        if line in lines[:i]:
            lines.pop(i)
            break
file.write_text("\\n".join(lines)+"\\n")
""")
        self.lock()
        self.source = self.old

    def trial(self, name, *flags, expected=0):
        dest = self.d/name
        result = self.run_cli("step", "--baseline", self.old, "--source", self.source,
                              "--out", dest, *flags, expected=expected)
        if expected == 0:
            self.source = dest
        return result

    def two(self):
        self.trial("a", "--auto")
        self.trial("b", "--auto")
        return self.run_cli("advise")["auto"]

    def test_deficit_dominant_challenger(self):
        self.configure()
        plan = self.two()
        self.assertEqual(("compare", 2, 5), (plan["action"], plan["slots"], plan["forecast"]["estimated_trials"]))
        self.assertIsNone(plan["challenger_gain"])
        self.assertEqual(plan, self.run_cli("advise")["auto"])
        result = self.trial("c", "--auto")
        self.assertEqual(result["comparison"]["selected"], "fast")
        self.assertEqual(avals.read_json(result["report"])["auto"], plan)
        self.assertEqual((self.old/"people.csv").read_bytes(), self.original)
        self.assertEqual((self.source/"people.csv").read_text().splitlines(),
                         list(dict.fromkeys(self.original.decode().splitlines())))
        end = self.run_cli("advise")
        self.assertEqual((end["stop"], end["used"], end["auto"]["slots"]), ("target_reached", 4, 0))
        self.trial("d", "--auto", expected=2)

    def test_default_stays_single(self):
        self.configure()
        self.assertEqual(self.two()["action"], "compare")
        self.assertNotIn("comparison", self.trial("c"))
        self.assertEqual(self.run_cli("advise")["used"], 3)

    def test_exact_budget_stays_single(self):
        self.configure(duplicates=5)
        self.assertEqual(self.two()["reason"], "on_track")
        self.assertNotIn("comparison", self.trial("c", "--auto"))
        self.trial("d", "--auto")
        self.assertEqual(self.run_cli("advise")["auto"]["reason"], "one_slot")
        self.trial("e", "--auto")
        self.assertEqual(self.run_cli("advise")["stop"], "target_reached")

    def test_unsafe_challenger_does_not_win(self):
        self.configure(challenger="unsafe")
        self.two()
        result = self.trial("c", "--auto")
        self.assertEqual(result["comparison"]["selected"], "one")
        self.assertEqual(result["comparison"]["arms"][1]["decision"], "reject")
        self.assertIn("小美,", (self.source/"people.csv").read_text().splitlines())
        self.assertEqual(self.run_cli("advise")["auto"]["reason"], "comparison_already_used")

    def test_tie_is_not_an_improvement(self):
        self.configure(challenger="same")
        self.two()
        result = self.trial("c", "--auto")
        self.assertEqual(result["comparison"]["reason"], "tie")
        self.assertEqual(self.run_cli("advise")["used"], 4)
        self.assertNotIn("same", self.run_cli("advise")["auto"]["evidence"])

    def test_manual_flags_conflict_before_charge(self):
        self.configure()
        for flag in (["--compare"], ["--use-alternative"], ["--reviewed-retry", "x"]):
            self.trial("conflict", "--auto", *flag, expected=2)
        self.assertEqual(self.run_cli("advise")["used"], 0)

    def test_auto_cannot_authorize_replay(self):
        self.contract["env_allow"] = ["AVALS_AUTO_PHASE"]
        self.source = self.old
        self.lock()
        self.trial("bad", "--auto", expected=3)
        with patch.dict(os.environ, AVALS_AUTO_PHASE="changed"):
            plan = self.run_cli("advise")["auto"]
            self.assertEqual((plan["action"], plan["evidence"]), ("review", {}))
            self.trial("retry", "--auto", expected=2)
            self.assertEqual(self.run_cli("advise")["used"], 1)

    def test_receipt_changes_block_auto(self):
        self.configure()
        result = self.trial("a", "--auto")
        with open(result["report"], "a") as f:
            f.write(" ")
        self.trial("b", "--auto", expected=2)
        self.assertFalse((self.d/"b").exists())


class Forecast(TestCase):
    def setUp(self):
        self.plan = dict(next="a", remaining=4, stop=None, retry_review=None, source=3,
                         exploration=dict(strategy="b", suggest_compare=True))
        self.contract = dict(learning=dict(until={"m": 10}), metrics=[dict(id="m", better="higher")])
        self.rows = [dict(strategy="a", decision="accept_candidate", against=i, candidate=i+1,
                          deferred="b", measured={"m": dict(best=old, new=new)})
                     for i, old, new in [(1, 0, 2), (2, 2, 3)]]

    def decide(self, pair=False, interrupted=False):
        return learning.decide(self.plan, self.rows, self.contract, prior_pair=pair, interrupted=interrupted)

    def test_discount_and_expiry_change_decision(self):
        self.assertEqual(self.decide()["reason"], "recent_pace_still_feasible")
        self.rows.insert(0, dict(strategy="a", decision="reject", against=0))
        self.assertEqual(self.decide()["action"], "compare")
        for i in range(4):
            self.rows.insert(1, dict(strategy="z", decision="no_gain", against=10+i))
        self.assertEqual(self.decide()["action"], "single")
        self.assertEqual(self.decide()["evidence"]["a"]["rejects"], 0)

    def test_ignore_unknown_and_tied(self):
        self.rows.extend(dict(strategy="b", decision=d, against=2) for d in ("blocked", "not_selected"))
        self.assertEqual(list(learning.recent_evidence(self.rows)), ["a"])

    def test_same_input_gets_same_weight(self):
        self.rows.insert(0, dict(strategy="z", decision="reject", against=1))
        self.assertEqual(self.decide()["evidence"]["z"]["weight"], 4)

    def test_manual_change_breaks_chain(self):
        self.rows[1]["against"] = 55
        self.assertEqual(self.decide()["reason"], "discontinuous_history")

    def test_incomplete_metric(self):
        self.rows[-1]["measured"] = {}
        self.assertEqual(self.decide()["reason"], "missing_measurement")

    def test_multiple_goals(self):
        self.contract["learning"]["until"]["other"] = 4
        self.assertEqual(self.decide()["reason"], "multiple_goals")

    def test_interruption_and_pair(self):
        self.assertEqual(self.decide(interrupted=True)["reason"], "interruption_history")
        self.assertEqual(self.decide(pair=True)["reason"], "comparison_already_used")
