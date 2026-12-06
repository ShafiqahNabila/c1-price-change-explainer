"""Stand-in model for tests and offline demos (LLM_PROVIDER=fake). Costs nothing.

FAKE_MODEL_MODE=invent makes it misbehave on purpose (invented ids, reasons and
numbers, an obeyed injection) so the tests can prove the checks catch it.
"""
from __future__ import annotations

import json
import os

from .analysis import themes_for


def answer(user_message: str) -> dict:
    payload = json.loads(user_message[user_message.index("{"):])
    mode = os.environ.get("FAKE_MODEL_MODE", "good")
    items, themes = [], {}
    for it in payload["items"]:
        good = [e for e in it["evidence"] if e["remark_quality"] == "specific"]
        for e in good:
            for th in themes_for(e["supplier_text"]) or ["Other"]:
                themes.setdefault(th, []).append(e["id"])
        if good:
            text = f"{it['description'].title()} changed; suppliers cite " + "; ".join(
                f"'{e['supplier_text']}'" for e in good[:3]) + "."
        else:
            text = f"{it['description'].title()} changed; no specific reason recorded."
        ids = [e["id"] for e in good]
        if mode == "invent":
            text = f"{it['description'].title()} rose because of a global chip shortage of 37.5%."
            ids = ["999999:1"]
        items.append({"material": it["material"], "explanation": text, "evidence_ids": ids})
    headline = f"Material cost changed by MYR {payload['change_myr']} ({payload['change_pct']}%)."
    if mode == "invent":
        headline = "Material cost rose 12.34% because of a copper shortage."
    return {
        "headline": headline,
        "themes": [{"theme": k, "summary": f"{len(v)} remarks", "evidence_ids": v} for k, v in themes.items()]
        + ([{"theme": "Chip shortage", "summary": "made up", "evidence_ids": ["1:1"]}] if mode == "invent" else []),
        "items": items,
        "cautions": [],
    }
