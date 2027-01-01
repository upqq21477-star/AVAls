"""Evidence-based selection for approved local strategies. No command execution here."""
from statistics import median


def feedback(rows, source):
    """Only count a failed reuse when another method actually improved that same input."""
    by_candidate, misses, history = {}, set(), []
    for r in rows:
        prior = by_candidate.get(r["against"])
        if r["decision"] in ("reject", "no_gain") and prior == r["strategy"]:
            misses.add(r["against"])
        if r["decision"] == "accept_candidate":
            by_candidate[r["candidate"]] = r["strategy"]
            if prior is None:
                history.clear()
            elif prior == r["strategy"]:
                history.append("reuse_won")
            elif r["against"] in misses:
                history.append("switch_won")
            else:
                history.append("unknown")
    recent = history[-3:]
    previous = by_candidate.get(source)
    rotate = bool(previous and recent.count("switch_won") >= 2 and "reuse_won" not in recent)
    return dict(mode="switch_first" if rotate else "reuse_first", recent=recent, previous=previous)


def prioritize_ranges(eligible, ranges, observations, source):
    """Try a smaller midpoint after a rejection. Keep larger values as fallbacks."""
    for name, spec in ranges.items():
        values = {f"{name}@{v}": v for v in range(spec["min"], spec["max"]+1, spec["step"])}
        last = next((r for r in reversed(observations) if r["against"] == source
                     and r["decision"] == "reject" and r["strategy"] in values), None)
        if last:
            fresh = [r for r in eligible if r["reason"] == "untried" and r["strategy"] in values]
            lower = [r for r in fresh if values[r["strategy"]] < values[last["strategy"]]]
            if lower:
                pick = lower[(len(lower)-1)//2]
                pick["selection"] = "lower_midpoint"
                index = eligible.index(fresh[0])
                eligible.remove(pick)
                eligible.insert(index, pick)


def rank(strategies, observations, source, limit, *, ranges=None, hints=None):
    """Learn within one lock and runtime. Only exact input matches rule out a retry."""
    choices = []
    for method in strategies:
        rows = [r for r in observations if r["strategy"] == method["id"]]
        outcomes = [r for r in rows if r["decision"] != "blocked"]
        wins = [r for r in outcomes if r["decision"] == "accept_candidate"]
        tried = [r for r in outcomes if r["against"] == source]
        last = outcomes[-1] if outcomes else None
        repeated = set()
        if last and last["decision"] == "reject":
            for r in reversed(outcomes):
                if r["decision"] != "reject" or r["failure"] != last["failure"]:
                    break
                repeated.add(r["candidate"])
        if tried:
            reason = "tried_on_source"
        elif len(repeated) >= limit:
            reason = "repeated_rejection"
        elif last is None:
            reason = "untried"
        elif last["decision"] == "accept_candidate":
            reason = "previous_gain"
        else:
            reason = "retry_on_changed_input"
        choices.append(dict(strategy=method["id"], reason=reason, wins=len(wins),
                            evaluated=len(outcomes), blocked=len(rows)-len(outcomes),
                            last_reasons=last["reasons"] if last else [],
                            last_report=last["report"] if last else None,
                            median_win_seconds=median(r["seconds"] for r in wins) if wins else None))
    order = {"previous_gain": 0, "untried": 1, "retry_on_changed_input": 2}
    eligible = [r for r in choices if r["reason"] in order]
    # Compare observed success rates only within a tier. Stable contract order breaks ties.
    eligible.sort(key=lambda r: (order[r["reason"]], -r["wins"]/max(1, r["evaluated"])))
    if ranges:
        prioritize_ranges(eligible, ranges, observations, source)
    policy = feedback(observations, source)
    if hints and not observations and eligible:
        policy["without_experience"] = eligible[0]["strategy"]
        for row in eligible:
            if row["strategy"] in hints:
                row["external_counts"] = hints[row["strategy"]]

        def priority(row):
            counts = row.get("external_counts", {})
            return (counts.get("accept_candidate", 0) + 1) / (sum(counts.values()) + 2)

        eligible.sort(key=priority, reverse=True)
    if policy["mode"] == "switch_first":
        eligible.sort(key=lambda r: r["strategy"] == policy["previous"])
    return {"next": eligible[0]["strategy"] if eligible else None, "choices": choices,
            "policy": policy}
