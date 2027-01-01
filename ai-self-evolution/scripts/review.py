"""Independent release check. Run a reviewed, pinned copy outside both clean trees.
Evaluation executes code in a disposable account. Verification runs no project code.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = Path("ai-self-evolution/scripts")
SELF = Path(__file__).resolve()
NS = "avals-release-v1"
MODES = ("local", "experience", "compare")
CASES = ("similar", "light", "tie", "heavy")
SCORES = ("batches", "steps", "rejects")


def require(ok, error):
    if not ok:
        raise ValueError(error)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest(root):
    files = {}
    def fail(error):
        raise error
    for top, dirs, names in os.walk(root, onerror=fail):
        if Path(top) == root and ".git" in dirs:
            dirs.remove(".git")
        for name in dirs + names:
            file = Path(top)/name
            require(not file.is_symlink() and name not in (".git", "__pycache__", ".DS_Store"),
                    "請用乾淨的實體副本")
            if name in names:
                require(file.is_file() and not file.stat().st_mode & 0o111, "只支援一般非執行檔")
                files[file.relative_to(root).as_posix()] = sha(file.read_bytes())
    require(files, "空目錄")
    return files


def fingerprint(files):
    return sha(json.dumps(files, sort_keys=True).encode())


def compare(old, new):
    totals, regressions = {}, []
    for label, data in (("baseline", old), ("candidate", new)):
        require(set(data) == set(MODES) | {"training"}, "策略缺漏")
        rows = {}
        for mode in MODES:
            cases = data[mode]["cases"]
            require(set(cases) == set(CASES), "案例缺漏")
            rows.update({mode+"/"+k: v for k, v in cases.items()})
        for name, row in {**rows, "training": data["training"]}.items():
            for field in SCORES:
                n = row[field]
                require(type(n) is int and n >= (0 if field == "rejects" else 1), "數值無效")
                if label == "candidate" and n > baseline[name][field]:
                    regressions.append(dict(case=name, field=field, old=baseline[name][field], new=n))
            require(row["rejects"] < row["steps"] <= 5 and row["batches"] <= 2, "未達驗收條件")
        if label == "baseline":
            baseline = {**rows, "training": data["training"]}
        totals[label] = {k: sum(r[k] for r in rows.values()) for k in SCORES}
        totals[label].update(completed=len(rows), total=12,
                             completed_with_rejections=sum(r["rejects"] > 0 for r in rows.values()))
    return dict(totals=totals, regressions=regressions)


def run(log, key, work, *args, expected=0, timeout=180):
    # No ambient tokens, agent socket or user's ledger. Still requires OS isolation.
    env = dict(PATH=os.defpath, HOME=str(work), AVALS_LEDGER_DIR=str(work/"ledger"))
    cmd = [sys.executable, "-E" if Path(args[0]).name == "avals.py" else "-I", "-B", *map(str, args)]
    p = subprocess.run(cmd, cwd=work, env=env, capture_output=True, encoding="utf-8", timeout=timeout)
    log[key] = dict(command=cmd, code=p.returncode, stdout=p.stdout, stderr=p.stderr)
    require(p.returncode == expected, key+" 執行結果不符")
    return json.loads(p.stdout)


def migration(log, work, base, new):
    src = work/"old"
    fixture = base/"examples/learning"
    shutil.copytree(fixture/"old", src)
    old_tool, tool = (d/SCRIPTS/"avals.py" for d in (base, new))
    lock = work/"lock.json"
    key = run(log, "lock", work, old_tool, "lock", fixture/"contract.json",
              "--baseline", src, "--out", lock)["lock"]
    session = (lock, "--expect-lock", key)
    def step(label, engine, source, expected, *flags):
        return run(log, label, work, engine, "step", *session, "--baseline", src,
                   "--source", source, "--out", work/label, *flags, expected=expected)
    bad = step("rejected", old_tool, src, 3)
    good = step("better", old_tool, src, 0)
    plan = run(log, "upgrade", work, tool, "advise", *session)
    blocked = step("unreviewed", tool, work/"better", 2)
    require(not (work/"unreviewed").exists() and "retry_review" in str(blocked["reasons"]),
            "未阻擋重試")
    clean = step("clean", tool, work/"better", 0, "--use-alternative")
    end = run(log, "end", work, tool, "advise", *session)
    validate_logs(log)
    original = (fixture/"old/people.csv").read_text().splitlines()
    require(manifest(src) == manifest(fixture/"old")
            and (work/"clean/people.csv").read_text().splitlines() == list(dict.fromkeys(original)),
            "跨版接手未正確恢復")


def validate_logs(log):
    def read(key):
        require(log[key]["code"] == {"rejected": 3, "unreviewed": 2}.get(key, 0), "紀錄不符")
        return json.loads(log[key]["stdout"])
    guard = read("guard")
    audit = json.loads(guard["audit"]["stdout"])
    tests = json.loads(guard["regression"]["stdout"])
    require(guard["audit"]["code"] == guard["regression"]["code"] == tests["skipped"] == 0
            and tests["count"] == guard["tests"] == len(set(tests["ids"])) == len(tests["ids"])
            and audit["decision"] == "pass" and audit["checks"] == [
                "error_learning", "iteration", "optimization", "policy_gain"], "驗收案例不足")
    read("baseline")
    read("candidate")
    require(read("lock")["lock"], "缺少鎖定紀錄")
    bad, good, plan = read("rejected"), read("better"), read("upgrade")
    require(bad["decision"] == "reject" and good["decision"] == "accept_candidate"
            and plan["used"] == plan["excluded_steps"] == 2 and plan["remaining"] == 2
            and plan["next"] == "drop-last" and plan["retry_alternative"] == "dedupe"
            and plan["retry_review"]["failures"]["drop-last"]["report"] == Path(bad["report"]).name,
            "升級未保留原失敗或額度")
    clean, end = read("clean"), read("end")
    require("retry_review" in str(read("unreviewed")["reasons"]) and clean["strategy"] == "dedupe"
            and clean["decision"] == "accept_candidate" and end["used"] == 3 and end["remaining"] == 1
            and end["stop"] == "target_reached", "跨版紀錄不符")


def evaluate(a, result, old, new):
    log = result["runs"] = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        guard = run(log, "guard", work, a.baseline/SCRIPTS/"guard.py",
                    "--baseline", a.baseline, "--candidate", a.candidate,
                    "--declared-diff", a.declared_diff, timeout=1500)
        require(guard["decision"] == "pass" and guard["tests"] >= 161 and
                all(guard[k] == result[k] for k in ("baseline", "candidate")), "舊版驗收不完整")
        scores = []
        for label, root in (("baseline", a.baseline), ("candidate", a.candidate)):
            clone = work/label
            shutil.copytree(a.baseline/"examples", clone/"examples")
            (clone/SCRIPTS).mkdir(parents=True)
            for f in ("avals.py", "learning.py"):
                shutil.copyfile(root/SCRIPTS/f, clone/SCRIPTS/f)
            expected = manifest(clone)
            scores.append(run(log, label, work, clone/"examples/tuning/benchmark.py"))
            require(manifest(clone) == expected, "測試資料變動")
        result["performance"] = compare(*scores)
        require(not result["performance"]["regressions"], "逐案退化")
        migration(log, work, work/"baseline", work/"candidate")
        require(manifest(a.baseline) == old and manifest(a.candidate) == new, "受測內容變動")
        result["decision"] = "awaiting_review"


def verify(a, binding):
    payload = a.report.read_bytes()
    p = subprocess.run(["/usr/bin/ssh-keygen", "-Y", "verify", "-f", str(a.allowed_signers),
                        "-I", "avals-owner", "-n", NS, "-s", str(a.signature)],
                       input=payload, capture_output=True, timeout=15, env={"PATH": os.defpath})
    require(p.returncode == 0, "擁有者簽章無效")
    report = json.loads(payload)
    require(report["decision"] == "awaiting_review" and
            all(report[k] == v for k, v in binding.items() if k != "decision"), "版本或裁決不符")
    logs = report["runs"]
    guard = json.loads(logs["guard"]["stdout"])
    require(guard["decision"] == "pass" and guard["tests"] >= 161 and
            all(guard[k] == binding[k] for k in ("baseline", "candidate")), "驗收不符")
    perf = compare(*(json.loads(logs[k]["stdout"]) for k in ("baseline", "candidate")))
    require(perf == report["performance"] and not perf["regressions"], "能力報告不符")
    validate_logs(logs)
    return dict(binding, decision="approved", report_sha256=sha(payload))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    for action, options in (("evaluate", ["declared-diff"]), ("verify", ["report", "signature"])):
        p = sub.add_parser(action)
        for name in ["baseline", "candidate", *options]:
            p.add_argument("--"+name, type=Path, required=True)
    a = parser.parse_args()
    if a.action == "verify":
        a.allowed_signers = SELF.with_name("allowed_signers")
    result = dict(decision="blocked", reviewer=sha(SELF.read_bytes()), schema=NS)
    try:
        for name, path in vars(a).items():
            if isinstance(path, Path):
                require(not path.is_symlink(), "不可使用捷徑")
                setattr(a, name, path.resolve(strict=True))
        roots = (a.baseline, a.candidate)
        for root in roots:
            require(root.is_dir() and all(not f.is_relative_to(root)
                    for f in [SELF, *(v for v in vars(a).values() if isinstance(v, Path) and v != root)]),
                    "請分離驗收器、基準、候選與外部憑據")
        require(not a.baseline.samefile(a.candidate), "兩版目錄重複")
        old, new = map(manifest, roots)
        result.update(baseline=fingerprint(old), candidate=fingerprint(new))
        if a.action == "evaluate":
            evaluate(a, result, old, new)
        else:
            result = verify(a, result)
    except (ValueError, OSError, KeyError, AttributeError, TypeError, subprocess.SubprocessError) as exc:
        result.update(decision="blocked", error=str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["decision"] == "approved" else 3 if result["decision"] == "awaiting_review" else 2


if __name__ == "__main__":
    sys.exit(main())
