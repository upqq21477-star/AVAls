"""Closed teaching workflow. Only forward and copy_report are redundant by definition here."""
import json
import sys
import unittest
from pathlib import Path


def run(values, permission):
    route = json.loads(Path("route.json").read_text(encoding="utf-8"))
    value = None
    checks, messages, copies, delivered = [], [], [], []
    for op in route:
        if op == "compute":
            value = sum(values)
            checks.append(op)
        elif op == "forward":
            messages.append(value)
            value = messages[-1]  # No new data, judgment, or permission.
        elif op == "copy_report":
            copies.append({"total": value})
        elif op == "check":
            if value != sum(values):
                raise ValueError("incorrect result")
            checks.append(op)
        elif op == "authorize":
            checks.append(op)
            if not permission:
                break
        elif op == "deliver":
            checks.append(op)
            delivered.append(value)
        else:
            raise ValueError("unknown instruction")
    return dict(trace=checks, output=delivered, transfers=len(messages), copies=len(copies))


class Controls(unittest.TestCase):
    def test_result_and_controls(self):
        for data in ([3, 7], [], [-3, 1]):
            result = run(data, True)
            self.assertEqual(result["trace"], ["compute", "check", "authorize", "deliver"])
            self.assertEqual(result["output"], [sum(data)])

    def test_no_consent_no_delivery(self):
        self.assertEqual(run([3, 7], False)["output"], [])


if __name__ == "__main__":
    if len(sys.argv) == 1:
        unittest.main()
    else:
        print(run([3, 7], True)[sys.argv[1]])
