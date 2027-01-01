"""Run the actual CLI on two independent copies and verify the recorded decisions."""
from fractions import Fraction
import os
from unittest import TestCase
from unittest.mock import patch

import avals
import learning
import test_auto
from test_guard import Guarded


class Repeat(Guarded):
    example = "learning"
    configure = test_auto.Auto.configure
    trial = test_auto.Auto.trial
    two = test_auto.Auto.two

    def prior(self, name="same", manual=False):
        self.configure(challenger=name)
        self.two()
        self.recorded = self.trial("pair", "--compare" if manual else "--auto")
        return ("--prior-lock", self.locked, "--expect-prior", self.lock_id)

    def restart(self):
        self.lock()
        self.source = self.old
        self.trial("d", "--auto")
        self.trial("e", "--auto")

    def test_tie_and_no_delayed_charge(self):
        prior = self.prior()
        self.restart()
        plan = self.run_cli("advise", *prior)["auto"]
        self.assertEqual(plan["reason"], "prior_no_benefit")
        self.assertEqual(plan["prior"]["pair"], self.recorded["comparison"]["id"])
        r = self.trial("f", "--auto", *prior)
        self.assertEqual(avals.read_json(r["report"])["auto"], plan)
        next_plan = self.run_cli("advise")
        self.assertEqual(next_plan["used"], 3)
        self.assertEqual(next_plan["auto"]["reason"], "exploration_declined")
        self.assertEqual(next_plan["auto"]["forecast"]["samples"], 1)
        self.assertNotIn("comparison", self.trial("g", "--auto"))
        self.trial("h", "--auto")
        self.assertEqual(self.run_cli("advise")["used"], 5)

    def test_decline_rejected_and_preserve_manual_option(self):
        prior = self.prior("unsafe")
        self.restart()
        r = self.trial("f", "--auto", *prior)
        self.assertEqual(r["auto"]["reason"], "prior_rejected")
        self.assertNotIn("comparison", r)
        self.assertEqual(self.trial("g", "--compare")["comparison"]["arms"][1]["decision"], "reject")

    def test_challenger_must_win_again(self):
        prior = self.prior("fast")
        self.restart()
        r = self.trial("f", "--auto", *prior)
        self.assertEqual(r["auto"]["prior"]["status"], "recheck_winner")
        self.assertNotEqual(r["comparison"]["id"], self.recorded["comparison"]["id"])
        self.assertEqual(self.run_cli("advise")["used"], 4)

    def test_different_source(self):
        prior = self.prior()
        self.restart()
        self.trial("f")
        r = self.run_cli("advise", *prior)["auto"]
        self.assertEqual((r["action"], r["prior"]["status"]), ("compare", "not_applicable"))

    def test_changed_baseline(self):
        prior = self.prior()
        with (self.old/"people.csv").open("a") as f:
            f.write("小明,0911\n")
        self.restart()
        self.assertEqual(self.run_cli("advise", *prior)["auto"]["prior"]["status"], "not_applicable")

    def test_different_runtime(self):
        self.contract["env_allow"] = ["AVALS_TEST_ENV"]
        with patch.dict(os.environ, AVALS_TEST_ENV="old"):
            prior = self.prior()
        with patch.dict(os.environ, AVALS_TEST_ENV="new"):
            self.restart()
            self.assertEqual(self.run_cli("advise", *prior)["auto"]["prior"]["status"], "not_applicable")

    def test_manual_evidence_excluded(self):
        prior = self.prior(manual=True)
        self.restart()
        self.assertEqual(self.run_cli("advise", *prior)["auto"]["action"], "compare")

    def test_require_separate_identifiers_and_authorization(self):
        prior = self.prior()
        self.trial("fail", "--auto", *prior, expected=2)
        self.restart()
        for flags in (prior[:-2], prior[2:], (*prior[:-1], "wrong")):
            self.trial("fail", "--auto", *flags, expected=2)
        self.trial("fail", *prior, expected=2)
        self.assertFalse((self.d/"fail").exists())
        self.assertEqual(self.run_cli("advise")["used"], 2)

    def test_corrupt_report_stops_before_reservation(self):
        prior = self.prior()
        self.restart()
        with open(self.recorded["report"], "a") as f:
            f.write(" ")
        self.trial("fail", "--auto", *prior, expected=2)
        self.assertEqual(self.run_cli("advise")["used"], 2)

    def test_missing_external_marker(self):
        prior = self.prior()
        marker = avals.ledger_file(avals.open_lock(self.locked))
        self.restart()
        marker.rename(self.d/"held")
        self.trial("fail", "--auto", *prior, expected=2)
        self.assertEqual(self.run_cli("advise")["used"], 2)


class Pace(TestCase):
    def row(self, source, gain, expected=2):
        return dict(against=source, strategy="s", decision="accept_candidate",
                    automatic=dict(action="single", primary="s", forecast=dict(goal="x", base_gain=expected)),
                    measured={"x": dict(best=10, new=10-gain)})

    def adjust(self, *rows):
        return learning.calibrate(rows, "s", "x", -1, Fraction(2))

    def test_caps_and_direction(self):
        self.assertEqual(self.adjust(self.row(1, 9), self.row(2, 9)), (3, 7, 2))
        self.assertEqual(self.adjust(self.row(1, 1, 20), self.row(2, 1, 20)), (1, -19, 2))
        self.assertEqual(self.adjust(self.row(1, 1), self.row(2, 1.5)), (1.25, -0.75, 2))

    def test_lone_jump_and_reset_do_not_change_pace(self):
        jump = self.row(1, 7)
        self.assertEqual(self.adjust(jump), (2, 5, 1))
        self.assertEqual(self.adjust(jump, self.row(2, 2)), (2, 2.5, 2))

    def test_alternating_errors_do_not_change_pace(self):
        self.assertEqual(self.adjust(self.row(1, 4), self.row(2, 1), self.row(3, 4)), (2, 1, 3))

    def test_recent_distinct_only(self):
        rows = [self.row(i, 3) for i in range(3)]
        self.assertEqual(self.adjust(self.row(-1, 100), *rows, rows[-1]), (3, 1, 3))
        self.assertEqual(self.adjust(*rows, *(dict(self.row(i, 2), automatic=None)
                                              for i in range(3, 9))), (2, None, 0))

    def test_ignore_pairs_unknown_and_other_methods(self):
        r = self.row(1, 4)
        for change in (dict(decision="blocked"), dict(pair_id="p"), dict(strategy="t"),
                       dict(automatic=None), dict(measured={})):
            self.assertEqual(self.adjust(dict(r, **change)), (2, None, 0))
        self.assertEqual(self.adjust(dict(r, decision="reject")), (2, -2, 1))

    def test_correction_changes_cost_decision(self):
        plan = dict(next="s", remaining=3, stop=None, retry_review=None, source=3,
                    exploration=dict(strategy="b", suggest_compare=True))
        rows = [dict(self.row(i, 2, 1), candidate=i+1, deferred="b",
                     measured={"x": dict(best=2*i, new=2*i+2)}) for i in (1, 2)]
        contract = dict(learning=dict(until={"x": 14}), metrics=[dict(id="x", better="higher")])
        def decide():
            return learning.decide(plan, rows, contract, prior_pair=False, interrupted=False)
        self.assertEqual(decide()["forecast"]["estimated_trials"], 3)
        self.assertEqual(decide()["action"], "single")
        for row in rows:
            row.pop("automatic")
        self.assertEqual(decide()["action"], "compare")
