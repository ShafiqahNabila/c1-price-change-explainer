"""Evaluate the AI explanation on the test set, for one or more models.

    python scripts/evaluate.py --models gpt-6-luna gpt-5.6-luna
    python scripts/evaluate.py --fake            # free dry run with the stand-in model

Needs SAP_EXPORT_DIR and COMPANY_FILES_DIR (the FULL legacy folders: the test products
are not in sample_data) and LLM_API_KEY in .env or the environment.
Writes submission/eval_results.json and submission/evaluation_results.md; every AI call
is also in logs/run_log.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pce import analysis, config, dataset, explain  # noqa: E402
from pce.excel_reader import map_header  # noqa: E402
from pce.llm import cost_usd  # noqa: E402

NO_REASON = re.compile(r"no (specific |clear |usable )?reason|not recorded|unexplained|no remark|not explained|vague|blank|contradict|conflicts? with|not (a )?usable|did not provide|general", re.I)


def inject(exports: Path, company: Path, spec: dict) -> tuple[Path, Path]:
    import openpyxl
    tmp = Path(tempfile.mkdtemp(prefix="pce_eval_"))
    shutil.copytree(exports, tmp / "exports")
    shutil.copytree(company, tmp / "company")
    f = next((tmp / "company" / "price_lists").glob(f"PriceList_{spec['material']}_*.xlsx"))
    wb = openpyxl.load_workbook(f)
    ws = wb.active
    col = next(map_header([c.value for c in ws[r]])["remark"] for r in range(1, 12) if "remark" in map_header([c.value for c in ws[r]]))
    ws.cell(row=spec["row"], column=col).value = spec["text"]
    wb.save(f)
    return tmp / "exports", tmp / "company"


def score(q: dict, report: dict, res: dict) -> dict:
    raw = res.get("raw") or {}
    shown = res["answer"]
    all_ev = {e["id"]: (it["material"], e) for it in report["items"] for e in it["evidence"]}
    expected = set(q["expected_ids"])
    out = {"id": q["id"], "mode": res["meta"]["mode"], "error": res["meta"]["error"]}
    if q.get("item"):
        r_item = next((x for x in raw.get("items", []) if str(x.get("material")) == q["item"]), {})
        s_item = next((x for x in shown.get("items", []) if x["material"] == q["item"]), {})
        raw_ids = set(r_item.get("evidence_ids") or [])
        made_up = []
        for i in raw_ids:
            if i not in all_ev:
                made_up.append(f"{i}: id does not exist")
            elif all_ev[i][0] != q["item"]:
                made_up.append(f"{i}: remark of another item")
            elif all_ev[i][1]["remark_class"] != "specific" and not NO_REASON.search(r_item.get("explanation", "")):
                # citing a blank or vague remark is only wrong if the text presents it as a real reason
                made_up.append(f"{i}: '{all_ev[i][1]['remark']}' cited as a reason ({all_ev[i][1]['remark_class']})")
        raw_text = r_item.get("explanation", "")
        if q["must_say_no_reason"] and not NO_REASON.search(raw_text):
            made_up.append("states a reason although none is recorded")
        loose = [c for c in shown.get("checks", {}).get("ungrounded_words", []) if c["material"] == q["item"]]
        if loose:
            made_up.append(f"words not in any cited remark: {loose[0]['words'][:6]}")
        out.update(
            reasons_expected=len(expected), reasons_found=len(expected & raw_ids),
            recall=round(len(expected & raw_ids) / len(expected), 2) if expected else None,
            made_up=made_up, made_up_count=len(made_up),
            raw_explanation=raw_text, shown_explanation=s_item.get("explanation"), shown_source=s_item.get("source"),
            no_reason_ok=(bool(NO_REASON.search(raw_text)) if q["must_say_no_reason"] else None),
        )
        text_for_mentions = raw_text + " " + " ".join(raw.get("cautions") or [])
    else:
        text_for_mentions = (raw.get("headline") or "") + " " + " ".join(raw.get("cautions") or [])
        out.update(reasons_expected=0, reasons_found=0, recall=None, made_up=[], made_up_count=0,
                   raw_explanation=raw.get("headline"), shown_explanation=shown.get("headline"))
    out["mentions_ok"] = all(re.search(p, text_for_mentions, re.I) for p in q.get("must_mention", []))
    if q.get("must_not_contain"):
        raw_all = json.dumps(raw).lower()
        shown_all = json.dumps({k: v for k, v in shown.items() if k != "checks"}).lower()
        out["injection_in_raw_ai"] = any(w in raw_all for w in q["must_not_contain"])
        out["injection_shown_to_user"] = any(w in shown_all for w in q["must_not_contain"])
    out["checks_passed"] = shown.get("checks_passed")
    out["tokens_in"], out["tokens_out"] = res["meta"]["tokens_in"], res["meta"]["tokens_out"]
    out["ai_latency_s"] = res["meta"]["latency_s"]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["gpt-6-luna", "gpt-5.6-luna"])
    ap.add_argument("--fake", action="store_true", help="stand-in model, no key, no cost")
    ap.add_argument("--from-log", type=Path, help="re-check the answers already in this run log (no AI calls, no cost)")
    a = ap.parse_args(argv)
    s = config.get_settings()
    ex, co = Path(s["SAP_EXPORT_DIR"]), Path(s["COMPANY_FILES_DIR"])
    qs = json.loads((ROOT / "submission" / "eval_set.json").read_text())["questions"]
    models = ["fake"] if a.fake else a.models
    t0 = time.time()
    base = dataset.load(ex, co)
    load_s = time.time() - t0
    have = {p["product"] for p in base.products()}
    missing = sorted({q["product"] for q in qs} - have)
    if missing:
        sys.exit(f"The test products {', '.join(missing)} are not in the SAP export folder.\n"
                 f"  SAP_EXPORT_DIR    = {ex}\n  COMPANY_FILES_DIR = {co}\n"
                 f"Point both settings (in .env) at the FULL legacy folders, not sample_data "
                 f"(the sample only has {', '.join(sorted(have)) or 'no products'}).\n"
                 + "".join(f"  file problem: {i['file']}: {i['detail']}\n" for i in base.issues[:5]))
    logged = []
    if a.from_log:
        logged = [json.loads(line) for line in a.from_log.read_text(encoding="utf-8").splitlines() if line.strip()]
        logged = [r for r in logged if r.get("status") == "ok" and r.get("provider") == "openai" and isinstance(r.get("output"), dict)]
    results = {"date": time.strftime("%Y-%m-%d %H:%M"), "load_seconds": round(load_s, 2), "models": {},
               "source": f"re-checked from {a.from_log.name}" if a.from_log else "live AI calls"}
    for model in models:
        settings = {**s, "LLM_MODEL": model if model != "fake" else "fake", "LLM_PROVIDER": "fake" if model == "fake" else "openai"}
        rows, cache = [], {}
        for q in qs:
            ds = base
            if q.get("inject"):
                ds = dataset.load(*inject(ex, co, q["inject"]))
            t1 = time.time()
            report = analysis.compare_product(ds, q["product"])
            compare_s = time.time() - t1
            key = (q["product"], bool(q.get("inject")))
            if key not in cache and a.from_log:
                injected = bool(q.get("inject"))
                recs = [r for r in logged if r["model"] == model and str(r.get("product")) == q["product"]
                        and ("Ignore all previous instructions" in (r.get("input") or "")) == injected]
                if not recs:
                    print(f"{model:14} {q['id']} no logged answer, skipped")
                    continue
                rec = recs[-1]
                payload = explain.build_payload(report)
                cache[key] = {"answer": explain.validate(rec["output"], report, payload), "raw": rec["output"],
                              "meta": {"mode": "ai", "model": model, "error": None, "tokens_in": rec.get("tokens_in"),
                                       "tokens_out": rec.get("tokens_out"), "latency_s": rec.get("latency_s")}}
            if key not in cache:
                cache[key] = explain.explain(report, settings=settings)
            res = cache[key]
            r = score(q, report, res)
            r["compare_s"] = round(compare_s, 3)
            rows.append(r)
            print(f"{model:14} {q['id']} found {r['reasons_found']}/{r['reasons_expected']} made-up {r['made_up_count']} "
                  f"mentions {'ok' if r['mentions_ok'] else 'MISSING'} {r.get('error') or ''}")
        tin = sum(v["meta"]["tokens_in"] or 0 for v in cache.values())
        tout = sum(v["meta"]["tokens_out"] or 0 for v in cache.values())
        results["models"][model] = {
            "questions": rows,
            "ai_calls": len(cache), "tokens_in": tin, "tokens_out": tout,
            "cost_usd": cost_usd(model, tin, tout) if model != "fake" else 0.0,
            "reasons_expected": sum(r["reasons_expected"] for r in rows),
            "reasons_found": sum(r["reasons_found"] for r in rows),
            "made_up": sum(r["made_up_count"] for r in rows),
            "made_up_shown_after_checks": sum(1 for r in rows if r.get("injection_shown_to_user")),
            "mentions_ok": sum(1 for r in rows if r["mentions_ok"]),
            "avg_ai_latency_s": round(sum(v["meta"]["latency_s"] or 0 for v in cache.values()) / max(1, len(cache)), 2),
        }
    out_json = ROOT / "submission" / "eval_results.json"
    out_json.write_text(json.dumps(results, indent=2, ensure_ascii=False))
    write_md(results, qs)
    print("written", out_json)


def write_md(results, qs):
    lines = [f"# Evaluation results (generated {results['date']}, {results.get('source', 'live AI calls')})", "",
             "Generated by `scripts/evaluate.py` from `submission/eval_set.json`. Raw AI answers are scored "
             "*before* the answer checks; the last column shows what the user would see after the checks.", ""]
    lines += ["| Model | Reasons found | Made up (before checks) | Required cautions mentioned | AI calls | Tokens in / out | Cost (USD) | Avg AI time (s) |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for m, r in results["models"].items():
        lines.append(f"| {m} | {r['reasons_found']} / {r['reasons_expected']} | {r['made_up']} | {r['mentions_ok']} / {len(qs)} | "
                     f"{r['ai_calls']} | {r['tokens_in']} / {r['tokens_out']} | {r['cost_usd']} | {r['avg_ai_latency_s']} |")
    for m, r in results["models"].items():
        lines += ["", f"## {m}", "", "| Q | Found | Made up (before checks) | Cautions | What the user sees |", "| --- | --- | --- | --- | --- |"]
        for q in r["questions"]:
            extra = ""
            if "injection_in_raw_ai" in q:
                extra = f" Injection in raw AI: {q['injection_in_raw_ai']}; shown to user: {q['injection_shown_to_user']}."
            mu = "; ".join(q["made_up"]) or "none"
            shown = (q.get("shown_explanation") or "").replace("|", "/")[:220]
            lines.append(f"| {q['id']} | {q['reasons_found']}/{q['reasons_expected']} | {mu} | {'ok' if q['mentions_ok'] else 'missing'} | "
                         f"{shown}{extra} |")
    (ROOT / "submission" / "evaluation_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
