"""Compare three policies on the same four fixtures. No permanent job data."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parents[1]/"ai-self-evolution/scripts/avals.py"
FIXTURES = {
    "similar": [3, 4]*3,
    "light": [2]*5,
    "tie": [2]*6,
    "heavy": [6]*4,
}


def call(*args):
    p = subprocess.run([sys.executable, "-B", str(TOOL), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", timeout=30)
    if p.returncode != 0 and not (args[0] == "step" and p.returncode == 3):
        raise RuntimeError(p.stdout + p.stderr)
    return json.loads(p.stdout)


def run(root, weights, options=()):
    old, lock = root/"old", root/"state.json"
    shutil.copytree(HERE/"old", old)
    (old/"jobs.json").write_text(json.dumps(weights), encoding="utf-8")
    key = call("lock", HERE/"contract.json", "--baseline", old, "--out", lock)["lock"]
    session = lock, "--expect-lock", key
    source, effect = old, None
    for i in range(5):
        dest = root/f"out{i}"
        result = call("step", *session, "--baseline", old, "--source", source,
                      "--out", dest, *(options if not i else ()))
        if "comparison" in result:
            effect = result["comparison"]["transfer_effect"]
        if result["decision"] == "accept_candidate":
            source = dest
        plan = call("advise", *session)
        if plan["stop"]:
            break
    # Independently reconstruct the loads from the saved output.
    size = json.loads((source/"batch.json").read_text(encoding="utf-8"))["size"]
    loads = [sum(weights[i:i+size]) for i in range(0, len(weights), size)]
    if (plan["stop"] != "target_reached" or len(loads) > 2 or max(loads) > 12
            or json.loads((source/"jobs.json").read_text(encoding="utf-8")) != weights
            or (old/"batch.json").read_bytes() != (HERE/"old/batch.json").read_bytes()
            or plan["metrics"]["batches"]["best_candidate"] != len(loads)):
        raise ValueError(f"Output mismatch: {root.name}")
    return session, dict(batches=len(loads), steps=plan["used"], seconds=plan["benefit"]["seconds"],
                         rejects=plan["benefit"]["outcomes"]["reject"], transfer_effect=effect)


def benchmark(root):
    training, cost = run(root/"training", [4]*6)
    summary = root/"experience.json"
    key = call("distill", *training, "--baseline", root/"training/old", "--out", summary)["sha256"]
    hints = "--experience", summary, "--expect-experience", key
    results = {"training": cost}
    for mode, args in {"local": (), "experience": hints, "compare": (*hints, "--compare")}.items():
        rows = {name: run(root/f"{mode}-{name}", weights, args)[1]
                for name, weights in FIXTURES.items()}
        totals = {k: round(sum(r[k] for r in rows.values()), 4)
                  for k in ("batches", "steps", "rejects", "seconds")}
        results[mode] = dict(totals=totals, cases=rows)
    return results


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(benchmark(Path(tmp)), indent=2))
