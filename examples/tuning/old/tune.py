import json
import sys
from pathlib import Path

Path("batch.json").write_text(json.dumps({"size": int(sys.argv[1])}), encoding="utf-8")
