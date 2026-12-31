#!/usr/bin/env python3
"""AVAls v3.2 通用驗收：程式自己跑測試、開檔核對、比較新舊版，不採信 AI 自己填的結果。

  lock    鎖定契約（擁有者確認後做一次）
  check   驗收候選版
  tasks   核對任務樹，列出失效與可做的任務
  commit  寫入狀態檔，版本不符就退回

會執行契約裡的指令，也會執行候選版的程式。這不是沙箱，請只在可拋棄的環境驗收不信任的內容。
"""
import argparse
import contextlib
import fnmatch
import hashlib
import json
import math
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

EXIT = {"accept_candidate": 0, "blocked": 2, "reject": 3, "no_gain": 4}
IGNORED = {".git", "__pycache__", ".DS_Store"}
STATES = {"pending", "running", "review", "accepted", "blocked"}
CHECKERS = {"json", "text", "sha256", "command", "human"}
CONTRACT_KEYS = {"schema_version", "goal", "done_when", "ask_owner", "limits", "protected",
                 "tests", "outputs", "metrics", "required_tasks", "max_same_failures",
                 "env_allow"}


class Problem(ValueError):
    """資料不足或格式錯誤，一律不放行。"""


def need(ok, message):
    if not ok:
        raise Problem(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


# ---------- 檔案與指紋 ----------

def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(obj):
    return sha(json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode())


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    def unique(pairs):
        need(len(pairs) == len({k for k, _ in pairs}), f"JSON 有重複的鍵：{path}")
        return dict(pairs)
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (OSError, ValueError, RecursionError) as e:
        raise Problem(f"讀不到有效的 JSON：{path}（{e}）") from None


def write_json(path, obj):
    """先寫暫存檔再替換，中斷也不會留下半份檔案。"""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".avals-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def tree(root):
    """{相對路徑: 指紋}。遇到捷徑就停，避免指到資料夾外面。"""
    root = Path(root)
    need(root.is_dir(), f"找不到資料夾：{root}")
    out = {}
    for base, dirs, files in os.walk(root):
        for name in list(dirs) + files:
            if name not in IGNORED:
                need(not (Path(base) / name).is_symlink(), f"不接受捷徑：{Path(base) / name}")
        dirs[:] = sorted(d for d in dirs if d not in IGNORED)
        for name in sorted(files):
            if name not in IGNORED:
                p = Path(base) / name
                need(p.is_file(), f"不是一般檔案：{p}")
                out[p.relative_to(root).as_posix()] = file_sha(p)
    return out


def inside(root, relative):
    need(text(relative), "路徑是空的")
    root = Path(root).resolve()
    p = (root / relative).resolve()
    need(p == root or root in p.parents, f"路徑超出範圍：{relative}")
    return p


def outside(path, root, what):
    root = Path(root).resolve()
    need(root not in Path(path).resolve().parents, f"{what}不能放在候選版資料夾裡，否則 AI 改得到")


def matches(files, patterns):
    return {f for f in files if any(
        fnmatch.fnmatchcase(f, p) or f.startswith(p.rstrip("/") + "/") for p in patterns)}


# ---------- 契約 ----------

def items(contract, key):
    rows = contract.get(key, [])
    need(isinstance(rows, list) and all(isinstance(r, dict) and text(r.get("id")) for r in rows),
         f"{key} 每項都要有 id")
    need(len({r["id"] for r in rows}) == len(rows), f"{key} 的 id 重複")
    return rows


def texts(contract, key, required=False):
    rows = contract.get(key, [])
    need(isinstance(rows, list) and all(map(text, rows)) and (rows or not required),
         f"{key} 要是文字清單" + ("，而且不能空白" if required else ""))
    return rows


def valid_command(row, what):
    cmd = row.get("cmd")
    need(isinstance(cmd, list) and cmd and all(map(text, cmd)), f"{what} 的 cmd 要是文字清單")
    limit = row.get("timeout", 60)
    need(number(limit) and 0 < limit <= 3600, f"{what} 的 timeout 要在 0 到 3600 秒")
    files = row.get("files")
    need(isinstance(files, list) and files and all(map(text, files)),
         f"{what} 要在 files 列出負責判分的檔案，這些檔會被鎖住")


def validate(c):
    need(isinstance(c, dict) and c.get("schema_version") == 4, "契約 schema_version 要是 4")
    unknown = set(c) - CONTRACT_KEYS
    need(not unknown, f"看不懂的契約欄位：{sorted(unknown)}")
    need(text(c.get("goal")), "goal 不能空白")
    texts(c, "done_when", required=True)
    for key in ("ask_owner", "limits", "protected", "required_tasks", "env_allow"):
        texts(c, key)
    limit = c.get("max_same_failures", 2)
    need(type(limit) is int and limit >= 1, "max_same_failures 要是正整數")
    tests, outputs, metrics = (items(c, k) for k in ("tests", "outputs", "metrics"))
    need(tests or outputs, "至少要有一項 tests 或 outputs，否則沒有東西可以驗")
    for t in tests:
        valid_command(t, t["id"])
        need(type(t.get("min_cases", 1)) is int and t.get("min_cases", 1) >= 1,
             f"{t['id']} 的 min_cases 要是正整數")
        need(type(t.get("fixes", False)) is bool, f"{t['id']} 的 fixes 要是 true 或 false")
        if "count" in t:
            try:
                need(re.compile(t["count"]).groups == 1, f"{t['id']} 的 count 要剛好一個括號群組")
            except (re.error, TypeError):
                raise Problem(f"{t['id']} 的 count 不是有效的規則") from None
    for m in metrics:
        valid_command(m, m["id"])
        need(m.get("better") in ("higher", "lower"), f"{m['id']} 的 better 要是 higher 或 lower")
        role = m.get("role", "goal")
        need(role in ("goal", "guard"), f"{m['id']} 的 role 要是 goal 或 guard")
        if role == "goal":
            need(number(m.get("min_gain")) and m["min_gain"] > 0, f"{m['id']} 要有大於 0 的 min_gain")
        need(number(m.get("max_loss", 0)) and m.get("max_loss", 0) >= 0,
             f"{m['id']} 的 max_loss 不能小於 0")
        need(type(m.get("repeat", 1)) is int and 1 <= m.get("repeat", 1) <= 50,
             f"{m['id']} 的 repeat 要在 1 到 50")
    for o in outputs:
        need(text(o.get("path")), f"{o['id']} 要有 path")
        kind = o.get("checker")
        need(kind is None or kind in CHECKERS, f"{o['id']} 的檢查器不認得：{kind}")
        if kind == "command":
            valid_command(o, o["id"])
        if kind == "sha256":
            need(isinstance(o.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", o["sha256"]),
                 f"{o['id']} 要有 64 碼 sha256")
        for key in ("keys", "contains", "forbids"):
            texts(o, key)
        if kind == "text":
            need(o.get("contains") or o.get("forbids"), f"{o['id']} 要寫 contains 或 forbids")
    need(any(t.get("fixes") for t in tests)
         or any(m.get("role", "goal") == "goal" for m in metrics)
         or any(o.get("checker") for o in outputs),
         "沒有辦法證明進步：請加 fixes 測試、goal 指標或有檢查器的成品")
    return c


def commands(contract):
    rows = items(contract, "tests") + items(contract, "metrics")
    return rows + [o for o in items(contract, "outputs") if o.get("checker") == "command"]


def lock(contract, baseline):
    """記下舊版全貌，並把負責判分的檔案一起鎖住。"""
    validate(contract)
    files = tree(baseline)
    need(files, "舊版資料夾是空的")
    guarded = set()
    for p in contract.get("protected", []):
        found = matches(files, [p])
        need(found, f"protected 找不到檔案：{p}")
        guarded |= found
    for row in commands(contract):
        for f in row["files"]:
            found = matches(files, [f])
            need(found, f"{row['id']} 的 files 找不到：{f}")
            guarded |= found
    return {"contract": contract, "baseline": digest(files),
            "guarded": {f: files[f] for f in sorted(guarded)}}


def open_lock(path):
    locked = read_json(path)
    need(isinstance(locked, dict) and set(locked) == {"contract", "baseline", "guarded"}
         and isinstance(locked["guarded"], dict), "這不是 lock 產生的檔案")
    validate(locked["contract"])
    return locked


# ---------- 執行 ----------

def execute(row, source, env_allow):
    """每次都在全新的副本執行，不碰原件。"""
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR")
    env = {k: os.environ[k] for k in (*keep, *env_allow) if k in os.environ}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    cmd = [sys.executable if a == "{python}" else a for a in row["cmd"]]
    with tempfile.TemporaryDirectory(prefix="avals-") as d, tempfile.TemporaryFile() as log:
        work = Path(d) / "work"
        shutil.copytree(source, work, ignore=shutil.ignore_patterns(*IGNORED))
        try:
            p = subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=log,
                                 stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
        except OSError as e:
            return "cannot_run", str(e)
        try:
            code = p.wait(timeout=row.get("timeout", 60))
        except subprocess.TimeoutExpired:
            code = None
        finally:
            if os.name == "posix":
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(p.pid, signal.SIGKILL)
            elif p.poll() is None:
                p.kill()
            p.wait()
        log.seek(0)
        output = log.read().decode("utf-8", "replace")
    if code is None:
        return "timeout", output
    return ("pass" if code == 0 else "fail"), output


def count_cases(output, rule=None):
    """回傳真正執行的案例數，跳過的不算。看不出來就是 0。"""
    if rule:
        found = re.findall(rule, output)
        return int(found[-1]) if found and found[-1].isdigit() else 0
    ran = re.findall(r"^Ran (\d+) tests? in ", output, re.M)
    if ran:
        skipped = re.findall(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", output, re.M)
        return int(ran[-1]) - (int(skipped[-1]) if skipped else 0)
    passed = re.findall(r"\b(\d+) passed\b", output)
    return int(passed[-1]) if passed else 0


def run_test(t, source, env_allow):
    status, output = execute(t, source, env_allow)
    cases = count_cases(output, t.get("count"))
    if status == "pass" and cases < t.get("min_cases", 1):
        status = "too_few_cases"
    return {"id": t["id"], "status": status, "cases": cases, "log": output}


def measure(m, source, env_allow):
    values, output = [], ""
    for _ in range(m.get("repeat", 1)):
        status, output = execute(m, source, env_allow)
        if status != "pass":
            return None, output
        try:
            value = json.loads(output.strip().splitlines()[-1])
            value = value["value"] if isinstance(value, dict) else value
        except (ValueError, IndexError, KeyError):
            return None, output
        if not number(value):
            return None, output
        values.append(value)
    return statistics.median(values), output


def check_output(o, candidate, env_allow, approved):
    """每種成品各有檢查器。沒有檢查器的一律是 unverified。"""
    kind = o.get("checker")
    p = inside(candidate, o["path"])
    if not p.is_file():
        return "fail", "檔案不存在"
    if kind is None:
        return "unverified", "沒有檢查器"
    if kind == "human":
        return ("pass", "") if o["id"] in approved else ("needs_human", "等你看過")
    if kind == "sha256":
        return ("pass", "") if file_sha(p) == o["sha256"] else ("fail", "內容不符")
    if kind == "command":
        status, output = execute(o, candidate, env_allow)
        return status, output[-500:] if status != "pass" else ""
    try:
        body = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "fail", "不是 UTF-8 文字"
    if kind == "json":
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            return "fail", "不是有效的 JSON"
        missing = [k for k in o.get("keys", []) if not isinstance(data, dict) or k not in data]
        return ("fail", f"缺欄位：{missing}") if missing else ("pass", "")
    missing = [s for s in o.get("contains", []) if s not in body]
    banned = [s for s in o.get("forbids", []) if s in body]
    if not body.strip() or missing or banned:
        return "fail", f"缺：{missing}；不該有：{banned}"
    return "pass", ""


# ---------- 任務樹 ----------

def inspect_tasks(state, root):
    """重新開檔核對證據與依據的資料。失效會往下傳，前提沒過就不能算過。"""
    need(isinstance(state, dict) and isinstance(state.get("tasks"), list), "狀態檔要有 tasks")
    tasks = {t["id"]: t for t in items(state, "tasks")}
    for i, t in tasks.items():
        deps = t.get("deps", [])
        need(isinstance(deps, list) and len(set(deps)) == len(deps) and set(deps) <= set(tasks),
             f"{i} 的 deps 重複或指到不存在的任務")
        need(t.get("state") in STATES, f"{i} 的 state 不認得")
        for key in ("evidence", "based_on"):
            need(isinstance(t.get(key, {}), dict), f"{i} 的 {key} 要寫成 路徑: 指紋")
    try:
        order = list(TopologicalSorter({i: t.get("deps", []) for i, t in tasks.items()}).static_order())
    except CycleError:
        raise Problem("任務互相等待，形成循環") from None
    good, stale = set(), {}
    for i in order:
        t = tasks[i]
        if t["state"] != "accepted":
            continue
        why = [f"前提未過：{d}" for d in t.get("deps", []) if d not in good]
        if not t.get("evidence"):
            why.append("沒有證據檔")
        for key in ("evidence", "based_on"):
            for path, expected in t.get(key, {}).items():
                p = inside(root, path)
                if not p.is_file():
                    why.append(f"檔案不存在：{path}")
                elif file_sha(p) != expected:
                    why.append(f"內容已變：{path}")
        if why:
            stale[i] = why
        else:
            good.add(i)
    ready = [i for i in order if (tasks[i]["state"] == "pending" or i in stale)
             and set(tasks[i].get("deps", [])) <= good]
    return {"accepted": sorted(good), "stale": stale, "ready": ready, "total": len(tasks)}


# ---------- 驗收 ----------

def history(path):
    if not Path(path).exists():
        return []
    try:
        return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x]
    except ValueError:
        raise Problem(f"嘗試紀錄損壞：{path}") from None


def stuck(rows, strategy, lock_id, limit):
    """同一方法連續用不同的候選版犯同樣的錯，達到上限就停。"""
    same, seen = None, set()
    for r in reversed([r for r in rows if r["strategy"] == strategy and r["lock"] == lock_id]):
        if r["decision"] == "blocked":
            continue   # 環境問題不算方法失敗
        if r["decision"] == "accept_candidate" or (same is not None and r["failure"] != same):
            break
        same = r["failure"]
        seen.add(r["candidate"])
    return len(seen) >= limit


def check(locked, baseline, candidate, state=None, root=None, approvals=None,
          attempts=None, strategy="default"):
    c = locked["contract"]
    lock_id = digest(locked)
    result = {"decision": "blocked", "reasons": [], "lock": lock_id}
    why = result["reasons"]
    detail = {"tests": [], "outputs": [], "metrics": []}

    before = tree(candidate)
    new = result["candidate"] = digest(before)
    if digest(tree(baseline)) != locked["baseline"]:
        why.append("舊版被改過，跟鎖定時不同")
        return result, detail
    if new == locked["baseline"]:
        result["decision"] = "no_gain"
        why.append("候選版跟舊版完全相同")
        return result, detail

    rows = history(attempts) if attempts else []
    if stuck(rows, strategy, lock_id, c.get("max_same_failures", 2)):
        why.append("這個方法已用不同候選版犯同樣的錯，先換方法再驗")
        result["stop_strategy"] = True
        return result, detail

    wrong = [f"被改或被刪：{f}" for f, h in locked["guarded"].items() if before.get(f) != h]
    patterns = c.get("protected", []) + [f for row in commands(c) for f in row["files"]]
    wrong += [f"受保護的位置多了檔案：{f}"
              for f in sorted(matches(before, patterns) - set(locked["guarded"]))]

    failures, holds, gains = list(wrong), [], []
    if not wrong:   # 判分的檔案被動過，就不必再跑
        allow = c.get("env_allow", [])
        for t in items(c, "tests"):
            r = run_test(t, candidate, allow)
            if t.get("fixes"):
                r["baseline"] = run_test(t, baseline, allow)["status"]
                if r["status"] == "pass" and r["baseline"] == "fail":
                    gains.append(t["id"])
                elif r["baseline"] not in ("pass", "fail"):
                    holds.append(f"{t['id']}：舊版跑不出結果（{r['baseline']}）")
            detail["tests"].append(r)
            if r["status"] == "fail":
                failures.append(f"測試失敗：{t['id']}")
            elif r["status"] != "pass":
                holds.append(f"測試沒有有效結果：{t['id']}（{r['status']}）")
        ok = set()
        if approvals:
            need(isinstance(approvals, dict) and isinstance(approvals.get("approved"), list),
                 "看過的紀錄要有 candidate 和 approved")
            if approvals.get("candidate") == new:
                ok = set(approvals["approved"])
        for o in items(c, "outputs"):
            status, note = check_output(o, candidate, allow, ok)
            r = {"id": o["id"], "status": status, "note": note}
            if status == "pass":
                r["baseline"] = check_output(o, baseline, allow, set())[0]
                if r["baseline"] == "fail" or o["checker"] == "human":
                    gains.append(o["id"])
            detail["outputs"].append(r)
            if status == "fail":
                failures.append(f"成品不合格：{o['id']}（{note}）")
            elif status != "pass":
                holds.append(f"成品未驗證：{o['id']}（{note or status}）")
        for m in items(c, "metrics"):
            old_value, old_log = measure(m, baseline, allow)
            new_value, new_log = measure(m, candidate, allow)
            r = {"id": m["id"], "old": old_value, "new": new_value}
            detail["metrics"].append({**r, "log": old_log + new_log})
            if old_value is None or new_value is None:
                holds.append(f"量不到數字：{m['id']}")
                continue
            gain = new_value - old_value if m["better"] == "higher" else old_value - new_value
            if gain < -m.get("max_loss", 0):
                failures.append(f"變差：{m['id']}（{old_value} → {new_value}）")
            elif m.get("role", "goal") == "goal" and gain >= m["min_gain"]:
                gains.append(m["id"])
        required = c.get("required_tasks", [])
        if required:
            need(state is not None, "契約有 required_tasks，要提供 --state")
        if state is not None:
            result["tasks"] = report = inspect_tasks(state, root)
            holds += [f"必要任務未過：{i}" for i in required if i not in report["accepted"]]
        if tree(candidate) != before:
            holds.append("驗收途中候選版被改動")

    result["gains"] = gains
    if failures:
        result["decision"], result["reasons"] = "reject", failures + holds
    elif holds:
        result["reasons"] = holds
    elif gains:
        result["decision"] = "accept_candidate"
    else:
        result["decision"], result["reasons"] = "no_gain", ["沒有量到進步"]
    if attempts:
        failed = sorted(x.split("（")[0] for x in failures)
        line = {"strategy": strategy, "lock": lock_id, "candidate": new,
                "decision": result["decision"], "failure": failed}
        with open(attempts, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return result, detail


# ---------- 寫入 ----------

@contextlib.contextmanager
def exclusive(path):
    """同一台機器、同一份檔案一次只讓一個人寫。程式中斷時系統會自動放開。"""
    with open(str(path) + ".lock", "a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Problem("別人正在寫，稍後重讀再試") from None
        yield


def commit(path, new_state, expected, reads=None, root=None):
    """expected 是你讀到的那一版。那之後有人改過狀態或你依據的檔案，就退回。"""
    path = Path(path)
    root = root or path.parent
    with exclusive(path):
        current = digest(read_json(path)) if path.exists() else "new"
        need(current == expected, f"狀態已經被改過，請重讀。現在是 {current}")
        for name, h in (reads or {}).items():
            p = inside(root, name)
            need(p.is_file() and file_sha(p) == h, f"你依據的檔案已經變了：{name}")
        inspect_tasks(new_state, root)
        write_json(path, new_state)
    return digest(new_state)


# ---------- 指令 ----------

def show(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("lock", help="鎖定契約")
    p.add_argument("contract")
    p.add_argument("--baseline", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("check", help="驗收候選版")
    p.add_argument("locked")
    p.add_argument("--baseline", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--expect-lock", help="擁有者自己保存的鎖定編號")
    p.add_argument("--state")
    p.add_argument("--root", help="證據檔所在資料夾，預設是狀態檔的位置")
    p.add_argument("--approvals", help="人看過的紀錄")
    p.add_argument("--strategy", default="default", help="這次用的方法名稱")
    p.add_argument("--report", help="完整紀錄要存到哪個檔案")
    p = sub.add_parser("tasks", help="核對任務樹")
    p.add_argument("state")
    p.add_argument("--root")
    p = sub.add_parser("commit", help="寫入狀態檔")
    p.add_argument("state")
    p.add_argument("--new", required=True)
    p.add_argument("--expected", required=True, help="讀到的狀態編號，第一次寫 new")
    p.add_argument("--reads", help="JSON 檔，寫 路徑: 指紋")
    p.add_argument("--root")
    a = ap.parse_args(argv)
    try:
        if a.action == "lock":
            outside(a.out, a.baseline, "鎖定檔")
            need(not Path(a.out).exists(), "鎖定檔已存在。要改契約請另存新檔，保留舊的")
            locked = lock(read_json(a.contract), a.baseline)
            write_json(a.out, locked)
            loose = sorted({x for row in commands(locked["contract"]) for x in row["cmd"]
                            if (Path(a.baseline) / x).is_file() and x not in locked["guarded"]})
            show({"lock": digest(locked), "guarded": list(locked["guarded"]),
                  "used_but_not_guarded": loose})
            return 0
        if a.action == "check":
            for path, what in ((a.locked, "鎖定檔"), (a.approvals, "看過的紀錄"), (a.report, "紀錄")):
                if path:
                    outside(path, a.candidate, what)
            locked = open_lock(a.locked)
            if a.expect_lock and digest(locked) != a.expect_lock:
                show({"decision": "reject", "reasons": ["鎖定檔跟擁有者保存的編號不同"]})
                return EXIT["reject"]
            state = read_json(a.state) if a.state else None
            root = a.root or (Path(a.state).parent if a.state else None)
            result, detail = check(locked, a.baseline, a.candidate, state, root,
                                   read_json(a.approvals) if a.approvals else None,
                                   str(a.locked) + ".attempts.jsonl", a.strategy)
            if a.report:
                write_json(a.report, {**result, **detail})
            show(result)
            return EXIT[result["decision"]]
        if a.action == "tasks":
            state = read_json(a.state)
            result = inspect_tasks(state, a.root or Path(a.state).parent)
            show({"state": digest(state), **result})
            return EXIT["blocked"] if result["stale"] else 0
        show({"state": commit(a.state, read_json(a.new), a.expected,
                              read_json(a.reads) if a.reads else None, a.root)})
        return 0
    except (Problem, OSError) as e:
        show({"decision": "blocked", "reasons": [str(e)]})
        return EXIT["blocked"]


if __name__ == "__main__":
    raise SystemExit(main())
