"""Check reported evidence and a separately supplied contract. No task execution."""
import argparse
import json
import math
from graphlib import TopologicalSorter

from gate import decide

STATES = {"pending", "running", "review", "accepted", "blocked", "stale"}
CHECKS = ("goal", "completion_conditions", "ai_native", "raw_attributes",
          "generality", "authorization", "cost_limit", "protected_attributes",
          "acceptance", "architecture_burden")
ACTIONS = {"retain", "optimize", "replace", "remove", "verify"}


def require(value, message):
    if not value:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def ids(values, what, allow_empty=False):
    require(isinstance(values, list) and (values or allow_empty)
            and all(text(v) for v in values)
            and len(values) == len(set(values)), what)
    return values


def index(records, what):
    require(isinstance(records, list), what)
    keys = ids([r["id"] for r in records], what, allow_empty=True)
    return dict(zip(keys, records))


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def graph(tasks):
    g = index(tasks, "task IDs")
    for key, task in g.items():
        deps = ids(task["deps"], "deps " + key, allow_empty=True)
        require(set(deps) <= g.keys(), "unknown dependency " + key)
        require(task["state"] in STATES, "state " + key)
        targets = set()
        bindings = task.get("bindings", [])
        require(isinstance(bindings, list), "bindings " + key)
        for b in bindings:
            require(b["source"] in deps and text(b["output"]) and text(b["target"])
                    and b["target"] not in targets, "binding " + key)
            targets.add(b["target"])
            source = g[b["source"]]
            if source["state"] == "accepted":
                require(isinstance(source.get("outputs"), dict)
                        and b["output"] in source["outputs"], "missing output " + key)
        if task["state"] == "accepted":
            require(text(task.get("evidence")) and
                    all(g[d]["state"] == "accepted" for d in deps),
                    "invalid acceptance " + key)
    TopologicalSorter({k: t["deps"] for k, t in g.items()}).prepare()
    return g


def affected(tasks, changed):
    """Return changed nodes and their transitive dependents. Preserve other nodes."""
    g = graph(tasks)
    out = set(changed)
    require(out <= g.keys(), "unknown change")
    for key in TopologicalSorter({k: t["deps"] for k, t in g.items()}).static_order():
        if out.intersection(g[key]["deps"]):
            out.add(key)
    return sorted(out)


def contract_scope(locked):
    require(isinstance(locked, dict) and all(k in locked for k in CHECKS),
            "incomplete locked contract")
    for k in ("goal", "acceptance", "architecture_burden"):
        require(text(locked[k]), k)
    for k in ("completion_conditions", "authorization", "protected_attributes",
              "required_tests"):
        ids(locked[k], k)
    for k in ("ai_native", "raw_attributes", "generality"):
        require(type(locked[k]) is bool, k)
    require(number(locked["cost_limit"]) and text(locked["cost_unit"]), "budget")
    scope = index(locked["required_milestones"], "required milestones")
    require(scope, "empty scope")
    for key, m in scope.items():
        ids(m["tasks"], key)
        require(text(m["done_when"]), key)
    return scope


def same(a, b):
    # JSON booleans must not compare equal to numeric 0/1.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(
        b, sort_keys=True, allow_nan=False)


def inspect(s, locked):
    result = dict(decision="blocked", ready=[], drift=[], unknown=[],
                  progress={}, unresolved_effects=[], blockers=[])
    try:
        require(s["schema_version"] == 3, "expected schema 3")
        scope = contract_scope(locked)
        contract = s["contract"]
        require(isinstance(contract, dict), "contract")
        drift = result["drift"]
        for k in sorted(set(contract) | set(locked)):
            if k not in contract or k not in locked or not same(contract[k], locked[k]):
                drift.append(k)
        for k in ("goal", "protected_attributes"):
            if k in s and not same(s[k], locked[k]):
                drift.append("state." + k)
        budget = s["budget"]
        require(number(budget["spent"]) and number(budget["remaining"]), "unknown cost")
        if (budget["unit"] != locked["cost_unit"] or budget["spent"] > locked["cost_limit"]
                or not math.isclose(budget["spent"] + budget["remaining"],
                                    locked["cost_limit"], rel_tol=0, abs_tol=1e-9)):
            drift.append("budget")
        for key in ("baseline", "candidate"):
            require(text(s[key]["version"]) and text(s[key]["fingerprint"]), key)
        evidence = index(s["evidence"], "evidence IDs")

        def proven(ref):
            record = evidence.get(ref, {}) if text(ref) else {}
            return (text(record.get("source")) and
                    record.get("fingerprint") == s["candidate"]["fingerprint"])

        for k in CHECKS:
            check = s["core_checks"].get(k, {})
            if check.get("status") == "fail":
                drift.append("behavior." + k)
            elif check.get("status") != "pass" or not proven(check.get("evidence")):
                result["unknown"].append(k)

        g = graph(s["tasks"])
        accepted = {i for i, t in g.items() if t["state"] == "accepted"}
        for i in accepted:
            require(proven(g[i]["evidence"]), "stale or missing proof " + i)
        result.update(accepted=len(accepted), total=len(g))
        milestones = index(s["milestones"], "milestone IDs")
        blockers = result["blockers"]
        blockers.extend(ids(s["blockers"], "blockers", allow_empty=True))
        progress = result["progress"]
        for k, m in milestones.items():
            members = ids(m["tasks"], "tasks " + k)
            require(text(m["done_when"]) and text(m["goal"]), "milestone " + k)
            states = {g[i]["state"] for i in members}
            if k in scope and (set(members) != set(scope[k]["tasks"])
                               or m["done_when"] != scope[k]["done_when"]):
                drift.append("milestone." + k)
            if m.get("blocker"):
                progress[k] = "blocked"
            elif states == {"accepted"} and proven(m.get("evidence")):
                progress[k] = "complete"
            elif "blocked" in states:
                progress[k] = "blocked"
            elif states == {"pending"}:
                progress[k] = "pending"
            elif states <= {"accepted", "review"}:
                progress[k] = "review"
            else:
                progress[k] = "in_progress"
        for k in scope:
            if progress.get(k) != "complete":
                blockers.append("required milestone " + k)

        effects = index(s["effects"], "effect IDs")
        positive = False
        unresolved = result["unresolved_effects"]
        for key, e in effects.items():
            score, status = e["score"], e["status"]
            require(status in {"verified", "inference", "unknown"}
                    and text(e["basis"]) and text(e["cost"]) and e["action"] in ACTIONS,
                    "effect " + key)
            if status == "unknown":
                require(score is None and e["action"] == "verify", "unknown score")
                unresolved.append(key)
                continue
            require(type(score) is int and -2 <= score <= 2, "score " + key)
            if status != "verified" or not proven(e.get("evidence")):
                unresolved.append(key)
            elif score < 0:
                if (e.get("resolution") not in {"mitigated", "necessary_control"}
                        or not proven(e.get("resolution_evidence"))):
                    unresolved.append(key)
            elif score > 0:
                positive = True

        gate = s["gate"]
        verdict = decide(gate)
        if verdict == "reject" or drift:
            result["decision"] = "reject"
        if not drift and not result["unknown"] and not s["blockers"] and verdict != "reject":
            result["ready"] = sorted(i for i, t in g.items()
                                     if t["state"] == "pending" and set(t["deps"]) <= accepted)
        tests = index(gate.get("tests", []), "test IDs")
        for k in locked["required_tests"]:
            if k not in tests:
                blockers.append("missing test " + k)
        for k, test in tests.items():
            if not proven(test.get("evidence")):
                blockers.append("test evidence " + k)
        if positive and verdict == "no_gain":
            blockers.append("conflicting gain reports")
        if not effects or (verdict == "accept_candidate" and not positive):
            blockers.append("missing verified benefit")
        if verdict == "blocked":
            blockers.append("test gate")
        if not (drift or result["unknown"] or unresolved or blockers):
            result["decision"] = verdict
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        result["error"] = str(exc)
        result["ready"] = []
        if result["drift"] or result["decision"] == "reject":
            result["decision"] = "reject"
    return result


def unique_keys(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), "duplicate JSON key")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state")
    parser.add_argument("locked")
    args = parser.parse_args()
    try:
        def read(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f, object_pairs_hook=unique_keys)
        result = inspect(read(args.state), read(args.locked))
    except (OSError, ValueError, RecursionError) as exc:
        result = {"decision": "blocked", "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return {"accept_candidate": 0, "blocked": 2, "reject": 3, "no_gain": 4}[result["decision"]]


if __name__ == "__main__":
    raise SystemExit(main())
