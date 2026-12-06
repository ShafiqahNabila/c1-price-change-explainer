"""Summarise the AI run log: calls, tokens, time and cost per question, per model.

    python scripts/cost_from_log.py [logs/run_log.jsonl]

Use the output to check submission/cost_estimate.md against what was really spent.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pce.llm import cost_usd  # noqa: E402

path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "logs" / "run_log.jsonl"
by = defaultdict(lambda: {"calls": 0, "ok": 0, "tin": 0, "tout": 0, "lat": 0.0})
for line in path.read_text(encoding="utf-8").splitlines():
    r = json.loads(line)
    if r.get("provider") != "openai":
        continue
    m = by[r["model"]]
    m["calls"] += 1
    if r.get("status") == "ok":
        m["ok"] += 1
        m["tin"] += r.get("tokens_in") or 0
        m["tout"] += r.get("tokens_out") or 0
        m["lat"] += r.get("latency_s") or 0
print(f"{'model':16} {'calls':>5} {'ok':>4} {'tok in/q':>9} {'tok out/q':>9} {'sec/q':>6} {'USD/q':>9} {'USD total':>9}")
for model, m in by.items():
    n = max(m["ok"], 1)
    total = cost_usd(model, m["tin"], m["tout"]) or 0
    print(f"{model:16} {m['calls']:>5} {m['ok']:>4} {m['tin']/n:>9.0f} {m['tout']/n:>9.0f} {m['lat']/n:>6.1f} {total/n:>9.5f} {total:>9.4f}")
