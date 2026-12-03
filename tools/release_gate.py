"""The New York release gate (US-NY brief, Stage 5).

    python tools/release_gate.py          # the list; exit 1 while anything is open
    python tools/release_gate.py --json

See pipeline/hyperscale_landscapes/release_gate.py. JC signs items off in
data/release_signoffs.json; Indigenous items clear only from the site record.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from hyperscale_landscapes.release_gate import gate, report  # noqa: E402

g = gate()
print(json.dumps(g, indent=2, ensure_ascii=False) if "--json" in sys.argv else report(g))
sys.exit(1 if g["open"] else 0)
