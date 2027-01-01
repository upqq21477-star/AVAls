import json
import sys
from pathlib import Path

size = json.loads(Path("batch.json").read_text(encoding="utf-8"))["size"]
jobs = json.loads(Path("jobs.json").read_text(encoding="utf-8"))
if type(size) is not int or size < 1 or not isinstance(jobs, list) or not jobs or any(
        type(x) is not int or x < 1 for x in jobs):
    raise ValueError("invalid size or job weights")
loads = [sum(jobs[i:i+size]) for i in range(0, len(jobs), size)]
print(len(loads) if sys.argv[1] == "batches" else max(0, max(loads) - 12))
