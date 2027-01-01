"""Compare old default, new default and new --auto on identical temporary inputs.
Only run trusted code. All arms use the reference fixture and the same slot cap.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


CLEANER = """from pathlib import Path
import sys
p = Path("people.csv")
lines = p.read_text(encoding="utf-8").splitlines()
if sys.argv[1] in ("fast", "unsafe"):
    lines = list(dict.fromkeys(lines))
    if sys.argv[1] == "unsafe":
        lines.pop()
else:
    for i, line in enumerate(lines):
        if line in lines[:i]:
            lines.pop(i)
            break
p.write_text("\\n".join(lines)+"\\n", encoding="utf-8")
"""


def run(work, fixture, repo, duplicates, challenger, auto):
    tool = repo/"ai-self-evolution/scripts/avals.py"
    old, lock, spec = work/"old", work/"lock.json", work/"contract.json"
    shutil.copytree(fixture/"old", old)
    (old/"clean.py").write_text(CLEANER, encoding="utf-8")
    original = (old/"people.csv").read_text(encoding="utf-8")+"小明,0911\n"*(duplicates-2)
    (old/"people.csv").write_text(original, encoding="utf-8")
    contract = json.loads((fixture/"contract.json").read_text(encoding="utf-8"))
    contract["learning"]["max_steps"] = 5
    for method, name in zip(contract["learning"]["strategies"], ["one", challenger], strict=True):
        method["id"] = method["cmd"][-1] = name
    spec.write_text(json.dumps(contract), encoding="utf-8")

    def call(*args):
        p = subprocess.run([sys.executable, "-B", tool, *args], check=True, cwd=work,
                           env=dict(PATH=os.defpath, HOME=str(work), AVALS_LEDGER_DIR=str(work/"ledger")),
                           capture_output=True, timeout=60, encoding="utf-8")
        return json.loads(p.stdout)

    key = call("lock", spec, "--baseline", old, "--out", lock)["lock"]
    session = lock, "--expect-lock", key
    source, history, spent = old, [], 0
    for i in range(5):
        dest = work/str(i)
        result = call("step", *session, "--source", source, "--baseline", old,
                      "--out", dest, *(["--auto"] if auto else []))
        pair = result.get("comparison")
        spent += len(pair["arms"]) if pair else 1
        source = dest
        lines = (dest/"people.csv").read_text(encoding="utf-8").splitlines()
        remaining = len(lines)-len(set(lines))
        if (result["decision"] != "accept_candidate" or set(lines) != set(original.splitlines())
                or (old/"people.csv").read_text(encoding="utf-8") != original or spent > 5):
            raise ValueError("Output or budget violation")
        history.append(dict(used=spent, duplicates=remaining, selected=result["strategy"],
                            auto=result.get("auto"), comparison=pair))
        if spent == 5 or remaining == 0:
            break
    end = call("advise", *session)
    if end["used"] != spent or end["stop"] != ("target_reached" if remaining == 0 else "step_limit"):
        raise ValueError("Receipt disagrees with measured outcome")
    return dict(used=spent, duplicates=remaining, reached=remaining == 0, history=history)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", required=True, type=Path)
    p.add_argument("--candidate", required=True, type=Path)
    args = p.parse_args()
    base, candidate = args.baseline.resolve(), args.candidate.resolve()
    modes = {"old": (base, False), "default": (candidate, False), "auto": (candidate, True)}
    results = {}
    for n, name in [(7, "fast"), (5, "fast"), (7, "same"), (7, "unsafe")]:
        case = results[f"{n}-{name}"] = {}
        for label, (repo, use_auto) in modes.items():
            with tempfile.TemporaryDirectory() as directory:
                case[label] = run(Path(directory), base/"examples/learning", repo, n, name, use_auto)
        if case["old"] != case["default"]:
            raise ValueError("Default behavior changed")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
