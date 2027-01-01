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


def alternative(plan):
    """Prefer a genuine counterfactual. Otherwise explore a fresh local strategy."""
    if plan["stop"] or plan["remaining"] < 2:
        return None
    local = plan["policy"].get("without_experience")
    if local and local != plan["next"]:
        return {"kind": "transfer", "strategy": local}
    for row in plan["choices"]:
        if (row["strategy"] != plan["next"] and row["reason"] == "untried"
                and not row["blocked"]):
            return {"kind": "explore", "strategy": row["strategy"]}
    return None


def compare(primary, other, metrics):
    """Return chosen index and evidence. Do not price quality with elapsed time."""
    pair = (primary, other)
    if any(r.get("inconclusive") or r["decision"] == "blocked" for r in pair):
        return None, "unknown"
    values = [{v["id"]: v for v in r.get("metrics", [])} for r in pair]
    for key in values[0].keys() & values[1].keys():
        a, b = (v[key] for v in values)
        if a["old"] != b["old"] or a["best"] != b["best"]:
            return None, "unstable_baseline"
    valid = [i for i, r in enumerate(pair) if r["decision"] == "accept_candidate"]
    if len(valid) != 2:
        return (valid[0], "only_one_passed") if valid else (None, "neither_passed")
    differences, gains = [], []
    for m in metrics:
        a, b = (v[m["id"]] for v in values)
        diff = (b["new"] - a["new"]) * (1 if m["better"] == "higher" else -1)
        differences.append(diff)
        if m.get("role", "goal") == "goal" and abs(diff) >= m["min_gain"]:
            gains.append(diff)
    if min(differences) < 0 < max(differences):
        return 0, "tradeoff"
    if not gains:
        return 0, "tie" if not any(differences) else "no_material_gain"
    return int(gains[0] > 0), "dominance"


def recent_evidence(rows):
    """Six most recent distinct inputs. A paired comparison has one age for both arms."""
    ages, counts = {}, {}
    for row in reversed(rows):
        outcome = row["decision"]
        if outcome not in ("accept_candidate", "reject", "no_gain"):
            continue
        source = row["against"]
        age = ages.setdefault(source, len(ages))
        if age >= 6:
            break
        weight = (4, 4, 2, 2, 1, 1)[age]
        item = counts.setdefault(row["strategy"], dict(wins=0, rejects=0, no_gain=0,
                                                        weight=0, win_weight=0))
        item[{"accept_candidate": "wins", "reject": "rejects", "no_gain": "no_gain"}[outcome]] += 1
        item["weight"] += weight
        if outcome == "accept_candidate":
            item["win_weight"] += weight
    for item in counts.values():
        item["weighted_win_rate"] = round(item["win_weight"] / item["weight"], 4)
    return counts


def calibrate(rows, name, goal, sign, base):
    """Use signed one-step errors from up to three recent distinct sources."""
    from fractions import Fraction
    from math import isfinite
    errors, sources = [], set()
    for row in reversed(rows):
        if row["against"] in sources:
            continue
        sources.add(row["against"])
        if len(sources) > 6:
            break
        auto = row.get("automatic") or {}
        forecast = auto.get("forecast") or {}
        if (row["strategy"] != name or auto.get("primary") != name or row.get("pair_id")
                or auto.get("action") != "single" or forecast.get("goal") != goal
                or row["decision"] not in ("accept_candidate", "no_gain", "reject")):
            continue
        estimate = forecast.get("base_gain")
        if type(estimate) not in (int, float) or not isfinite(estimate) or estimate <= 0:
            continue
        actual = 0
        if row["decision"] == "accept_candidate":
            data = row["measured"].get(goal, {})
            if any(type(data.get(k)) not in (int, float) or not isfinite(data[k])
                   for k in ("best", "new")):
                continue
            actual = sign * (Fraction(str(data["new"])) - Fraction(str(data["best"])))
        errors.append(actual - Fraction(str(estimate)))
        if len(errors) == 3:
            break
    bias = sum(errors) / len(errors) if errors else None
    # Keep the original estimate for a lone surprise, alternating misses or a reset to zero.
    consistent = len(errors) >= 2 and (min(errors) > 0 or max(errors) < 0)
    correction = max(-base/2, min(base/2, bias)) if consistent else 0
    return base + correction, bias, len(errors)


def decide(plan, rows, contract, *, prior_pair, interrupted):
    """Plan at most one additional arm. Unknown gain of an untried arm stays unknown."""
    from fractions import Fraction
    from math import ceil, isfinite

    name = plan["next"]
    stats = recent_evidence(rows)
    result = dict(action="single", slots=1, primary=name, challenger=None, evidence=stats,
                  forecast=None, challenger_gain=None, remaining=plan["remaining"])

    def finish(reason, action="single"):
        return dict(result, reason=reason, action=action, slots={"stop": 0, "review": 0,
                                                              "single": 1, "compare": 2}[action])

    if plan["stop"]:
        return finish(plan["stop"], "stop")
    if name in (plan["retry_review"] or {}).get("failures", {}):
        return finish("retry_requires_review", "review")
    if interrupted:
        return finish("interruption_history")
    if prior_pair:
        return finish("comparison_already_used")
    targets = contract["learning"]["until"]
    if len(targets) != 1:
        return finish("multiple_goals")
    if plan["remaining"] < 2:
        return finish("one_slot")
    opportunity = plan["exploration"]
    if not opportunity or not opportunity["suggest_compare"]:
        return finish("no_confirmed_opportunity")
    result["challenger"] = opportunity["strategy"]
    # No mixing in manual changes, old runtime results or imported summary counts.
    last = rows[-2:]
    if (len(last) < 2 or last[0]["candidate"] != last[1]["against"]
            or last[1]["candidate"] != plan["source"] or last[0]["against"] == last[1]["against"]
            or any(r["strategy"] != name or r["decision"] != "accept_candidate"
                   or r["deferred"] != result["challenger"] for r in last)):
        return finish("discontinuous_history")
    key, target = next(iter(targets.items()))
    spec = next(m for m in contract["metrics"] if m["id"] == key)
    sign = 1 if spec["better"] == "higher" else -1
    metrics = [r["measured"].get(key) for r in last]
    if any(not m or any(type(m.get(k)) not in (int, float) or not isfinite(m[k])
                        for k in ("best", "new")) for m in metrics):
        return finish("missing_measurement")
    if metrics[0]["new"] != metrics[1]["best"]:
        return finish("inconsistent_measurement")
    gains = [sign * (Fraction(str(m["new"])) - Fraction(str(m["best"]))) for m in metrics]
    gap = sign * (Fraction(str(target)) - Fraction(str(metrics[1]["new"])))
    if gap <= 0 or min(gains) <= 0:
        return finish("no_positive_trend")
    evidence = stats[name]
    pace = (gains[0] + 2*gains[1]) / 3
    weight = Fraction(evidence["win_weight"], evidence["weight"])
    base = pace * weight
    effective, bias, samples = calibrate(rows, name, key, sign, base)
    guarded_pace = max(min(gains), max(gains)*weight)
    slots = plan["remaining"]
    # Two trials on the same input can only advance the work by one selected result.
    forecast = dict(goal=key, base_gain=base, mean_error=bias, samples=samples,
                    remaining_gap=gap, gain_per_win=pace, gain_per_trial=effective,
                    required_gain_per_selected_step=gap/(slots-1))
    try:
        values = {k: float(v) if isinstance(v, Fraction) else v for k, v in forecast.items()}
    except OverflowError:
        return finish("unrepresentable_estimate")
    if values["gain_per_trial"] <= 0:
        return finish("unrepresentable_estimate")
    result["forecast"] = dict(values, estimated_trials=ceil(gap/effective),
                              guarded_trials=ceil(gap/guarded_pace), extra_trial_cost=1)
    if gap <= effective * slots:
        return finish("on_track")
    if gap <= guarded_pace * slots:
        return finish("recent_pace_still_feasible")
    # Declining the one automatic experiment also spends that opportunity.
    # Do not turn it into a fresh experiment on the very next step.
    for row in reversed(rows):
        previous = row.get("automatic") or {}
        if (previous.get("reason") in ("prior_rejected", "prior_no_benefit")
                and previous.get("primary") == name and previous.get("challenger") == result["challenger"]):
            result["declined_pair"] = previous["prior"]["pair"]
            return finish("exploration_declined")
    return finish("projected_shortfall", "compare")
