"""Exercise the CLI through real receipts and separate output directories."""
import os
from unittest.mock import patch
import avals
from test_guard import Guarded


class Continuity(Guarded):
    example = "learning"

    def step(self, source, dest, *flags, expected=0):
        return self.run_cli("step", "--source", source, "--baseline", self.old,
                            "--out", self.d/dest, *flags, expected=expected)

    def test_switch_without_erasing_failure(self):
        self.contract["env_allow"] = ["AVALS_REVIEW_ENV"]
        with patch.dict(os.environ, AVALS_REVIEW_ENV="a"):
            self.lock()
            self.step(self.old, "bad", expected=3)
            self.step(self.old, "better")
        with patch.dict(os.environ, AVALS_REVIEW_ENV="b"):
            p = self.run_cli("advise")
            self.assertEqual((2, "dedupe", None), (p["excluded_steps"], p["retry_alternative"], p["exploration"]))
            self.step(self.d/"better", "pair", "--compare", "--use-alternative", expected=2)
            self.step(self.d/"better", "replay", expected=2)
            self.assertEqual(2, self.run_cli("advise")["used"])
            r = self.step(self.d/"better", "clean", "--use-alternative")
            self.assertEqual(p["retry_review"], avals.read_json(r["report"])["avoided_retry"])
            p = self.run_cli("advise")
            self.assertEqual((3, "target_reached", None), (p["used"], p["stop"], p["retry_alternative"]))

    def test_normal_run_cannot_force_switch(self):
        self.lock()
        self.step(self.old, "new", "--use-alternative", expected=2)
        self.assertEqual(0, self.run_cli("advise")["used"])

    def setup_winner(self, budget):
        self.contract["learning"]["max_steps"] = budget
        cleaner = self.old/"clean.py"
        cleaner.write_text(cleaner.read_text().replace('if sys.argv[1] == "drop-last":', 'if False:'))
        with (self.old/"people.csv").open("a") as f:
            f.write("小明,0911\n"*3)
        self.lock()

    def test_warning_on_distinct_sources_only(self):
        self.setup_winner(8)
        self.step(self.old, "one")
        for _ in range(2):
            signal = self.run_cli("advise")["exploration"]
            self.assertEqual((1, False), (signal["deferred_sources"], signal["suggest_compare"]))
        self.step(self.d/"one", "two")
        plan = self.run_cli("advise")
        self.assertEqual(plan["exploration"], dict(strategy="dedupe", deferred_sources=2, suggest_compare=True))
        self.assertEqual(2, plan["used"])
        self.step(self.d/"two", "pair", "--compare")
        self.assertIsNone(self.run_cli("advise")["exploration"])

    def test_no_signal_when_compare_exceeds_budget(self):
        self.setup_winner(3)
        self.step(self.old, "one")
        self.step(self.d/"one", "two")
        self.assertIsNone(self.run_cli("advise")["exploration"])
