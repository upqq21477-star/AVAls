"""Replay four synthetic jobs. Each independent run has its own five-slot budget."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auto import run


def repeat(work, repo):
    tool = repo/"ai-self-evolution/scripts/avals.py"
    ledger, old, lock = work/"ledger", work/"old", work/"second.json"
    # In this disposable benchmark the sole checkpoint identifies the first run.
    marker, = ledger.glob("*.json")
    prior = ("--prior-lock", work/"lock.json", "--expect-prior", marker.stem)
    original = (old/"people.csv").read_bytes()
    before = marker.read_bytes()

    def call(*args):
        p = subprocess.run([sys.executable, "-B", tool, *args], check=True, cwd=work,
                           env=dict(PATH=os.defpath, HOME=str(work), AVALS_LEDGER_DIR=str(ledger)),
                           capture_output=True, timeout=60, encoding="utf-8")
        return json.loads(p.stdout)

    key = call("lock", work/"contract.json", "--baseline", old, "--out", lock)["lock"]
    session = lock, "--expect-lock", key
    source, spent, history = old, 0, []
    for i in range(5):
        dest = work/f"second-{i}"
        plan = call("advise", *session, *prior)
        result = call("step", *session, "--source", source, "--baseline", old, "--out", dest,
                      "--auto", *prior)
        pair = result.get("comparison")
        spent += len(pair["arms"]) if pair else 1
        lines = (dest/"people.csv").read_bytes().splitlines()
        remaining = len(lines)-len(set(lines))
        if (plan["auto"] != result["auto"] or result["decision"] != "accept_candidate"
                or set(lines) != set(original.splitlines()) or (old/"people.csv").read_bytes() != original
                or marker.read_bytes() != before or spent > 5):
            raise ValueError("Plan, content, checkpoint or budget violation")
        history.append(dict(used=spent, duplicates=remaining, selected=result["strategy"],
                            auto=result["auto"], comparison=pair))
        source = dest
        if spent == 5 or remaining == 0:
            break
    end = call("advise", *session)
    if end["used"] != spent or end["stop"] != ("target_reached" if remaining == 0 else "step_limit"):
        raise ValueError("Receipt disagrees with measured outcome")
    return dict(used=spent, duplicates=remaining, reached=remaining == 0, history=history)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    args = p.parse_args()
    base, candidate = args.baseline.resolve(), args.candidate.resolve()
    fixture = base/"examples/learning"
    results = {}
    for n, name, expected in [(7, "fast", (4, 0)), (5, "fast", (5, 0)),
                              (7, "same", (5, 2)), (7, "unsafe", (5, 2))]:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as ref:
            control = run(Path(ref), fixture, base, n, name, True)
            first = run(Path(tmp), fixture, candidate, n, name, True)
            repeated = repeat(Path(tmp), candidate)
            if (any(control[k] != first[k] for k in ("used", "duplicates", "reached"))
                    or (repeated["used"], repeated["duplicates"]) != expected):
                raise ValueError(f"Unexpected outcome for {n}-{name}")
            results[f"{n}-{name}"] = dict(control=control, first=first, repeated=repeated)
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
