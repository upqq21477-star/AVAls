"""Run outside a candidate checkout. The baseline, this program and its caller must be trusted."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = "ai-self-evolution/scripts/"
AUDIT = "76df67c4d1550c4a414f6328d77f1ae46a93362e7a9f91993698c4e68ad4e9a3"
REQUIRED = ("error_learning", "iteration", "optimization", "policy_gain")
ENGINES = ("avals.py", "learning.py")
IGNORED = {".git", "__pycache__", ".DS_Store"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inventory(root):
    require(root.is_dir() and not root.is_symlink(), "需提供實體目錄")
    files = {}
    def fail(error):
        raise error
    for base, dirs, names in os.walk(root, onerror=fail):
        dirs[:] = sorted(set(dirs) - IGNORED)
        for name in dirs:
            require(not (Path(base)/name).is_symlink(), "不接受目錄捷徑")
        for name in sorted(set(names) - IGNORED):
            path = Path(base)/name
            require(not path.is_symlink() and path.is_file(), "只接受一般檔案")
            files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def compare(old, new):
    return dict(added=sorted(new.keys()-old.keys()), removed=sorted(old.keys()-new.keys()),
                changed=sorted(k for k in old.keys() & new.keys() if old[k] != new[k]))


def preflight(old, new, declared, result):
    diff = result["diff"] = compare(old, new)
    require(old.get(SCRIPTS+"audit.py") == AUDIT, "請先核對外部驗收器版本")
    require(all(SCRIPTS+f in old for f in ENGINES), "基準缺少核心程式")
    require(not diff["removed"], "舊版檔案消失，須獨立審核")
    protected = [k for k in diff["changed"] if k.startswith(("examples/", ".github/"))
                 or (k.startswith(SCRIPTS) and k not in {SCRIPTS+f for f in ENGINES})]
    protected += [k for k in diff["added"] if k.startswith(".github/")]
    result["protected_changes"] = protected
    require(not protected, "舊測試、範例或驗收機制變更，須獨立審核")
    require(declared == diff, "申報清單與實際變更不符")


# Use a fresh interpreter with the old tests, fixtures and runner. Check every test ID.
RUN_TESTS = """
import sys, unittest, json
sys.path.insert(0, sys.argv[1])
suite = unittest.defaultTestLoader.discover(sys.argv[1])
class Records(unittest.TextTestResult):
    def startTest(self, test):
        seen.append(test.id())
        super().startTest(test)
def ids(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from ids(t)
        else:
            yield t.id()
expected = sorted(ids(suite))
seen = []
result = unittest.TextTestRunner(verbosity=2, resultclass=Records).run(suite)
print(json.dumps(dict(count=len(seen), skipped=len(result.skipped), ids=sorted(seen))))
sys.exit(0 if (expected and expected == sorted(seen) and len(set(seen)) == len(seen)
               and result.wasSuccessful() and not result.skipped and not result.expectedFailures) else 2)
"""


def execute(baseline, candidate, old, new, result):
    with tempfile.TemporaryDirectory(prefix="avals-guard-") as folder:
        tmp = Path(folder)
        work = tmp/"suite"
        shutil.copytree(baseline, work, ignore=shutil.ignore_patterns(*IGNORED))
        for f in ENGINES:
            shutil.copyfile(candidate/SCRIPTS/f, work/SCRIPTS/f)
        expected = old | {SCRIPTS+f: new[SCRIPTS+f] for f in ENGINES}
        require(inventory(work) == expected, "測試副本與指定版本不符")
        env = dict(os.environ, AVALS_LEDGER_DIR=str(tmp/"ledger"))
        def run(name, command, timeout):
            output = subprocess.run(command, cwd=tmp, env=env, timeout=timeout,
                                    capture_output=True, encoding="utf-8", errors="replace")
            result[name] = dict(command=command, code=output.returncode,
                                stdout=output.stdout, stderr=output.stderr)
            require(output.returncode == 0, f"{name} 未通過")
            return json.loads(output.stdout)
        python = [sys.executable, "-I", "-B"]
        audit = run("audit", python+[str(work/SCRIPTS/"audit.py"), "--candidate",
                                     str(work/SCRIPTS/"avals.py")], 180)
        require(audit["decision"] == "pass" and audit["audit_sha256"] == AUDIT
                and audit["checks"] == list(REQUIRED), "核心行為驗收不完整")
        result["checks"] = audit["checks"]
        require(inventory(work) == expected, "驗收中測試副本變更")
        suite = run("regression", python+["-c", RUN_TESTS, str(work/SCRIPTS)], 1200)
        result["tests"] = suite["count"]
        require(suite["count"] >= 139 and suite["skipped"] == 0, "基準測試不足或跳過")
        require(inventory(work) == expected and inventory(baseline) == old
                and inventory(candidate) == new, "驗收前後檔案不一致")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "declared-diff"):
        parser.add_argument("--"+name, required=True, type=Path)
    args = parser.parse_args()
    result = {"decision": "blocked"}
    try:
        base, candidate = args.baseline.resolve(), args.candidate.resolve()
        require(base != candidate and base not in candidate.parents and candidate not in base.parents,
                "請分開存放原版與候選")
        require(candidate not in Path(__file__).resolve().parents, "請從候選目錄外執行可信驗收程式")
        old, new = inventory(base), inventory(candidate)
        def unique(pairs):
            require(len(dict(pairs)) == len(pairs), "申報清單鍵重複")
            return dict(pairs)
        declared = json.loads(args.declared_diff.read_text(encoding="utf-8"), object_pairs_hook=unique)
        preflight(old, new, declared, result)
        for key, data in (("baseline", old), ("candidate", new)):
            result[key] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        execute(base, candidate, old, new, result)
        result["decision"] = "pass"
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        result["reason"] = str(error)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["decision"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
