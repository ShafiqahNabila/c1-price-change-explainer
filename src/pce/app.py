"""Local web app (Flask). Serves on 127.0.0.1 only."""
from __future__ import annotations

import csv
import io
import secrets
import threading
from pathlib import Path

from flask import Flask, Response, abort, jsonify, redirect, render_template, request, session, url_for

from . import analysis, config, dataset, explain
from .llm import Client
from .safe_files import csv_safe

_lock = threading.Lock()
_state = {"ds": None, "dirs": None, "error": None, "answers": {}}


def get_dataset(force=False):
    s = config.get_settings()
    dirs = config.data_dirs(s)
    with _lock:
        if force or _state["ds"] is None or _state["dirs"] != dirs:
            _state["answers"] = {}
            try:
                _state["ds"], _state["error"] = dataset.load(*dirs), None
            except Exception as exc:  # shown on the page, never a crash
                _state["ds"], _state["error"] = None, f"The data could not be loaded: {exc}"
            _state["dirs"] = dirs
        return _state["ds"]


def create_app() -> Flask:
    app = Flask(__name__, template_folder=str(Path(__file__).parent / "templates"))
    app.secret_key = secrets.token_hex(32)
    app.config.update(MAX_CONTENT_LENGTH=64 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict")

    @app.after_request
    def headers(resp):
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                   "script-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def local_only():
        if request.remote_addr not in ("127.0.0.1", "::1"):
            abort(403)

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    def check_csrf():
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf")
        if not sent or sent != session.get("csrf"):
            abort(400, "invalid form token, reload the page")

    app.jinja_env.globals["csrf_token"] = csrf_token

    def short_src(src):
        """'PriceList_100010_ALUMINIUM_DIECAST_BASE.xlsx', 'PRICE LIST', 20 -> '100010 · PRICE LIST · row 20'."""
        if not src:
            return ""
        import re as _re
        m = _re.search(r"_(\d{6})_", src.get("file", ""))
        head = m.group(1) if m else src.get("file", "")
        return " · ".join(x for x in [head, src.get("sheet") or "", f"row {src.get('row')}"] if x)

    app.jinja_env.filters["short_src"] = short_src

    def rows_by_sheet(ids, ev):
        """Evidence ids of one item -> ['PRICE LIST · rows 20, 21, 22', ...] (the item is already shown)."""
        groups = {}
        for i in ids:
            e = ev.get(i)
            if e:
                groups.setdefault(e["source"].get("sheet") or e["source"].get("file"), []).append(e["source"]["row"])
        return [f"{sheet} · row{'s' if len(rows) > 1 else ''} {', '.join(str(r) for r in sorted(rows))}" for sheet, rows in groups.items()]

    app.jinja_env.filters["rows_by_sheet"] = rows_by_sheet
    app.jinja_env.filters["ev_get"] = lambda i, ev: ev.get(i)
    app.jinja_env.filters["item_name"] = lambda m, items: (items.get(m, {}).get("description") or m).title()

    @app.before_request
    def need_setup():
        local_only()
        if request.endpoint in ("setup", "setup_test_key", "setup_check_folders", "setup_pick_folder", "setup_save", "static"):
            return None
        if not config.is_configured():
            return redirect(url_for("setup"))

    # ----------------------------------------------------------------- setup
    @app.get("/setup")
    def setup():
        s = config.get_settings()
        return render_template("setup.html", s=s, masked=config.mask(s.get("LLM_API_KEY", "")),
                               first=not config.is_configured(s), sample=(config.bundle_dir() / "sample_data").is_dir())

    @app.post("/setup/test-key")
    def setup_test_key():
        check_csrf()
        data = request.get_json(silent=True) or {}
        s = config.get_settings()
        key = (data.get("key") or "").strip() or s.get("LLM_API_KEY", "")
        model = (data.get("model") or s.get("LLM_MODEL") or "gpt-5-mini").strip()
        ok, msg = Client({**s, "LLM_API_KEY": key, "LLM_MODEL": model}).test_key()
        if ok:
            session["tested_key"] = key[-6:]
        return jsonify(ok=ok, message=msg)

    @app.post("/setup/check-folders")
    def setup_check_folders():
        check_csrf()
        data = request.get_json(silent=True) or {}
        if data.get("sample"):
            ex, co = config.data_dirs({"USE_SAMPLE_DATA": "true"})
        else:
            ex, co = Path(data.get("export_dir") or ""), Path(data.get("company_dir") or "")
        return jsonify(dataset.describe_folder(ex, co))

    @app.post("/setup/pick-folder")
    def setup_pick_folder():
        check_csrf()
        try:  # native folder dialog on the user's own computer (server runs locally)
            import tkinter
            from tkinter import filedialog
            root = tkinter.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askdirectory(title="Select folder")
            root.destroy()
        except Exception:
            return jsonify(ok=False, path="", message="Folder dialog not available: paste the folder path instead.")
        return jsonify(ok=bool(path), path=path or "")

    @app.post("/setup/save")
    def setup_save():
        check_csrf()
        data = request.get_json(silent=True) or {}
        s = config.get_settings()
        key = (data.get("key") or "").strip() or s.get("LLM_API_KEY", "")
        if s.get("LLM_PROVIDER") != "fake" and (not key or session.get("tested_key") != key[-6:]):
            return jsonify(ok=False, message="Press Test key first; the key must pass the test.")
        sample = bool(data.get("sample"))
        values = {"LLM_API_KEY": key, "LLM_MODEL": (data.get("model") or "gpt-5-mini").strip()[:60],
                  "USE_SAMPLE_DATA": "true" if sample else "false"}
        if not sample:
            check = dataset.describe_folder(Path(data.get("export_dir") or ""), Path(data.get("company_dir") or ""))
            if not (check["export_ok"] and check["company_ok"]):
                return jsonify(ok=False, message=" ".join(check["messages"]))
            values.update(SAP_EXPORT_DIR=str(Path(data["export_dir"]).resolve()),
                          COMPANY_FILES_DIR=str(Path(data["company_dir"]).resolve()))
        config.save_settings(values)
        get_dataset(force=True)
        return jsonify(ok=True)

    # ----------------------------------------------------------------- pages
    @app.get("/")
    def index():
        ds = get_dataset()
        if ds is None:
            return render_template("error.html", message=_state["error"]), 500
        rows = []
        for p in ds.products():
            try:
                r = analysis.compare_product(ds, p["product"])
                rows.append({**p, "t": r["totals"], "c": r["counts"]})
            except Exception as exc:
                rows.append({**p, "error": str(exc)})
        return render_template("index.html", rows=rows, ds=ds, issues=len(ds.issues),
                               sample=config.get_settings().get("USE_SAMPLE_DATA") == "true")

    @app.get("/product/<product>")
    def product(product):
        ds = get_dataset()
        if ds is None:
            return render_template("error.html", message=_state["error"]), 500
        if not product.isdigit() or len(product) > 18:
            abort(404)
        try:
            r = analysis.compare_product(ds, product)
        except KeyError:
            abort(404)
        ev_index = {e["id"]: e for it in r["items"] for e in it["evidence"]}
        return render_template("product.html", r=r, ev=ev_index, ai_on=config.get_settings().get("LLM_PROVIDER") != "none")

    @app.post("/api/explain/<product>")
    def api_explain(product):
        check_csrf()
        ds = get_dataset()
        if ds is None or not product.isdigit():
            abort(404)
        r = analysis.compare_product(ds, product)
        use_ai = (request.get_json(silent=True) or {}).get("use_ai", True)
        key = (product, bool(use_ai))
        if key not in _state["answers"]:
            _state["answers"][key] = explain.explain(r, use_ai=bool(use_ai))
        res = _state["answers"][key]
        ev_index = {e["id"]: e for it in r["items"] for e in it["evidence"]}
        html = render_template("_answer.html", a=res["answer"], meta=res["meta"], ev=ev_index,
                               items={i["material"]: i for i in r["items"]})
        return jsonify(html=html, meta=res["meta"])

    @app.get("/product/<product>.csv")
    def product_csv(product):
        ds = get_dataset()
        if ds is None or not product.isdigit():
            abort(404)
        r = analysis.compare_product(ds, product)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["product", "material", "description", "direction", "old_unit_myr", "new_unit_myr", "qty", "contribution_myr",
                    "share_pct", "supplier_price_part_myr", "fx_part_myr", "status", "evidence_id", "supplier", "effective",
                    "change_pct", "remark", "remark_quality", "flags", "source_file", "source_sheet", "source_row"])
        for it in r["items"]:
            base = [r["product"], it["material"], it["description"], it["direction"], it["old_unit"], it["new_unit"], it["qty_new"],
                    round(it["contribution"], 4), it["share_of_change_pct"], round(it["price_part"], 4), round(it["fx_part"], 4), it["status"]]
            evs = it["evidence"] or [None]
            for e in evs:
                tail = ([e["id"], e["supplier"], e["effective"], e["change_pct"], e["remark"], e["remark_class"], " ".join(e["flags"]),
                         e["source"]["file"], e["source"]["sheet"], e["source"]["row"]] if e else [""] * 10)
                w.writerow([csv_safe(x) for x in base + tail])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=price_change_{r['product']}.csv"})

    @app.get("/issues")
    def issues():
        ds = get_dataset()
        if ds is None:
            return render_template("error.html", message=_state["error"]), 500
        rows = []
        for mat, prs in ds.price_rows.items():
            for pr in prs:
                for f in pr["flags"]:
                    if f in ("supplier_not_in_sap", "material_not_in_sap", "unreadable_date", "formula_in_row", "price_written_as_text"):
                        rows.append({"type": f, "where": pr["source"].label(), "detail": f"{pr['supplier_raw']} {pr['effective']} {pr['price']}"})
                if pr["pending"]:
                    rows.append({"type": "no_reply_yet", "where": pr["source"].label(), "detail": f"{pr['supplier_raw']}: {pr['remark']}"})
        conflicts = []
        for p in ds.products():
            for it in analysis.compare_product(ds, p["product"])["items"]:
                for f in it["flags"]:
                    if f["type"] in ("price_conflict", "no_sap_price", "missing_in_price_list", "recost_mismatch", "old_bom_inconsistent"):
                        conflicts.append({"type": f["type"], "where": f"product {p['product']} item {it['material']}", "detail": f["detail"]})
        uniq = {(c["type"], c["detail"]): c for c in conflicts}
        return render_template("issues.html", file_issues=ds.issues, rows=rows, conflicts=list(uniq.values()))

    @app.post("/reload")
    def reload():
        check_csrf()
        get_dataset(force=True)
        return redirect(url_for("index"))

    @app.errorhandler(404)
    def nf(_):
        return render_template("error.html", message="That page or product does not exist."), 404

    return app
