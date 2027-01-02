"""Deliberately test an overcomplicated alternative before the direct route."""
import json
import sys
from pathlib import Path

routes = {"departments": ["forward"] * 4, "copy_only": ["forward"], "direct": []}
route = ["compute", *routes[sys.argv[1]], "check", "authorize", "deliver"]
Path("route.json").write_text(json.dumps(route) + "\n", encoding="utf-8")
