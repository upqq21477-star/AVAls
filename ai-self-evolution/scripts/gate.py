"""Low-level test check only. Never grants permission to deploy."""
import json
import sys


def passed(test):
    evidence = test.get("evidence")
    return (test.get("status") == "pass"
            and type(test.get("cases")) is int and test["cases"] > 0
            and type(test.get("exit_code")) is int and test["exit_code"] == 0
            and isinstance(evidence, str) and bool(evidence.strip()))


def decide(record):
    if not isinstance(record, dict):
        return "blocked"
    if record.get("protected") is False:
        return "reject"
    tests = record.get("tests")
    if not isinstance(tests, list) or not tests:
        return "blocked"
    if any(isinstance(t, dict) and t.get("status") == "fail" for t in tests):
        return "reject"
    if record.get("baseline_locked") is not True or record.get("protected") is not True:
        return "blocked"
    if not all(isinstance(t, dict) and passed(t) for t in tests):
        return "blocked"
    if record.get("improvement_verified") is False:
        return "no_gain"
    return "accept_candidate" if record.get("improvement_verified") is True else "blocked"


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        print(decide(json.load(f)))
