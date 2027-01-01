"""印出一個數字。用法：count.py duplicates 或 count.py people"""
import csv
import sys

with open("people.csv", encoding="utf-8", newline="") as f:
    rows = [tuple(r) for r in csv.reader(f)][1:]
print(len(rows) - len(set(rows)) if sys.argv[1] == "duplicates" else len(set(rows)))
