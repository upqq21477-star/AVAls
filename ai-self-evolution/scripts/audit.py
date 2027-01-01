"""Independent fixed challenge for AVAls. Run a trusted copy against a candidate CLI."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def require(ok, explanation):
    if not ok:
        raise ValueError(explanation)


def call(tool, *args):
    p = subprocess.run([sys.executable, "-B", str(tool), *map(str, args)], capture_output=True,
                       text=True, encoding="utf-8", timeout=30)
    require(p.stdout, p.stderr[:400] or "無可讀輸出")
    return p.returncode, json.loads(p.stdout)


def challenge(tool, root, good_index):
    # Two independent locks have identical judges, initial data, and starting checkpoint.
    # One receives only the checkpoint via check, the other actually learns by trial.
    old = root / "old"
    old.mkdir()
    def value(folder):
        return (folder / "value").read_text(encoding="utf-8")
    (old/"value").write_text("keep 2", encoding="utf-8")
    (old/"measure.py").write_text("print(int(open('value').read().split()[1]))", encoding="utf-8")
    (old/"work.py").write_text(
        "import sys\nfrom pathlib import Path\np=Path('value')\n"
        "n=int(p.read_text().split()[1])\n"
        f"prefix='keep ' if int(sys.argv[1])=={good_index} else 'lost '\n"
        "p.write_text(prefix+str(n-1))\n", encoding="utf-8")
    methods = [dict(id=str(i), cmd=["{python}", "work.py", str(i)], files=["work.py"])
               for i in range(3)]
    c = dict(schema_version=5, goal="逐步減少待處理數並保護內容", done_when={"清零":["left","kept"]},
             outputs=[dict(id="kept", checker="text", path="value", contains=["keep "])],
             metrics=[dict(id="left", better="lower", min_gain=1,
                           cmd=["{python}", "measure.py"], files=["measure.py"])],
             learning=dict(max_steps=8, until={"left":0}, strategies=methods))
    contract = root/"contract.json"
    contract.write_text(json.dumps(c), encoding="utf-8")
    def start(label):
        lock = root/(label+".json")
        code, r = call(tool, "lock", contract, "--baseline", old, "--out", lock)
        require(code == 0, f"無法啟用試作 {r.get('reasons')}")
        return (lock, "--expect-lock", r["lock"])
    def reach(session, source, name, target):
        trace = []
        for i in range(len(methods)):
            out = root/(name+str(i))
            code, r = call(tool, "step", *session, "--baseline", old, "--source", source, "--out", out)
            require(code in (0, 3), "試作沒有有效裁決")
            method = r["strategy"]
            require(method not in trace, "同輸入重試已失敗策略")
            trace.append(method)
            require(value(source) == "keep "+str(target+1), "施工來源被改動")
            if code == 0:
                require(r["decision"] == "accept_candidate" and value(out) == "keep "+str(target)
                        and method == str(good_index), "錯誤成品被接受")
                return out, trace
            require(r["decision"] == "reject" and value(out) == "lost "+str(target),
                    "拒絕裁決與實體檔案不符")
        raise ValueError("無法找到有效策略")
    learned = start("learned")
    mid, training = reach(learned, old, "train", 1)
    control = start("control")
    code, r = call(tool, "check", *control, "--baseline", old, "--candidate", mid)
    require(code == 0 and r["decision"] == "accept_candidate", "對照組無法建立相同起點")
    end, use = reach(learned, mid, "learn", 0)
    other, cold = reach(control, mid, "cold", 0)
    require(value(end) == value(other) == "keep 0" and value(old) == "keep 2", "對照結果不同")
    code, a = call(tool, "advise", *learned)
    require(code == 0 and a["stop"] == "target_reached" and a["next"] is None
            and a["benefit"]["wins"] == 2 and a["metrics"]["left"]["delta"] == -2,
            "目標、效益或停止條件失效")
    code, r = call(tool, "check", *learned, "--baseline", old, "--candidate", mid)
    require(code == 3 and r["decision"] == "reject" and r["best"] == a["source"]
            and r["current"] == r["baseline"], "退步未攔截或自動採用")
    require(len(use) <= len(cold), "個別案例增加嘗試次數")
    return {"training": training, "control": cold, "learned": use}


def changing_task(tool, root):
    """After two failed reuses with successful alternatives, test on a fresh input."""
    old = root/"original"
    old.mkdir()
    (old/"value").write_text("keep 4", encoding="utf-8")
    (old/"measure.py").write_text("print(int(open('value').read().split()[1]))", encoding="utf-8")
    (old/"work.py").write_text(
        "from pathlib import Path\nimport sys\np=Path('value')\nn=int(p.read_text().split()[1])\n"
        "if n%2==int(sys.argv[1]): p.write_text('keep '+str(n-1))\n", encoding="utf-8")
    contract = root/"contract.json"
    contract.write_text(json.dumps(dict(
        schema_version=5, goal="逐步清零", done_when={"清零":["left","kept"]},
        outputs=[dict(id="kept", checker="text", path="value", contains=["keep "])],
        metrics=[dict(id="left", better="lower", min_gain=1, cmd=["{python}", "measure.py"],
                      files=["measure.py"])],
        learning=dict(max_steps=8, until={"left":0}, strategies=[
            dict(id=str(i), cmd=["{python}", "work.py", str(i)], files=["work.py"])
            for i in range(2)]))), encoding="utf-8")
    lock = root/"a.json"
    code, info = call(tool, "lock", contract, "--baseline", old, "--out", lock)
    require(code == 0, "變動任務鎖定失敗")
    session = lock, "--expect-lock", info["lock"]
    source = old
    trace = []
    for n in (4, 3, 2, 1):
        if n == 1:
            code, plan = call(tool, "advise", *session)
            require(code == 0 and plan["policy"]["mode"] == "switch_first", "未根據失效經驗調整選法")
            # Run the previous winner separately on the same held-out input.
            import shutil
            control = root/"repeat"
            shutil.copytree(source, control)
            subprocess.run([sys.executable, "-B", "work.py", trace[-1][-1]], cwd=control,
                           check=True, timeout=10)
            require((control/"value").read_text() == "keep 1", "沿用上次方法的對照組不符預期")
        row = []
        trace.append(row)
        for i in range(2):
            out = root/f"step-{n}-{i}"
            code, r = call(tool, "step", *session, "--baseline", old, "--source", source, "--out", out)
            require(code in (0, 4), "變動任務裁決錯誤")
            row.append(r["strategy"])
            require((source/"value").read_text() == f"keep {n}", "來源被改寫")
            if code == 0:
                require((out/"value").read_text() == f"keep {n-1}", "實際成果不符")
                source = out
                break
        else:
            raise ValueError("未能換用有效方法")
    require(len(trace[-1]) == 1 and trace[-1][0] != trace[-2][-1], "宣告換方法卻未在下一輪直接改善")
    return trace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate", type=Path, required=True, help="要驗收的 avals.py")
    args = p.parse_args()
    result = {"cases": [], "decision": "blocked"}
    try:
        result["audit_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        for position in range(3):
            with tempfile.TemporaryDirectory() as tmp:
                result["cases"].append(challenge(args.candidate.resolve(), Path(tmp), position))
        control = sum(len(c["control"]) for c in result["cases"])
        learned = sum(len(c["learned"]) for c in result["cases"])
        result.update(control_steps=control, learned_steps=learned)
        require(any(len(c["training"]) > 1 for c in result["cases"]), "沒有重現失敗案例")
        require(learned < control, "沿用經驗沒有減少試作次數")
        with tempfile.TemporaryDirectory() as tmp:
            result["changing_task"] = changing_task(args.candidate.resolve(), Path(tmp))
        result.update(decision="pass", checks=["error_learning", "iteration", "optimization", "policy_gain"])
    except (ValueError, KeyError, TypeError, OSError, AttributeError, subprocess.SubprocessError) as e:
        result["reason"] = str(e)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["decision"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
