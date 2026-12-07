"""Build the minimal AI input, call the model, and check every reason it gives
against the data. If the AI is off, slow or wrong, a rule-based answer is used.
"""
from __future__ import annotations

import json
import re

from .analysis import THEMES, themes_for
from .clean import to_text
from .llm import Client, LLMError, load_prompt

ALLOWED_THEMES = [t for t, _ in THEMES] + ["Other"]
MAX_REMARK_CHARS = 200
SHOWN_FLAGS = {
    "remark_blank", "remark_vague", "remark_pending", "remark_contradicts_price", "remark_says_unchanged_but_price_changed",
    "remark_uncertain_question_mark", "remark_mentions_other_currency", "remark_refers_to_other_document",
    "remark_mentions_next_year", "possible_instruction_in_supplier_text", "supplier_not_in_sap",
    "effective_after_costing_date", "remark_mentions_currency_but_supplier_quotes_myr", "price_differs_from_sap",
}


def _r(x, n=4):
    return None if x is None else round(x, n)


def build_payload(report: dict) -> dict:
    """Only the fields the model needs. No vendor numbers, cities or file paths."""
    items = []
    for it in report["items"]:
        if it["direction"] == "unchanged":
            continue
        evidence = [{
            "id": e["id"], "supplier": e["supplier"], "effective": e["effective"],
            "change_pct": e["change_pct"],
            "supplier_text": to_text(e["remark"])[:MAX_REMARK_CHARS],
            "remark_quality": e["remark_class"],
            "flags": [f for f in e["flags"] if f in SHOWN_FLAGS],
        } for e in it["evidence"] if e["change_pct"] not in (None, 0.0) or e["remark_class"] == "specific"]
        items.append({
            "material": it["material"], "description": it["description"], "direction": it["direction"],
            "contribution_myr": _r(it["contribution"]), "share_of_change_pct": it["share_of_change_pct"],
            "supplier_price_part_myr": _r(it["price_part"]), "fx_part_myr": _r(it["fx_part"]),
            "status_from_code": it["status"],
            "item_flags": sorted({f["type"] for f in it["flags"]}),
            "evidence": evidence,
        })
    t = report["totals"]
    return {
        "product": report["product"], "description": report["description"],
        "old_costing_date": report["old_costing_date"], "new_costing_date": report["costing_date"],
        "old_material_cost_myr": _r(t["old_material"]), "new_material_cost_myr": _r(t["new_material"]),
        "change_myr": _r(t["delta"]), "change_pct": t["delta_pct"],
        "supplier_price_part_myr": _r(t["price_part"]), "fx_part_myr": _r(t["fx_part"]),
        "items": items,
    }


# Words an explanation may use without them appearing in a supplier remark. Anything
# else (a cause such as "subsidy" or "chip shortage") must come from the cited remarks.
NEUTRAL_WORDS = set("""
tcurr table another other others direction future available usable entry entries include includes including
require requires required reconciliation reconcile check checked provide provided provides reduction increase increases
commitment given give stated state states mostly overall component components portion movement movements contributed
conflict conflicts conflicting contradict contradicts contradiction inconsistent match matches mismatch differ differs
meanwhile while also both either neither however although because since uncertain unclear question marked mark
cite cited citing quote quoted mention mentioned give gives
about above across after against also although amount among around because been before being below between both
but by cause caused change changed changes cheaper cited cites citing compared contributed contributes contribution
cost costed costs currency currencies data decrease decreased despite driven driver drivers drop dropped due each
effect effects either every exchange explain explained explains explanation fell fall falls flag flagged flags from
gave give given gives grew have higher however increase increased increases instead into item items largest last
less lower main mainly major many material materials minor more most movement movements much myr none note noted
offset only other overall part partly partially percent price priced prices pricing product products quoted
quoting rate rates reason reasons recorded remark remarks remaining rest rise risen rose same says said several
share shows slight slightly small some specific stated states supplier suppliers than that their them then there
these they this those through total unclear unexplained unit units unknown vague value were what when where which
while with within without year years overseas local caution cautions uncertain question mark mentions next
contradicts contradict conflict conflicting differs different list sap blank missing ignored instruction text
contains looks appears instructions treat treated shown attributed attributable account accounts accounted
portion share small modest moderately significant mostly primarily partially largely entire entirely whole
higher lower stronger weaker moved moves moving held hold unchanged changed explanation explanations reported
report reports reporting combined combination together several various multiple single
""".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 5 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]{4,}", (text or "").lower())}


def ungrounded_words(text: str, allowed: set[str]) -> list[str]:
    return sorted(w for w in _words(text) if w not in allowed)


def _numbers(text: str) -> set[str]:
    # dates (2026-09-01) and evidence ids (100018:22) are not amounts
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{6}:\d+\b", " ", text or "")
    return {m.rstrip(".").lstrip("+-").replace(",", "") for m in re.findall(r"[-+]?\d[\d,]*\.?\d*", text or "")}


def _allowed_numbers(payload: dict) -> set[str]:
    raw = json.dumps(payload)
    nums = set()
    for m in re.findall(r"-?\d+\.?\d*", raw):
        v = float(m)
        for d in (0, 1, 2, 3, 4):
            nums.add(f"{abs(v):.{d}f}".rstrip("0").rstrip(".") if d else str(int(round(abs(v)))))
            nums.add(f"{abs(v):.{d}f}")
    nums.update({str(y) for y in range(2020, 2031)})
    return nums


def validate(answer: dict, report: dict, payload: dict) -> dict:
    """Check the AI answer against the data. Returns a cleaned answer with 'checks'."""
    ev_by_id = {e["id"]: (it, e) for it in report["items"] for e in it["evidence"]}
    checks = {"invalid_ids": [], "wrong_item_ids": [], "non_reason_ids": [], "unknown_themes": [],
              "unverified_numbers": [], "overridden_items": [], "missing_items": []}
    allowed_nums = _allowed_numbers(payload)
    base_words = {_stem(w) for w in NEUTRAL_WORDS}
    base_words |= _words(" ".join(t for t in ALLOWED_THEMES))
    base_words |= _words(" ".join(f"{it['description']} " + " ".join(s["name"] or "" for s in it["suppliers"])
                                  for it in report["items"]))
    base_words |= _words(" ".join(f for it in report["items"] for e in it["evidence"] for f in e["flags"]).replace("_", " "))
    all_remark_words = _words(" ".join(e["remark"] for it in report["items"] for e in it["evidence"] if e["remark_class"] != "suspect"))
    specific_words = all_remark_words | _words(" ".join(e["remark"] for it in report["items"] for e in it["evidence"]
                                     if e["remark_class"] == "specific" and "possible_instruction_in_supplier_text" not in e["flags"]))
    checks["ungrounded_words"] = []
    out = {"headline": to_text(answer.get("headline"))[:600], "themes": [], "items": [], "cautions": []}

    for th in answer.get("themes") or []:
        name = to_text(th.get("theme"))
        if name not in ALLOWED_THEMES:
            checks["unknown_themes"].append(name)
            continue
        ids = []
        for i in th.get("evidence_ids") or []:
            if i not in ev_by_id:
                checks["invalid_ids"].append(i)
            elif ev_by_id[i][1]["remark_class"] != "specific":
                checks["non_reason_ids"].append(i)
            else:
                ids.append(i)
        loose = ungrounded_words(th.get("summary"), base_words | _words(" ".join(ev_by_id[i][1]["remark"] for i in ids)))
        if loose:
            checks["ungrounded_words"].append({"material": f"theme {name}", "words": loose})
            th = {**th, "summary": f"{len(ids)} supplier remark(s) give this reason."}
        if ids:  # a theme without real evidence is dropped
            out["themes"].append({"theme": name, "summary": to_text(th.get("summary"))[:400], "evidence_ids": ids})

    by_mat = {to_text(i.get("material")): i for i in answer.get("items") or []}
    for it in report["items"]:
        if it["direction"] == "unchanged":
            continue
        a = by_mat.get(it["material"])
        if a is None:
            checks["missing_items"].append(it["material"])
            out["items"].append({"material": it["material"], "explanation": fallback_item_text(it), "evidence_ids": [],
                                 "source": "rules"})
            continue
        ids = []
        for i in a.get("evidence_ids") or []:
            if i not in ev_by_id:
                checks["invalid_ids"].append(i)
            elif ev_by_id[i][0]["material"] != it["material"]:
                checks["wrong_item_ids"].append(i)
            elif ev_by_id[i][1]["remark_class"] != "specific":
                checks["non_reason_ids"].append(i)
            else:
                ids.append(i)
        text = to_text(a.get("explanation"))[:700]
        bad_nums = [n for n in _numbers(text) if n and n not in allowed_nums]
        if bad_nums:
            checks["unverified_numbers"].append({"material": it["material"], "numbers": bad_nums})
        own_words = _words(" ".join(e["remark"] for e in it["evidence"] if e["remark_class"] != "suspect"))
        loose = ungrounded_words(text, base_words | own_words | _words(" ".join(ev_by_id[i][1]["remark"] for i in ids)))
        if loose:
            checks["ungrounded_words"].append({"material": it["material"], "words": loose})
        says_no_reason = re.search(r"no (specific |clear )?reason|not recorded|unexplained|no remark|exchange[- ]rate", text, re.I)
        if not ids and not says_no_reason:
            # The text gives a reason but cites no recorded remark: treat it as made up.
            checks["overridden_items"].append(it["material"])
            text, ids, src = fallback_item_text(it), [], "rules (AI text replaced: no recorded reason supports it)"
        elif bad_nums or loose:
            text, src = fallback_item_text(it), ("rules (AI text replaced: number not in the data)" if bad_nums else
                                                 "rules (AI text replaced: words not found in the cited remarks: " + ", ".join(loose[:5]) + ")")
            ids = [e["id"] for e in it["evidence"] if e["remark_class"] == "specific"]
        else:
            src = "ai"
        out["items"].append({"material": it["material"], "explanation": text, "evidence_ids": ids, "source": src})

    head_nums = [n for n in _numbers(out["headline"]) if n and n not in allowed_nums]
    head_loose = ungrounded_words(out["headline"], base_words | specific_words)
    if head_nums or head_loose or not out["headline"]:
        if head_nums:
            checks["unverified_numbers"].append({"material": "headline", "numbers": head_nums})
        if head_loose:
            checks["ungrounded_words"].append({"material": "headline", "words": head_loose})
        out["headline"] = "Main reasons recorded: " + (", ".join(t["theme"] for t in out["themes"][:4]) or "none") + "."
    clean_cautions = []
    for c in (answer.get("cautions") or [])[:12]:
        c = to_text(c)[:300]
        if ungrounded_words(c, base_words | specific_words):
            continue  # a caution may not introduce new causes either
        clean_cautions.append(c)
    out["cautions"] = clean_cautions
    out["fact_line"] = fallback_headline(report)
    out["checks"] = checks
    out["checks_passed"] = not any(checks[k] for k in ("invalid_ids", "wrong_item_ids", "non_reason_ids",
                                                     "unverified_numbers", "overridden_items", "unknown_themes", "ungrounded_words"))
    return out


# --------------------------------------------------------------------- rules-only answer

def fallback_headline(report: dict) -> str:
    t = report["totals"]
    if t["old_material"] is None or report["old_costing_date"] is None:
        return f"{report['description']}: no last-year BOM to compare with."
    word = "increased" if t["delta"] > 0 else "decreased"
    ups = [i for i in report["items"] if i["direction"] == "up"][:3]
    drivers = ", ".join(i["description"].title() for i in ups)
    return (f"Material cost {word} by MYR {abs(t['delta']):.4f} ({t['delta_pct']:+.2f}%) from "
            f"MYR {t['old_material']:.4f} to MYR {t['new_material']:.4f}. "
            f"Supplier prices account for MYR {t['price_part']:.4f} and exchange rates for MYR {t['fx_part']:.4f}."
            + (f" Largest increases: {drivers}." if drivers else ""))


def fallback_item_text(it: dict) -> str:
    specific = [e for e in it["evidence"] if e["remark_class"] == "specific" and e["change_pct"] not in (None, 0.0)]
    word = {"up": "rose", "down": "fell", "added": "was added", "removed": "was removed"}.get(it["direction"], "changed")
    head = f"{it['description'].title()} {word} (MYR {it['contribution']:+.4f} on this product"
    head += f", of which MYR {it['fx_part']:+.4f} from exchange rates)." if abs(it["fx_part"]) >= 0.00005 else ")."
    if specific:
        reasons = "; ".join(f"{e['supplier'].title()}: \"{e['remark']}\"" for e in specific[:4])
        tail = f" Supplier reasons recorded: {reasons}."
        if it["unexplained_suppliers"] or it["partly_explained_by"]:
            tail += " Some price changes have no specific reason recorded."
        return head + tail
    if it["status"] == "exchange_rate_only":
        return head + " The supplier prices did not change; the change comes from exchange rates."
    return head + " No specific reason recorded by the suppliers for this change."


def fallback_answer(report: dict, note: str) -> dict:
    themes = {}
    for it in report["items"]:
        for e in it["evidence"]:
            if e["remark_class"] == "specific" and e["change_pct"] not in (None, 0.0):
                for th in themes_for(e["remark"]) or ["Other"]:
                    themes.setdefault(th, []).append(e["id"])
    return {
        "headline": fallback_headline(report),
        "themes": [{"theme": k, "summary": f"{len(v)} supplier remark(s) mention this.", "evidence_ids": v}
                   for k, v in sorted(themes.items(), key=lambda kv: -len(kv[1]))],
        "items": [{"material": it["material"], "explanation": fallback_item_text(it),
                   "evidence_ids": [e["id"] for e in it["evidence"] if e["remark_class"] == "specific"], "source": "rules"}
                  for it in report["items"] if it["direction"] != "unchanged"],
        "cautions": [note],
        "checks": {}, "checks_passed": True,
    }


def explain(report: dict, settings: dict | None = None, use_ai: bool = True) -> dict:
    payload = build_payload(report)
    meta = {"mode": "rules", "model": None, "prompt_version": None, "tokens_in": None, "tokens_out": None,
            "latency_s": None, "error": None}
    if not use_ai:
        return {"answer": fallback_answer(report, "AI switched off: rule-based summary of the recorded remarks."), "meta": meta}
    client = Client(settings)
    version, system, user_t = load_prompt()
    user = user_t.replace("{payload}", json.dumps(payload, ensure_ascii=False, indent=1))
    meta.update(model=client.model, prompt_version=version)
    try:
        res = client.chat_json(system, user, {"prompt_version": version, "product": report["product"]})
    except LLMError as exc:
        meta.update(error=str(exc))
        return {"answer": fallback_answer(report, str(exc)), "meta": meta}
    checked = validate(res["content"], report, payload)
    meta.update(mode="ai", tokens_in=res["tokens_in"], tokens_out=res["tokens_out"], latency_s=res["latency_s"])
    return {"answer": checked, "meta": meta, "raw": res["content"]}
