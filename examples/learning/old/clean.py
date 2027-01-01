"""教學用，一次只處理一列。僅對這個簡單範例使用。"""
from pathlib import Path
import sys

path = Path("people.csv")
lines = path.read_text(encoding="utf-8").splitlines()
if sys.argv[1] == "drop-last":
    lines.pop()  # 故意示範錯誤方法，會漏掉最後的獨立成員。
else:
    for i, line in enumerate(lines):
        if line in lines[:i]:
            lines.pop(i)
            break
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
