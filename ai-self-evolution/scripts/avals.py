#!/usr/bin/env python3
"""AVAls v3.9 復原候選｜比對實際測試和成果。設定 ai_native 後逐項評估 AI 運行效益。

  lock    鎖定契約（擁有者確認後做一次）
  check   驗收候選版
  advise  依同一環境的實測紀錄推薦方法與列出效益
  step    在新副本試一個已鎖定的方法，指定 --compare 時最多試兩個
  distill 蒸餾已核對的試作結果，供其他相容工作選擇起點
  resolve 登記人工查核過的中斷，保留已用次數
  status  讀取最近裁決與最佳候選
  adopt   登記已獲授權採用的最佳版本，不執行部署
  tasks   核對任務樹，列出失效與可做的任務
  commit  寫入狀態檔，版本不符就退回

會執行契約裡的指令，也會執行候選版的程式。這不是沙箱，請只在可拋棄的環境驗收不信任的內容。
"""
import argparse
import contextlib
import csv
import time
import uuid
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
CHECKERS = {"json", "text", "sha256", "command", "human", "csv_set"}
CONTRACT_KEYS = {"schema_version", "goal", "done_when", "ask_owner", "limits", "protected",
                 "tests", "outputs", "metrics", "required_tasks", "max_same_failures",
                 "env_allow", "plan", "learning", "require_declared_diff", "ai_native"}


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


def read_json(path, *, payload=None):
    def unique(pairs):
        need(len(pairs) == len({k for k, _ in pairs}), f"JSON 有重複的鍵：{path}")
        return dict(pairs)
    try:
        data = Path(path).read_bytes() if payload is None else payload
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique)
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
    def failed_read(error):
        raise error
    for base, dirs, files in os.walk(root, onerror=failed_read):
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
    need(not Path(relative).is_absolute() and not set(Path(relative).parts) & (IGNORED | {".."}),
         f"必須是範圍內可追蹤的相對路徑：{relative}")
    p = (root / relative).resolve()
    need(p == root or root in p.parents, f"路徑超出範圍：{relative}")
    return p


def outside(path, root, what):
    root = Path(root).resolve()
    need(root != Path(path).resolve() and root not in Path(path).resolve().parents, f"{what}不能放在候選版資料夾裡，否則 AI 改得到")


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


def strategies(policy):
    """Expand only explicitly authorized integer arguments. Never rewrite the lock."""
    methods = items(policy, "strategies")
    if "ranges" not in policy:
        return methods
    ranges = policy["ranges"]
    need(isinstance(ranges, dict) and ranges and set(ranges) <= {m["id"] for m in methods},
         "ranges 需要指定已授權的策略 ID")
    variants = []
    for method in methods:
        name, cmd = method["id"], method["cmd"]
        if name not in ranges:
            need(not any("{value}" in x for x in cmd), "缺少策略參數範圍")
            variants.append(method)
            continue
        spec = ranges[name]
        need(isinstance(spec, dict) and set(spec) == {"min", "max", "step"}
             and all(type(v) is int and abs(v) <= 2**31-1 for v in spec.values()),
             "範圍必須提供整數 min、max、step")
        lo, hi, step = spec["min"], spec["max"], spec["step"]
        need(step > 0 and hi >= lo and (hi-lo) % step == 0 and (hi-lo)//step < 32,
             "步長須為正、可抵達上限且每組最多 32 種")
        need(cmd[2:].count("{value}") == 1 and sum(x.count("{value}") for x in cmd) == 1,
             "參數只能取代腳本後一個完整的 {value} 引數")
        for value in range(hi, lo-1, -step):
            variants.append(dict(method, id=f"{name}@{value}",
                                 cmd=[str(value) if x == "{value}" else x for x in cmd]))
    need(len({m["id"] for m in variants}) == len(variants)
         and not set(ranges).intersection(m["id"] for m in variants), "展開後的策略名稱衝突")
    return variants


# Only a measured delta can earn a score. Protect the unit, sign, threshold
# and optional remedy in the same lock as the evaluator and its inputs.
COSTS = {"tokens", "tool_calls", "time", "resources", "rework", "context",
         "human_effort", "handoffs", "duplicate_reports", "rereads", "redundant_confirmations"}
BENEFITS = {"correctness", "completion", "autonomy", "execution", "stability",
            "recovery", "reuse", "generality"}


def validate_native(rules, metrics, methods):
    indexed = {m["id"]: m for m in metrics}
    need(isinstance(rules, dict) and rules and set(rules) <= set(indexed),
         "ai_native 須引用已鎖定的量測指標")
    for key, rule in rules.items():
        need(isinstance(rule, dict) and set(rule) - {"repair"} == {"axis", "major", "unit"},
             f"{key} 需指定 axis、major、unit，可選填 repair，不接受自評分數")
        axis = rule["axis"]
        need(text(axis) and axis in COSTS | BENEFITS and text(rule["unit"])
             and number(rule["major"]) and rule["major"] > 0, f"{key} 的效益維度、單位或門檻錯誤")
        need(indexed[key]["better"] == ("lower" if axis in COSTS else "higher"),
             f"{key} 的效益方向與維度不符")
        if "repair" in rule:
            need(text(rule["repair"]) and rule["repair"] in methods, f"{key} 修正策略未授權")


def native_effect(rule, row):
    values = (row["old"], row["best"], row["new"])
    signed = score = None
    action = "verify"
    if all(number(v) and v >= 0 for v in values):
        signed = row["new"] - row["best"]
        if rule["axis"] in COSTS:
            signed = -signed
        magnitude = 2 if abs(signed) >= rule["major"] else 1
        score = magnitude if signed > 0 else -magnitude if signed < 0 else 0
        action = {-2: "replace", -1: "simplify", 0: "review", 1: "retain", 2: "strengthen"}[score]
    return dict(row, **rule, gain=signed, score=score, action=action,
                status="verified" if score is not None else "unknown")


def prioritize_repairs(advice, observations, source):
    # A rejected alternative is evidence about that trial, never proof of a
    # defect in the best version. Do not carry the queue across input changes.
    fresh = {r["strategy"] for r in advice["choices"] if r["reason"] == "untried" and not r["blocked"]}
    queue = []
    for row in reversed(observations):
        if row["against"] != source or row["decision"] != "reject":
            continue
        for effect in row.get("effects", []):
            if effect["score"] in (-2, -1):
                queue.append(dict(metric=effect["id"], score=effect["score"], report=row["report"],
                                  strategy=effect.get("repair"), failed=row["strategy"]))
    queue.sort(key=lambda item: item["score"])
    advice["repair_queue"] = queue
    for item in queue:
        if item["strategy"] in fresh:
            advice["policy"]["native_repair"] = dict(item, previous_choice=advice["next"])
            advice["next"] = item["strategy"]
            break


def validate(c):
    need(isinstance(c, dict) and c.get("schema_version") == 5, "契約需遷移到 schema_version 5，重新確認並鎖定")
    need(type(c.get("require_declared_diff", False)) is bool, "require_declared_diff 須為布林值")
    unknown = set(c) - CONTRACT_KEYS
    need(not unknown, f"看不懂的契約欄位：{sorted(unknown)}")
    need(text(c.get("goal")), "goal 不能空白")
    done = c.get("done_when")
    need(isinstance(done, dict) and done and all(map(text, done)), "done_when 需將每項條件對應到檢查 ID")
    for key in ("ask_owner", "limits", "protected", "required_tasks", "env_allow"):
        texts(c, key)
    limit = c.get("max_same_failures", 2)
    need(type(limit) is int and limit >= 1, "max_same_failures 要是正整數")
    tests, outputs, metrics = (items(c, k) for k in ("tests", "outputs", "metrics"))
    need(tests or outputs, "至少要有一項 tests 或 outputs，否則沒有東西可以驗")
    check_ids = [row["id"] for row in tests + outputs + metrics]
    need(len(check_ids) == len(set(check_ids)), "檢查 ID 不可跨類別重複")
    for label in done:
        refs = texts(done, label, required=True)
        need(set(refs) <= set(check_ids), f"{label} 引用了未知檢查")
    plan = c.get("plan", {})
    need(isinstance(plan, dict) and all(map(text, plan)), "plan 必須是任務 ID 到依賴的對照表")
    for key in plan:
        deps = texts(plan, key)
        need(len(set(deps)) == len(deps) and set(deps) <= set(plan), f"{key} 依賴錯誤")
    TopologicalSorter(plan).prepare()
    need(set(c.get("required_tasks", [])) <= set(plan), "必要任務必須在 plan 中鎖定")
    for t in tests:
        valid_command(t, t["id"])
        need(type(t.get("min_cases", 1)) is int and t.get("min_cases", 1) >= 1,
             f"{t['id']} 的 min_cases 要是正整數")
        need(type(t.get("fixes", False)) is bool, f"{t['id']} 的 fixes 要是 true 或 false")
        if t.get("fixes"):
            need(text(t.get("expected_failure")), f"{t['id']} 缺預期失敗訊息 expected_failure")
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
        if "target" in m:
            need(number(m["target"]), f"{m['id']} 的 target 必須是數字")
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
        if kind == "csv_set":
            texts(o, "columns", required=True)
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
         or any(o.get("checker") in {"text", "json", "human", "sha256"} for o in outputs),
         "沒有辦法證明進步：請加 fixes 測試、goal 指標或有檢查器的成品")
    if "learning" in c:
        policy = c["learning"]
        need(isinstance(policy, dict) and
             set(policy) - {"ranges", "inputs"} == {"strategies", "max_steps", "until"},
             "learning 需要 strategies、max_steps、until")
        need(type(policy["max_steps"]) is int and policy["max_steps"] > 0, "max_steps 必須是正整數")
        if "inputs" in policy:
            names = texts(policy, "inputs", required=True)
            need(len(names) == len(set(names)), "inputs 不可重複")
        methods = items(policy, "strategies")
        need(methods, "策略清單不能空白")
        goals = {m["id"]: m for m in metrics if m.get("role", "goal") == "goal"}
        stop = policy["until"]
        need(isinstance(stop, dict) and stop and set(stop) == set(goals)
             and all(map(number, stop.values())), "until 需指定所有目標指標的停止值")
        for method in methods:
            valid_command(method, method["id"])
            cmd = method["cmd"]
            need(len(cmd) >= 2 and cmd[0] == "{python}" and cmd[1].endswith(".py")
                 and not cmd[1].startswith("-") and cmd[1] in method["files"],
                 "策略限明列於 files 的本地 Python 腳本")
        methods = strategies(policy)
        need(len({tuple(m["cmd"]) for m in methods}) == len(methods), "策略命令不可重複")
        need(not plan and not any(o.get("checker") == "human" for o in outputs),
             "自動試作限單步且能自動驗收的契約，多步或人工工作請用 check")
    if "ai_native" in c:
        validate_native(c["ai_native"], metrics, {m["id"] for m in strategies(c.get("learning", {}))})
    return c


def commands(contract):
    rows = items(contract, "tests") + items(contract, "metrics")
    rows += strategies(contract.get("learning", {}))
    return rows + [o for o in items(contract, "outputs") if o.get("checker") == "command"]


def lock(contract, baseline):
    """記下舊版全貌，並把負責判分的檔案一起鎖住。"""
    validate(contract)
    files = tree(baseline)
    need(files, "舊版資料夾是空的")
    for o in items(contract, "outputs"):
        if o.get("checker") == "csv_set":
            csv_rows(inside(baseline, o["path"]), o["columns"])
    for method in items(contract.get("learning", {}), "strategies"):
        name = method["cmd"][1]
        need(name in files and inside(baseline, name).is_file(), "策略腳本缺失或路徑不符")
    guarded = set()
    for p in contract.get("protected", []):
        found = matches(files, [p])
        need(found, f"protected 找不到檔案：{p}")
        guarded |= found
    checked_commands = commands(contract)
    for row in checked_commands:
        for f in row["files"]:
            found = matches(files, [f])
            need(found, f"{row['id']} 的 files 找不到：{f}")
            guarded |= found
    for f in contract.get("learning", {}).get("inputs", []):
        need(f in files and f not in guarded and all(f not in row["cmd"][:2] for row in checked_commands),
             "inputs 須是現有資料檔，不可與 protected 或命令執行檔及依賴重疊")
        guarded.add(f)
    return {"contract": contract, "baseline": digest(files), "run_id": uuid.uuid4().hex,
            "guarded": {f: files[f] for f in sorted(guarded)}}


def open_lock(path):
    locked = read_json(path)
    need(isinstance(locked, dict) and set(locked) - {"ledger"} == {"contract", "baseline", "guarded", "run_id"}
         and ("ledger" not in locked or locked["ledger"] == "v1")
         and isinstance(locked["guarded"], dict), "這不是 lock 產生的檔案")
    validate(locked["contract"])
    return locked


# ---------- 執行 ----------

def execute(row, source, env_allow, *, destination=None, expected=None):
    """每次都在全新的副本執行，不碰原件。"""
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR")
    env = {k: os.environ[k] for k in (*keep, *env_allow) if k in os.environ}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    cmd = [sys.executable if a == "{python}" else a for a in row["cmd"]]
    with tempfile.TemporaryDirectory(prefix="avals-") as d, tempfile.TemporaryFile() as log:
        work = Path(d) / "work"
        shutil.copytree(source, work, ignore=shutil.ignore_patterns(*IGNORED))
        if expected is not None:
            need(digest(tree(work)) == expected, "試作前來源有變動")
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
        if code == 0 and destination is not None:
            tree(work)
            shutil.copytree(work, destination, ignore=shutil.ignore_patterns(*IGNORED))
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
    # pytest 的失敗案例也屬於已執行，收集錯誤另算。
    summaries = re.findall(r"^.*?\b(?:passed|failed)\b.*? in [0-9.]+s.*$", output, re.M)
    if summaries:
        return sum(int(n) for n in re.findall(r"(\d+) (?:passed|failed)\b", summaries[-1]))
    passed = re.findall(r"\b(\d+) passed\b", output)
    return int(passed[-1]) if passed else 0


def run_test(t, source, env_allow):
    status, output = execute(t, source, env_allow)
    cases = count_cases(output, t.get("count"))
    if status == "fail" and re.search(
            r"\ATraceback \(most recent call last\):|^ERROR[: ]|^FAILED .*errors=|^.*\b[1-9]\d* errors?\b.* in [0-9.]+s", output, re.M):
        status = "test_error"
    if status == "fail" and cases == 0 and "Traceback (most recent call last)" in output:
        status = "test_error"
    if status in ("pass", "fail") and cases < t.get("min_cases", 1):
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


def csv_rows(path, columns):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        need(next(reader, None) == columns, "CSV 欄位不符")
        rows = set()
        for row in reader:
            need(len(row) == len(columns), "CSV 列長度錯誤")
            rows.add(tuple(row))
        need(rows, "CSV 沒有資料")
        return rows


def check_output(o, candidate, env_allow, approved, baseline):
    """每種成品各有檢查器。沒有檢查器的一律是 unverified。"""
    kind = o.get("checker")
    p = inside(candidate, o["path"])
    if not p.is_file():
        return "fail", "檔案不存在"
    if kind is None:
        return "unverified", "沒有檢查器"
    if kind == "csv_set":
        original = csv_rows(inside(baseline, o["path"]), o["columns"])
        try:
            current = csv_rows(p, o["columns"])
        except (Problem, csv.Error, UnicodeError) as e:
            return "fail", str(e)
        if original != current:
            return "fail", f"缺少 {len(original - current)} 種原始列，新增 {len(current - original)} 種列"
        return "pass", ""
    if kind == "human":
        return ("pass", "") if o["id"] in approved else ("needs_human", "等你看過")
    if kind == "sha256":
        return ("pass", "") if file_sha(p) == o["sha256"] else ("fail", "內容不符")
    if kind == "command":
        return execute(o, candidate, env_allow)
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
    good, stale, proofs = set(), {}, {}
    for i in order:
        t = tasks[i]
        if t["state"] != "accepted":
            continue
        why = [f"前提未過：{d}" for d in t.get("deps", []) if d not in good]
        if t.get("upstream", {}) != {d: proofs.get(d) for d in t.get("deps", [])}:
            why.append("缺少或使用過期的上游版本，需重驗")
        if not t.get("evidence"):
            why.append("沒有證據檔")
        for key in ("evidence", "based_on"):
            for path, expected in t.get(key, {}).items():
                p = inside(root, path)
                if not p.is_file():
                    why.append(f"檔案不存在：{path}")
                elif key == "evidence" and not p.stat().st_size:
                    why.append(f"空白證據檔：{path}")
                elif file_sha(p) != expected:
                    why.append(f"內容已變：{path}")
        if why:
            stale[i] = why
        else:
            good.add(i)
            proofs[i] = digest({k: t.get(k, {}) for k in ("id", "evidence", "based_on", "upstream")})
    ready = [i for i in order if (tasks[i]["state"] == "pending" or i in stale)
             and set(tasks[i].get("deps", [])) <= good]
    return {"accepted": sorted(good), "stale": stale, "ready": ready, "total": len(tasks),
            "proofs": proofs, "next": ready[0] if ready else None,
            "inputs": {i: {d: {"proof": proofs[d], "files": tasks[d]["evidence"]}
                           for d in tasks[i].get("deps", [])} for i in ready},
            "waiting": {i: t["state"] for i, t in tasks.items()
                        if i not in good and i not in ready and i not in stale}}


# ---------- 驗收 ----------

def stuck(rows, strategy, lock_id, limit):
    """同一方法連續用不同的候選版犯同樣的錯，達到上限就停。"""
    same, seen = None, set()
    for r in reversed([r for r in rows if r["strategy"] == strategy and r["lock"] == lock_id]):
        if r["decision"] in ("blocked", "no_gain"):
            continue   # 環境問題不算方法失敗
        if r["decision"] == "accept_candidate" or (same is not None and r["failure"] != same):
            break
        same = r["failure"]
        seen.add(r["candidate"])
    return len(seen) >= limit


def changes(old, new):
    return dict(added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()),
                changed=sorted(k for k in old.keys() & new.keys() if old[k] != new[k]))


def check(locked, baseline, candidate, state=None, root=None, approvals=None,
          *, progress, strategy="default", trial=False, declared=None, best_source=None):
    c = locked["contract"]
    lock_id = digest(locked)
    result = {"decision": "blocked", "reasons": [], "lock": lock_id}
    why = result["reasons"]
    detail = {"tests": [], "outputs": [], "metrics": []}
    rules = c.get("ai_native", {})
    if rules:
        # Early exits (including modified judges) cannot supply evidence.
        effects = {key: native_effect(rule, dict(id=key, old=None, best=None, new=None))
                   for key, rule in rules.items()}
        result["effects"] = list(effects.values())

    before = tree(candidate)
    new = result["candidate"] = digest(before)
    original = tree(baseline)
    if digest(original) != locked["baseline"]:
        why.append("舊版被改過，跟鎖定時不同")
        return result, detail
    first = progress["best"] == locked["baseline"]
    previous = original if first else progress.get("inventory")
    if previous is None:
        # Older locks did not retain the winning file list.
        if new == progress["best"]:
            previous = before
        else:
            need(best_source, "舊進度缺最佳清冊，請提供 --best-source 最佳副本")
            previous = tree(best_source)
    need(digest(previous) == progress["best"], "最佳副本或清冊不符")
    diff = result["diff"] = changes(previous, before)
    result["against"] = progress["best"]
    detail["from_baseline"] = changes(original, before)
    if not trial and c.get("require_declared_diff") and declared is None:
        why.append("契約要求 --declared-diff 申報差異")
        return result, detail
    if declared is not None:
        detail["declared_diff"] = declared
        if declared != diff:
            result.update(decision="reject", reasons=["申報差異與實際檔案不符"])
            return result, detail
    if new == locked["baseline"] and first:
        result["decision"] = "no_gain"
        why.append("候選版跟舊版完全相同")
        return result, detail

    rows = [r for r in progress["attempts"] if "scope" not in r]
    recheck = new == progress["best"] and not first
    if not trial and not recheck and stuck(rows, strategy, lock_id, c.get("max_same_failures", 2)):
        why.append("這個方法已用不同候選版犯同樣的錯，先換方法再驗")
        result["stop_strategy"] = True
        return result, detail

    wrong = [f"被改或被刪：{f}" for f, h in locked["guarded"].items() if before.get(f) != h]
    patterns = c.get("protected", []) + [f for row in commands(c) for f in row["files"]]
    wrong += [f"受保護的位置多了檔案：{f}"
              for f in sorted(matches(before, patterns) - set(locked["guarded"]))]

    if diff["removed"] or (isinstance(approvals, dict) and "removed" in approvals):
        mapping = approvals.get("removed") if isinstance(approvals, dict) else None
        if not (isinstance(mapping, dict) and sorted(mapping) == diff["removed"]
                and all(v is None or (text(v) and v in before) for v in mapping.values())
                and approvals.get("candidate") == new and approvals.get("lock") == lock_id
                and approvals.get("against") == progress["best"]):
            wrong.append("檔案消失或改名缺少相符核准，請核對 diff.removed")
    if not first and new == locked["baseline"]:
        wrong.append("候選退回原始基準，不能取代最佳版本")
    failures, holds, gains, unmet = list(wrong), [], [], []
    if not wrong:   # 判分的檔案被動過，就不必再跑
        allow = c.get("env_allow", [])
        for t in items(c, "tests"):
            r = run_test(t, candidate, allow)
            if t.get("fixes") and first:
                old = r["baseline"] = run_test(t, baseline, allow)
                if old["status"] == "fail" and t["expected_failure"] in old["log"]:
                    if r["status"] == "pass":
                        gains.append(t["id"])
                elif old["status"] != "pass":
                    holds.append(f"{t['id']}：舊版未有效重現指定缺陷（{old['status']}）")
            detail["tests"].append(r)
            if r["status"] == "fail":
                failures.append(f"測試失敗：{t['id']}")
            elif r["status"] != "pass":
                holds.append(f"測試沒有有效結果：{t['id']}（{r['status']}）")
        ok = set()
        if approvals:
            need(isinstance(approvals, dict) and isinstance(approvals.get("approved"), list),
                 "看過的紀錄要有 candidate 和 approved")
            if (approvals.get("candidate") == new and approvals.get("lock") == lock_id
                    and approvals.get("against") == progress["best"]):
                ok = set(texts(approvals, "approved"))
                need(set(texts(approvals, "improved")) <= ok, "改善項目必須經過核准")
                need(ok <= {o["id"] for o in items(c, "outputs") if o.get("checker") == "human"},
                     "核准的項目不在人工驗收清單")
        for o in items(c, "outputs"):
            status, note = check_output(o, candidate, allow, ok, baseline)
            r = {"id": o["id"], "status": status, "note": note}
            if status == "pass" and o["checker"] == "human":
                if o["id"] in texts(approvals, "improved"):
                    gains.append(o["id"])
            elif status == "pass" and first:
                r["baseline"] = check_output(o, baseline, allow, set(), baseline)[0]
                if r["baseline"] == "fail" and o["checker"] != "command":
                    gains.append(o["id"])
                elif r["baseline"] not in ("pass", "fail"):
                    holds.append(f"{o['id']}：舊版成品無法驗證")
            detail["outputs"].append(r)
            if status == "fail":
                failures.append(f"成品不合格：{o['id']}（{note}）")
            elif status != "pass":
                holds.append(f"成品未驗證：{o['id']}（{note or status}）")
        for m in items(c, "metrics"):
            old_value, old_log = measure(m, baseline, allow)
            new_value, new_log = measure(m, candidate, allow)
            peak = progress["peaks"].get(m["id"], old_value)
            r = {"id": m["id"], "old": old_value, "best": peak, "new": new_value}
            detail["metrics"].append(r | {"old_log": old_log, "new_log": new_log})
            if m["id"] in rules:
                if old_value is not None and new_value is not None:
                    r["best"] = (max if m["better"] == "higher" else min)(peak, old_value)
                effect = effects[m["id"]]
                effect.update(native_effect(rules[m["id"]], r))
                if effect["score"] is None:
                    holds.append(f"AI 效益未知：{m['id']}")
                    continue
                if effect["score"] < 0:
                    failures.append(f"AI 效益退步：{m['id']}（{effect['score']}）")
            if old_value is None or new_value is None:
                holds.append(f"量不到數字：{m['id']}")
                continue
            direction = 1 if m["better"] == "higher" else -1
            old_value = (max if direction == 1 else min)(peak, old_value)
            detail["metrics"][-1]["best"] = r["best"] = old_value
            result.setdefault("metrics", []).append(r)
            if "target" in m and direction * (new_value - m["target"]) < 0:
                failures.append(f"未達必要門檻：{m['id']}")
            gain = direction * (new_value - old_value)
            # 沒指定絕對門檻的目標，至少要維持相對原始版的最小改善。
            if (m.get("role", "goal") == "goal" and "target" not in m
                    and direction * (new_value - r["old"]) < m["min_gain"]):
                unmet.append(f"未達原始改善要求：{m['id']}")
            if m["id"] not in rules and gain < -m.get("max_loss", 0):
                failures.append(f"變差：{m['id']}（{old_value} → {new_value}）")
            elif m.get("role", "goal") == "goal" and gain >= m["min_gain"]:
                gains.append(m["id"])
        required = c.get("required_tasks", [])
        if required or c.get("plan"):
            need(state is not None, "契約有計畫，要提供 --state")
        if state is not None:
            result["state"] = digest(state)
            result["tasks"] = report = inspect_tasks(state, root)
            if c.get("plan"):
                if {t["id"]: t.get("deps", []) for t in state["tasks"]} != c["plan"]:
                    failures.append("任務或依賴與鎖定計畫不符")
                if Path(root).resolve() != Path(candidate).resolve():
                    holds.append("鎖定計畫需使用候選目錄內的任務證據")
            holds += [f"必要任務未過：{i}" for i in required if i not in report["accepted"]]
        if digest(tree(baseline)) != locked["baseline"]:
            holds.append("驗收途中原始基準被改動")
        if tree(candidate) != before:
            holds.append("驗收途中候選版被改動")

    result["gains"] = gains
    if failures and holds:
        result["inconclusive"] = True
    if failures:
        result["decision"], result["reasons"] = "reject", failures + holds
    elif holds:
        result["reasons"] = holds
    elif unmet:
        result.update(decision="no_gain", reasons=unmet)
    elif recheck:
        result.update(decision="no_gain", reasons=["重驗最佳候選通過，沒有新改善"], reverified=True)
    elif rules and not any(e["score"] > 0 for e in result["effects"]):
        result.update(decision="no_gain", reasons=["沒有實測的 AI 運行改善"])
    elif gains:
        result["decision"] = "accept_candidate"
        detail["inventory"] = before
    else:
        result["decision"], result["reasons"] = "no_gain", ["沒有量到進步"]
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


def progress_path(path):
    return Path(str(path) + ".progress.json")


def ledger_file(locked):
    base = Path(os.environ.get("AVALS_LEDGER_DIR", Path.home()/".local"/"state"/"avals"))
    need(base.is_absolute() and not base.is_symlink(), "進度核對目錄須為實體絕對路徑")
    return base / (digest(locked) + ".json")


@contextlib.contextmanager
def ledger_lock(locked, path, roots, *, create=False):
    if "ledger" not in locked:
        yield
        return
    marker = ledger_file(locked)
    for root in roots:
        if root:
            outside(marker.parent, root, "進度核對目錄")
            outside(root, marker.parent, "工作目錄")
    outside(path, marker.parent, "工作進度")
    outside(marker.parent, str(path) + ".reports", "進度核對目錄")
    if create:
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    need(not marker.is_symlink() and not Path(str(marker)+".lock").is_symlink(), "核對檔不可為捷徑")
    need(create or marker.is_file(), "缺少外部進度核對檔，請找回最新紀錄")
    with exclusive(marker):
        if create:
            need(not marker.exists(), "進度核對檔已存在")
        yield


def checkpoint(book):
    return dict(lock=book["lock"], revision=book["revision"], progress=digest(book))


def verify_checkpoint(path, locked):
    marker = ledger_file(locked)
    expected = read_json(marker)
    current = read_json(path)
    need(expected == checkpoint(current), "進度倒退或與外部核對檔不符，請查核最新備份與 .next 檔")
    return current


def save_book(path, book, locked, *, create=False):
    if "ledger" not in locked:
        write_json(path, book)
        return
    if create:
        book["revision"] = 0
    else:
        current = verify_checkpoint(path, locked)
        need(current["revision"] == book["revision"], "進度已變更，請重讀")
        book["revision"] += 1
    # Stage the complete next snapshot. Never run a trial before its reservation is durable.
    stage = Path(str(path) + ".next")
    need(not stage.exists() and not stage.is_symlink(), "上次寫入中斷，請先核對 .next 檔")
    write_json(stage, book)
    write_json(ledger_file(locked), checkpoint(book))
    os.replace(stage, path)


def initial(locked):
    return {"lock": digest(locked), "baseline": locked["baseline"], "best": locked["baseline"],
            "current": locked["baseline"], "peaks": {}, "attempts": [], "adoptions": []}


def snapshot(book):
    return {k: book[k] for k in ("lock", "baseline", "current", "best", "peaks")} | {
        "rounds": len(book["attempts"]), "last": book["attempts"][-1] if book["attempts"] else None}


def read_book(path, locked):
    book = verify_checkpoint(path, locked) if "ledger" in locked else read_json(path)
    if "ledger" in locked:
        need(not Path(str(path)+".next").exists(), "上次寫入中斷，請先核對 .next 檔")
        if book["best"] != book["baseline"]:
            need(digest(book["inventory"]) == book["best"], "最佳清冊失效")
        for row in book["attempts"]:
            folder = Path(str(path) + ".reports")
            report = folder / row["report"]
            need(report.parent == folder and not report.is_symlink()
                 and file_sha(report) == row["report_sha256"], "歷史驗收報告已失效")
    need(book["lock"] == digest(locked) and book["baseline"] == locked["baseline"],
         "進度與鎖定版本不一致")
    rows = book["attempts"]
    wins = [r for r in rows if r["decision"] == "accept_candidate"]
    need(book["best"] == (wins[-1]["candidate"] if wins else book["baseline"]), "歷史最佳紀錄不一致")
    need(book["peaks"] == (wins[-1]["peaks"] if wins else {}), "最佳指標紀錄不一致")
    if wins:
        last = wins[-1]
        receipt = Path(str(path) + ".reports") / last["report"]
        need(file_sha(receipt) == last["report_sha256"], "最佳候選驗收報告已失效")
    need(book["current"] == (book["adoptions"][-1]["candidate"] if book["adoptions"]
                             else book["baseline"]), "採用紀錄不一致")
    return book


def preview(book, locked, path, candidate, state_path):
    """Read-only handoff. A matching snapshot never skips a required release check."""
    info = snapshot(book)
    info["checkpoint"] = checkpoint(book) if "ledger" in locked else None
    info["pending"] = book.get("pending")
    contract = locked["contract"]
    info["goal"] = contract["goal"]
    info["done_when"] = contract["done_when"]
    if candidate:
        fp = digest(tree(candidate))
        info.update(candidate=fp, matches_best=fp == book["best"],
                    matches_current=fp == book["current"])
    if state_path:
        need(candidate and contract.get("plan"), "檢視任務需要 --candidate 及已鎖定的 plan")
        state = read_json(state_path)
        tasks = inspect_tasks(state, candidate)
        need({t["id"]: t.get("deps", []) for t in state["tasks"]} == contract["plan"],
             "任務或依賴與鎖定計畫不符")
        info.update(state=digest(state), tasks=tasks)
        info["remaining"] = sorted(set(contract.get("required_tasks", [])) - set(tasks["accepted"]))
    wins = [row for row in book["attempts"] if row["decision"] == "accept_candidate"]
    if wins:
        last = wins[-1]
        receipt = Path(str(path) + ".reports") / last["report"]
        info["best_report"] = str(receipt)
    return info


def record(book, result, detail, strategy, path, locked, *, defer=False):
    if result["decision"] == "accept_candidate":
        book["best"] = result["candidate"]
        book["inventory"] = detail["inventory"]
        values = {r["id"]: r for r in result.get("metrics", [])}
        for m in items(locked["contract"], "metrics"):
            row = values[m["id"]]
            best = max if m["better"] == "higher" else min
            book["peaks"][m["id"]] = best(row["best"], row["new"])
    result.update(best=book["best"], current=book["current"], baseline=book["baseline"])
    line = {k: result[k] for k in ("lock", "candidate", "decision", "reasons", "seconds", "test_cases")}
    # 僅將有實際拒絕原因的輪次用作重複失敗判斷。
    line.update(reverified=result.get("reverified", False), strategy=strategy,
                failure=sorted(x.split("（")[0] for x in result["reasons"]),
                gains=result.get("gains", []), against=result.get("against", book["best"]))
    if "comparison" in result:
        line["comparison"] = result["comparison"]["id"]
    if "trial" in result:
        line["scope"] = result["trial"]["scope"]
        line["inconclusive"] = result.get("inconclusive", False)
    if "tasks" in result:
        line["state"] = result["state"]
        tasks = result["tasks"]
        line.update(accepted=len(tasks["accepted"]), total=tasks["total"], next=tasks["next"])
    if result["decision"] == "accept_candidate":
        line["peaks"] = book["peaks"].copy()
    report_dir = Path(str(path) + ".reports")
    report_dir.mkdir(exist_ok=True)
    report = report_dir / (uuid.uuid4().hex + ".json")
    result["report"] = str(report)
    write_json(report, {**result, **detail})
    line.update(report=report.name, report_sha256=file_sha(report))
    if "trial" in result:
        book.pop("pending", None)
    book["attempts"].append(line)
    if not defer:
        save_book(path, book, locked)


# ---------- 已核准的策略試作 ----------

def portable_scope(locked):
    import learning
    import platform
    # Input bytes are locked locally, but can differ between projects.
    inputs = set(locked["contract"]["learning"].get("inputs", []))
    guards = {k: v for k, v in locked["guarded"].items() if k not in inputs}
    return digest([locked["contract"], guards, sys.version, sys.executable, platform.system(),
                   platform.machine(), file_sha(__file__), file_sha(learning.__file__),
                   {key: os.getenv(key) for key in locked["contract"].get("env_allow", [])}])


def runtime_scope(locked):
    return digest([digest(locked), portable_scope(locked)])


def verified_history(path, book, scope):
    observations, trials, best, comparisons = [], 0, None, []
    pair = None
    previous, seen, trial_ids = book["baseline"], set(), set()
    for row in book["attempts"]:
        receipt = Path(str(path) + ".reports") / row["report"]
        need(receipt.parent == Path(str(path) + ".reports") and not receipt.is_symlink()
             and file_sha(receipt) == row["report_sha256"], "歷史驗收報告已失效")
        raw = read_json(receipt)
        need(all(raw.get(k) == row[k] for k in ("decision", "candidate", "lock", "strategy",
                                                "seconds", "reasons"))
             and row["lock"] == book["lock"], "驗收摘要與原始報告不符")
        need(row["report"] not in seen and row["against"] == raw.get("against", previous) == previous,
             "歷史試作重複或比較版本不連續")
        seen.add(row["report"])
        if row["decision"] == "accept_candidate":
            previous, best = raw["candidate"], raw
        if pair:
            need(raw.get("comparison", {}).get("id") == pair["id"], "缺少配對報告")
        if "trial" not in raw:
            need("scope" not in row, "缺少試作來源")
            continue
        trials += 1
        trial = raw["trial"]
        need(trial["scope"] == row["scope"] and trial["source"] == row["against"] == raw["against"]
             and trial["strategy"] == row["strategy"], "策略或來源不符")
        need(text(trial["id"]) and trial["id"] not in trial_ids, "試作編號重複或無效")
        trial_ids.add(trial["id"])
        if "pair" in trial:
            if pair:
                need(pair["source"] == trial["source"] and pair["scope"] == trial["scope"]
                     and pair["id"] == trial["pair"] and pair["position"] != trial["position"],
                     "對照來源不一致")
                pair = None
            elif "comparison" in raw:
                need(len(raw["comparison"]["arms"]) == 1 and row["decision"] == "blocked",
                     "對照缺少另一份報告")
            else:
                pair = dict(id=trial["pair"], source=trial["source"], scope=trial["scope"],
                            position=trial["position"])
        need(row.get("comparison") == raw.get("comparison", {}).get("id"), "對照摘要不符")
        if row["scope"] == scope:
            if "comparison" in raw:
                comparisons.append(raw["comparison"])
            observations.append(dict(row, measured={m["id"]: m for m in raw.get("metrics", [])},
                                     effects=raw.get("effects", []),
                                     automatic=raw.get("auto"), pair_id=trial.get("pair"),
                                     deferred=raw.get("deferred_strategy"), decision="blocked" if raw.get("inconclusive")
                                     else row["decision"],
                                     failure=sorted(x.split("（")[0] for x in raw["reasons"])))
            if "comparison" in raw and trial["position"] == 0 and len(raw["comparison"]["arms"]) == 2:
                # Storage puts the winner last. Learning needs execution order.
                observations[-2:] = reversed(observations[-2:])
    need(not pair, "對照紀錄不完整")
    return observations, trials, best, comparisons


OUTCOMES = ("accept_candidate", "reject", "no_gain")


def distill(a, locked, book, observations):
    need("pending" not in book, "先處理中斷的試作")
    need(digest(tree(a.baseline)) == locked["baseline"], "基準版本不符")
    outside(a.out, a.baseline, "經驗檔")
    outside(a.out, str(progress_path(a.locked))+".reports", "經驗檔")
    methods = {m["id"]: digest(m) for m in strategies(locked["contract"]["learning"])}
    counts, evidence = {}, []
    for row in observations:
        if row["decision"] in OUTCOMES:
            key = methods[row["strategy"]]
            counts.setdefault(key, dict.fromkeys(OUTCOMES, 0))[row["decision"]] += 1
            evidence.append(row["report_sha256"])
    need(evidence, "缺少本環境可驗證的試作結果")
    data = dict(schema="avals-experience-1", source_lock=book["lock"],
                scope=portable_scope(locked), counts=counts, evidence=digest(evidence))
    payload = json.dumps(data, sort_keys=True, indent=2).encode()
    with open(a.out, "xb") as f:
        f.write(payload)
    show({"sha256": sha(payload), "observations": len(evidence), "strategies": len(counts)})
    return 0


def read_experience(a, locked):
    if a.experience is None and a.expect_experience is None:
        return None
    need(text(a.experience) and text(a.expect_experience), "需同時提供經驗檔與獨立保存的 SHA-256")
    payload = Path(a.experience).read_bytes()
    need(sha(payload) == a.expect_experience, "經驗檔指紋不符")
    data = read_json(a.experience, payload=payload)
    need(isinstance(data, dict) and set(data) == {"schema", "source_lock", "scope", "counts", "evidence"}
         and data["schema"] == "avals-experience-1"
         and all(re.fullmatch("[0-9a-f]{64}", data[k]) for k in ("source_lock", "evidence")),
         "經驗格式錯誤")
    need(data["source_lock"] != digest(locked), "同一工作直接讀取本地實測")
    need(data["scope"] == portable_scope(locked), "經驗與契約、保護檔案或執行環境不符")
    policy = locked["contract"]["learning"]
    known = {digest(m): m["id"] for m in strategies(policy)}
    counts = data["counts"]
    need(isinstance(counts, dict) and counts and set(counts) <= set(known), "經驗含未知方法或缺少紀錄")
    for row in counts.values():
        need(isinstance(row, dict) and set(row) == set(OUTCOMES)
             and all(type(n) is int and n >= 0 for n in row.values()) and sum(row.values()) > 0,
             "經驗次數無效")
    need(sum(sum(row.values()) for row in counts.values()) <= policy["max_steps"], "經驗超過試作上限")
    return {known[key]: row for key, row in counts.items()}


def advice(book, locked, scope, history, hints):
    from learning import rank
    contract = locked["contract"]
    policy = contract["learning"]
    observations, trials, best, comparisons = history
    cold = not book["attempts"] and not book.get("interruptions") and "pending" not in book
    advice = rank(strategies(policy), observations, book["best"], contract.get("max_same_failures", 2),
                  ranges=policy.get("ranges"), hints=hints if cold else None)
    costs = sum(r["seconds"] for r in observations) + sum(x["preflight_seconds"] for x in comparisons)
    wins = sum(r["decision"] == "accept_candidate" for r in observations)
    reserved = book.get("interruptions", []) + ([book["pending"]] if "pending" in book else [])
    need(all(type(x.get("slots", 1)) is int and x.get("slots", 1) in (1, 2) for x in reserved),
         "中斷次數格式錯誤")
    used = trials + sum(x.get("slots", 1) for x in reserved)
    metrics = {m["id"]: m for m in best["metrics"]} if best else {}
    deltas = {}
    for m in items(contract, "metrics"):
        if m["id"] in metrics:
            value = metrics[m["id"]]
            deltas[m["id"]] = {"baseline": value["old"], "best_candidate": value["new"],
                                "delta": value["new"] - value["old"]}
    targets = policy["until"]
    directions = {m["id"]: 1 if m["better"] == "higher" else -1 for m in items(contract, "metrics")}
    reached = best is not None and all(directions[k]*(metrics[k]["new"]-v) >= 0
                                       for k, v in targets.items())
    stop = ("interrupted" if "pending" in book else "target_reached" if reached else
            "step_limit" if used >= policy["max_steps"] else "exhausted" if not advice["next"] else None)
    if stop:
        advice["next"] = None
    elif "ai_native" in contract:
        prioritize_repairs(advice, observations, book["best"])
    if hints:
        advice["experience"] = {"applied": cold and not stop}
    advice["last_comparison"] = comparisons[-1] if comparisons else None
    outcomes = {k: sum(r["decision"] == k for r in observations)
                for k in (*OUTCOMES, "blocked", "not_selected")}
    return dict(advice, stop=stop, scope=scope, source=book["best"], current=book["current"],
                pending=book.get("pending"), used=used, remaining=policy["max_steps"]-used,
                metrics=deltas, benefit={"observed_steps": len(observations), "wins": wins,
                "seconds": round(costs, 4), "seconds_per_win": round(costs/wins, 4) if wins else None,
                "tokens": None, "fees": None, "outcomes": outcomes, "comparisons": len(comparisons)},
                excluded_steps=trials-len(observations))


def exploration(plan, observations):
    """Count actual, eligible deferrals only. No inference from older receipts."""
    alt = plan["alternative"]
    failed = (plan["retry_review"] or {}).get("failures", {})
    if not alt or alt["kind"] != "explore" or alt["strategy"] in failed or plan["next"] in failed:
        return None
    name = alt["strategy"]
    sources = set()
    for row in reversed(observations):
        if (row["strategy"] != plan["next"] or row["decision"] != "accept_candidate"
                or row.get("deferred") != name):
            break
        sources.add(row["against"])
    return dict(strategy=name, deferred_sources=len(sources), suggest_compare=len(sources) >= 2)


def retry_review(book, plan, observations):
    """Excluded evidence must not rank methods, but a past rejection still merits review."""
    choices = {plan["next"]}
    if plan["alternative"]:
        choices.add(plan["alternative"]["strategy"])
    tested = {r["strategy"] for r in observations if r["decision"] != "blocked"}
    failures = {}
    for row in book["attempts"]:
        name = row["strategy"]
        if (name in choices - tested and "scope" in row and row["scope"] != plan["scope"]
                and row["decision"] == "reject" and not row.get("inconclusive")):
            failures[name] = dict(reasons=row["reasons"], report=row["report"])
    if failures:
        return dict(failures=failures, id=digest([book, plan["scope"], plan["next"],
                                                 plan["alternative"], failures]))
    return None


def run_method(a, locked, book, plan, name, dest):
    c = locked["contract"]
    source = book["best"]
    method = next(r for r in strategies(c["learning"]) if r["id"] == name)
    status, log = execute(method, a.source, c.get("env_allow", []), destination=dest, expected=source)
    if status == "pass":
        result, detail = check(locked, a.baseline, dest, progress=book, strategy=name, trial=True,
                               best_source=a.source)
    else:
        result = dict(decision="blocked", reasons=[f"策略執行未完成 {status}"], lock=book["lock"],
                      candidate=None)
        detail = dict(tests=[], metrics=[], outputs=[])
    result.update(against=source, strategy=name, test_cases=sum(t["cases"] for t in detail["tests"]))
    if a.auto:
        result["auto"] = plan["auto"]
    if a.reviewed_retry and name in plan["retry_review"]["failures"]:
        detail["reviewed_retry"] = plan["retry_review"]
    detail.update(strategy_log=log, strategy_status=status, selection=plan["choices"], policy=plan["policy"])
    return result, detail


def paired_step(a, path, locked, book, plan, started):
    from learning import compare
    primary = plan["next"]
    alt = plan["alternative"]
    names = [primary, alt["strategy"]]
    source = book["best"]
    pending = dict(id=uuid.uuid4().hex, strategy=primary, source=source, scope=plan["scope"],
                   out=str(Path(a.out).resolve()), alternative=names[1], slots=1)
    if plan.get("experience", {}).get("applied"):
        pending["experience_sha256"] = a.expect_experience

    def unchanged():
        need(open_lock(a.locked) == locked and read_json(path) == book
             and digest(tree(a.baseline)) == locked["baseline"] and digest(tree(a.source)) == source
             and runtime_scope(locked) == plan["scope"], "對照中依據已變動，先人工查核")

    preflight = time.monotonic() - started
    results, details, folders = [], [], []
    with tempfile.TemporaryDirectory(prefix="avals-pair-") as tmp:
        for i, name in enumerate(names):
            pending["slots"] = i + 1
            book["pending"] = pending
            save_book(path, book, locked)
            trial = dict(id=uuid.uuid4().hex, strategy=name, source=source, scope=plan["scope"],
                         out=None, pair=pending["id"], position=i)
            if i == 0 and "experience_sha256" in pending:
                trial["experience_sha256"] = a.expect_experience
            folders.append(Path(tmp)/str(i))
            start = time.monotonic()
            result, detail = run_method(a, locked, book, plan, name, folders[i])
            result.update(trial=trial, seconds=round(time.monotonic()-start, 4))
            results.append(result)
            details.append(detail)
            unchanged()
            if result["decision"] == "blocked" or result.get("inconclusive"):
                break

        if len(results) == 2:
            selected, reason = compare(*results, items(locked["contract"], "metrics"))
        else:
            selected, reason = None, "unknown"
        effect = "unknown"
        if alt["kind"] == "transfer":
            if reason in ("dominance", "only_one_passed"):
                effect = "negative" if selected == 1 else "positive"
            elif reason == "tie":
                effect = "tie"
        arms = [dict(strategy=r["strategy"], decision=r["decision"], seconds=r["seconds"],
                     candidate=r["candidate"], metrics={m["id"]: m["new"] for m in d["metrics"]},
                     reasons=r["reasons"]) for r, d in zip(results, details)]
        summary = dict(id=pending["id"], kind=alt["kind"], transfer_effect=effect,
                       experience_sha256=pending.get("experience_sha256"),
                       measured_seconds=round(round(preflight, 4) + sum(r["seconds"] for r in results), 4),
                       reason=reason, selected=names[selected] if selected is not None else None,
                       preflight_seconds=round(preflight, 4), arms=arms)
        # The last row alone may advance best. Publish the pair in one progress-file update.
        final = selected if selected is not None else len(results)-1
        if selected is not None:
            shutil.copytree(folders[selected], a.out)
            need(digest(tree(a.out)) == results[selected]["candidate"], "對照輸出已改變")
            results[selected]["trial"]["out"] = pending["out"]
        elif reason in ("unknown", "unstable_baseline"):
            results[final].update(decision="blocked", reasons=["對照結果不足，先查核兩組證據"],
                                  inconclusive=True)
        elif results[0]["decision"] == "reject":
            final = 0
        unchanged()
        for i in [k for k in range(len(results)) if k != final] + [final]:
            r = results[i]
            if reason == "unstable_baseline" or (reason == "unknown" and i != final
                                                 and r["decision"] == "accept_candidate"):
                r.update(decision="blocked", reasons=["對照缺少可比較的驗收證據"], inconclusive=True)
            if i != final and r["decision"] == "accept_candidate":
                r.update(decision="not_selected", reasons=["通過單項驗收，對照未選用"])
            if i == final:
                r["comparison"] = summary
            record(book, r, details[i], names[i], path, locked, defer=i != final)
        show(results[final])
        return EXIT[results[final]["decision"]]


def prior_evidence(a, locked, plan):
    """A prior run can decline an optional experiment, never select a winner."""
    need(a.prior_lock and text(a.expect_prior), "需同時提供舊鎖及獨立保存的舊鎖編號")
    need(a.action == "advise" or a.auto, "舊對照僅供 advise 或 step --auto 使用")
    prior = open_lock(a.prior_lock)
    need("ledger" in prior and "ledger" in locked and digest(prior) == a.expect_prior
         and a.expect_prior != a.expect_lock, "需提供另一個有外部進度核對的可信舊鎖")
    path = progress_path(a.prior_lock)
    need(not any(Path(str(path)+suffix).is_symlink() for suffix in ("", ".reports", ".next")),
         "舊進度不可為捷徑")
    # Read an immutable snapshot. A concurrent revision invalidates this read.
    need(not ledger_file(prior).is_symlink(), "舊進度核對檔不可為捷徑")
    book = read_book(path, prior)
    need("pending" not in book and not book.get("interruptions"), "舊對照有中斷紀錄")
    rows, _, _, comparisons = verified_history(path, book, runtime_scope(prior))
    need(verify_checkpoint(path, prior) == book and open_lock(a.prior_lock) == prior,
         "讀取期間舊進度變動")
    proof = dict(lock=a.expect_prior, progress=digest(book), status="not_applicable")
    if (prior["baseline"] != locked["baseline"] or prior["contract"] != locked["contract"]
            or len(rows) != len(book["attempts"]) or len(comparisons) != 1):
        return proof
    pair = comparisons[0]
    arms = [r for r in rows if r["pair_id"] == pair["id"]]
    if (len(arms) != 2 or any(r["against"] != plan["source"] for r in arms)
            or [r["strategy"] for r in arms] != [plan["next"], plan["auto"]["challenger"]]
            or any((r["automatic"] or {}).get("action") != "compare" for r in arms)
            or any(r["decision"] == "blocked" for r in arms)):
        return proof
    primary, other = arms
    if pair["selected"] == other["strategy"] and pair["reason"] == "dominance":
        status = "recheck_winner"
    elif primary["decision"] == "accept_candidate" and pair["selected"] == primary["strategy"]:
        if other["decision"] == "reject":
            status = "rejected"
        elif other["decision"] in ("no_gain", "not_selected") and pair["reason"] in (
                "tie", "no_material_gain", "dominance", "only_one_passed"):
            status = "no_benefit"
        else:
            return proof
    else:
        return proof
    return dict(proof, status=status, pair=pair["id"], source=primary["against"],
                primary=primary["strategy"], challenger=other["strategy"], reason=pair["reason"],
                reports=[r["report_sha256"] for r in arms])


def learn(a, path, locked, book):
    c = locked["contract"]
    need("learning" in c, "契約未授權自動試作，仍可使用一般驗收")
    if a.action == "resolve":
        pending = book.get("pending")
        need(pending and pending["id"] == a.pending and text(a.note), "需核對中斷編號並註明查核結果")
        book.setdefault("interruptions", []).append(book.pop("pending") | {"note": a.note})
        save_book(path, book, locked)
        show({"resolved": a.pending})
        return 0
    scope = runtime_scope(locked)
    history = verified_history(path, book, scope)
    if a.action == "distill":
        return distill(a, locked, book, history[0])
    hints = read_experience(a, locked)
    from learning import alternative, decide
    plan = advice(book, locked, scope, history, hints)
    plan["alternative"] = alternative(plan)
    plan["retry_review"] = retry_review(book, plan, history[0])
    plan["exploration"] = exploration(plan, history[0])
    failed = (plan["retry_review"] or {}).get("failures", {})
    alt = plan["alternative"]
    plan["retry_alternative"] = (alt["strategy"] if plan["next"] in failed and alt
                                 and alt["kind"] == "explore" and alt["strategy"] not in failed else None)
    plan["auto"] = decide(plan, history[0], c,
                          prior_pair=any("comparison" in row for row in book["attempts"]),
                          interrupted=bool(book.get("interruptions")))
    if a.prior_lock is not None or a.expect_prior is not None:
        proof = prior_evidence(a, locked, plan)
        auto = plan["auto"]
        auto["prior"] = proof
        if auto["action"] == "compare" and proof["status"] in ("no_benefit", "rejected"):
            auto.update(action="single", slots=1, reason="prior_" + proof["status"])
    if hints:
        plan["experience"]["sha256"] = a.expect_experience
    if a.action == "advise":
        show(plan)
        return 0
    need(not plan["stop"], f"停止試作 {plan['stop']}")
    if a.auto:
        need(not (a.compare or a.reviewed_retry or a.use_alternative), "自動決策不可與手動選擇或重試確認並用")
        need(plan["auto"]["action"] != "review", "先核對 advise.retry_review，自動決策不代為核准")
        a.compare = plan["auto"]["action"] == "compare"
    if a.compare:
        need(plan["alternative"], "對照需要兩次剩餘額度與另一個可試方法")
    review = plan["retry_review"]
    if a.use_alternative:
        need(not a.compare, "替代試作不可同時對照")
        need(plan["retry_alternative"], "本輪沒有可替代跨環境失敗方法的未試策略")
    elif review and (a.compare or plan["next"] in review["failures"]):
        need(a.reviewed_retry == review["id"], "曾在其他環境遭拒，先核對 advise.retry_review 並確認重試")
    else:
        need(not a.reviewed_retry, "本輪不需重試確認，請重讀 advise")
    source = book["best"]
    need(digest(tree(a.baseline)) == locked["baseline"] and digest(tree(a.source)) == source,
         "基準或施工來源不一致，需使用最佳候選實體副本")
    started = time.monotonic()
    if source == locked["baseline"]:
        # A read-only measurement can rule out work before the first transformation.
        until = c["learning"]["until"]
        met = []
        for m in items(c, "metrics"):
            if m["id"] in until:
                v, _ = measure(m, a.baseline, c.get("env_allow", []))
                need(v is not None, "試作前量不到基準值")
                met.append((1 if m["better"] == "higher" else -1)*(v-until[m["id"]]) >= 0)
        need(not all(met), "基準已達停止值，無須試作")
    if a.compare:
        return paired_step(a, path, locked, book, plan, started)
    name = plan["retry_alternative"] if a.use_alternative else plan["next"]
    trial = dict(id=uuid.uuid4().hex, strategy=name, source=source, scope=plan["scope"],
                 out=str(Path(a.out).resolve()))
    if plan.get("experience", {}).get("applied"):
        trial["experience_sha256"] = a.expect_experience
    book["pending"] = trial
    save_book(path, book, locked)
    result, detail = run_method(a, locked, book, plan, name, a.out)
    if a.use_alternative:
        detail["avoided_retry"] = review
    elif plan["exploration"] and result["decision"] == "accept_candidate":
        detail["deferred_strategy"] = plan["exploration"]["strategy"]
    need(open_lock(a.locked) == locked and read_json(path) == book
         and digest(tree(a.baseline)) == locked["baseline"] and digest(tree(a.source)) == source
         and runtime_scope(locked) == plan["scope"], "試作中依據已變動，先人工查核")
    result.update(trial=trial, seconds=round(time.monotonic()-started, 4))
    record(book, result, detail, name, path, locked)
    show(result)
    return EXIT[result["decision"]]


def session(a):
    locked = open_lock(a.locked)
    need(text(a.expect_lock), "需用 --expect-lock 提供獨立保存的鎖定編號")
    if digest(locked) != a.expect_lock:
        show({"decision": "reject", "reasons": ["鎖定檔跟擁有者保存的編號不同"]})
        return EXIT["reject"]
    path = progress_path(a.locked)
    if a.action == "step":
        for directory in (a.baseline, a.source):
            for name in (a.locked, path, str(path)+".reports", a.out):
                outside(name, directory, "工作檔")
        need(not Path(a.out).exists() and not Path(a.out).is_symlink()
             and Path(a.out).parent.is_dir(), "輸出需為新目錄，上層需已存在")
        outside(a.out, str(path)+".reports", "試作輸出")
        need(Path(a.out).resolve() != Path(str(path)+".lock").resolve(), "輸出路徑衝突")
    if a.action == "check":
        if a.report:
            need(Path(a.report).resolve() not in {Path(str(path)+suffix).resolve()
                                                  for suffix in (".reports", ".lock", ".next")},
                 "報告路徑衝突")
        need(text(a.strategy), "策略名稱不可空白")
        for root in (a.baseline, a.candidate):
            for f in (a.locked, path, str(path) + ".reports", a.approvals, a.report, a.declared_diff):
                if f:
                    outside(f, root, "驗收紀錄")
        if a.report:
            need(not Path(a.report).exists(), "驗收報告已存在，請另存")
        if a.state and locked["contract"].get("plan"):
            outside(a.state, a.candidate, "狀態檔")
    need(not path.is_symlink() and not Path(str(path) + ".reports").is_symlink(), "請使用實體進度路徑")
    if getattr(a, "candidate", None):
        outside(path, a.candidate, "驗收進度")
    roots = [getattr(a, key, None) for key in ("baseline", "candidate", "source", "out", "report")]
    if "ledger" not in locked:
        print("舊鎖沒有外部進度核對，請另行核對最新紀錄", file=sys.stderr)
    if getattr(a, "out", None):
        need(Path(a.out).resolve() != Path(str(path)+".next").resolve(), "輸出路徑衝突")
    with ledger_lock(locked, path, roots), exclusive(path):
        book = read_book(path, locked)
        if a.action == "status":
            show(preview(book, locked, path, a.candidate, a.state))
            return 0
        if a.action in ("advise", "step", "resolve", "distill"):
            return learn(a, path, locked, book)
        need("pending" not in book, "上次試作中斷，先查核副作用")
        if a.action == "adopt":
            candidate = digest(tree(a.candidate))
            need(candidate == book["best"] and candidate != book["current"], "只能登記尚未採用的最佳候選")
            need(a.expected == book["current"], "現行版已變動，請重讀")
            last = book["attempts"][-1]
            need((last["decision"] == "accept_candidate" or last.get("reverified"))
                 and last["candidate"] == candidate,
                 "最後一輪沒有通過，先重驗")
            if "state" in last:
                need(a.state and digest(read_json(a.state)) == last["state"], "任務狀態缺失或已變更")
            report = Path(str(path) + ".reports") / last["report"]
            need(file_sha(report) == last["report_sha256"], "驗收報告已失效")
            if "learning" in locked["contract"]:
                verified_history(path, book, runtime_scope(locked))
            book["adoptions"].append({"candidate": candidate, "previous": book["current"],
                                      "round": len(book["attempts"])})
            book["current"] = candidate
            save_book(path, book, locked)
            show(snapshot(book))
            return 0
        started = time.monotonic()
        state = read_json(a.state) if a.state else None
        root = a.root or (a.candidate if locked["contract"].get("plan") else
                          Path(a.state).parent if a.state else None)
        approvals = read_json(a.approvals) if a.approvals else None
        declared = read_json(a.declared_diff) if a.declared_diff else None
        if a.declared_diff:
            need(isinstance(declared, dict), "申報差異需為 JSON 物件")
        result, detail = check(locked, a.baseline, a.candidate, state, root, approvals,
                               progress=book, strategy=a.strategy, declared=declared,
                               best_source=a.best_source)
        for filename, original in ((a.state, state), (a.approvals, approvals),
                                   (a.declared_diff, declared), (a.locked, locked)):
            if filename:
                need(digest(read_json(filename)) == digest(original), "驗收依據在執行期間變更")
        result["seconds"] = round(time.monotonic() - started, 4)
        result["test_cases"] = sum(t["cases"] for t in detail["tests"])
        result["strategy"] = a.strategy
        if approvals:
            detail["approvals"] = approvals
        if a.report:
            need(not Path(a.report).exists(), "驗收報告已存在")
            write_json(a.report, {**result, **detail})
        record(book, result, detail, a.strategy, path, locked)
        show(result)
        return EXIT[result["decision"]]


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
    p.add_argument("--root", help="已鎖計畫使用候選目錄，其餘預設為狀態檔所在目錄")
    p.add_argument("--approvals", help="人看過的紀錄")
    p.add_argument("--declared-diff", help="逐檔核對施工者申報的 added、changed、removed")
    p.add_argument("--best-source", help="舊鎖缺少清冊時提供最佳副本")
    p.add_argument("--strategy", default="default", help="這次用的方法名稱")
    p.add_argument("--report", help="完整紀錄要存到哪個檔案")
    for name in ("status", "adopt"):
        p = sub.add_parser(name)
        p.add_argument("locked")
        p.add_argument("--expect-lock")
        p.add_argument("--state")
        p.add_argument("--candidate", required=name == "adopt")
        if name == "adopt":
            p.add_argument("--expected", required=True, help="上次讀到的 current 編號")
    for name in ("advise", "step", "resolve", "distill"):
        p = sub.add_parser(name)
        p.add_argument("locked")
        p.add_argument("--expect-lock", required=True)
        if name in ("advise", "step"):
            p.add_argument("--experience")
            p.add_argument("--expect-experience")
            p.add_argument("--prior-lock", help="已核對的同條件舊任務鎖檔")
            p.add_argument("--expect-prior", help="擁有者獨立保存的舊鎖編號")
        if name == "distill":
            p.add_argument("--baseline", required=True)
            p.add_argument("--out", required=True)
        if name == "step":
            mode = p.add_mutually_exclusive_group()
            mode.add_argument("--use-alternative", action="store_true", help="改試未遭拒的備選策略")
            mode.add_argument("--reviewed-retry", help="確認先前失敗原因後提供本輪 retry_review.id")
            p.add_argument("--auto", action="store_true", help="授權本輪依進度選擇單試或對照，最多兩次")
            p.add_argument("--compare", action="store_true", help="同一來源試兩個方法，佔兩次額度")
            p.add_argument("--baseline", required=True)
            p.add_argument("--source", required=True)
            p.add_argument("--out", required=True)
        if name == "resolve":
            p.add_argument("--pending", required=True)
            p.add_argument("--note", required=True)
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
            locked["ledger"] = "v1"
            path = progress_path(a.out)
            need(not path.is_symlink() and not Path(a.out).is_symlink(), "不可使用捷徑")
            with ledger_lock(locked, path, [a.baseline, a.out], create=True), exclusive(path):
                need(not path.exists() and not Path(a.out).exists(), "進度已存在，請沿用原鎖定檔")
                need(not Path(str(path)+".next").exists() and not Path(str(path)+".next").is_symlink(),
                     "上次寫入中斷，請先核對 .next 檔")
                write_json(a.out, locked)
                book = initial(locked)
                save_book(path, book, locked, create=True)
            loose = sorted({x for row in commands(locked["contract"]) for x in row["cmd"]
                            if (Path(a.baseline) / x).is_file() and x not in locked["guarded"]})
            show({"lock": digest(locked), "guarded": list(locked["guarded"]),
                  "used_but_not_guarded": loose, "checkpoint": checkpoint(book)})
            return 0
        if a.action in ("check", "status", "adopt", "advise", "step", "resolve", "distill"):
            return session(a)
        if a.action == "tasks":
            state = read_json(a.state)
            result = inspect_tasks(state, a.root or Path(a.state).parent)
            show({"state": digest(state), **result})
            return EXIT["blocked"] if result["stale"] else 0
        show({"state": commit(a.state, read_json(a.new), a.expected,
                              read_json(a.reads) if a.reads else None, a.root)})
        return 0
    except (ValueError, OSError, TypeError, KeyError, AttributeError, ImportError, csv.Error, OverflowError) as e:
        show({"decision": "blocked", "reasons": [str(e)]})
        return EXIT["blocked"]


if __name__ == "__main__":
    raise SystemExit(main())
