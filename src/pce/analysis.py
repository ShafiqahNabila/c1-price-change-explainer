"""Compare this year's costed BOM (SAP) with last year's frozen BOM and link every
changed item to its suppliers, their prices and the remark written for each change.

All arithmetic is done here, in code. The AI only ever summarises the result.

SAP costing rule (found from CS03 / the costed BOM export and the note in the old
BOM sheets, and checked by `recost`): the unit cost of an item is the simple average,
over every supplier with a price valid on the costing date, of
    price / per x exchange rate (MYR per 1 unit, latest TCURR rate valid on that date).
Product material cost = sum(qty x unit cost). Last year's sheets add labour and
overhead as a percentage of material cost.
"""
from __future__ import annotations

import re
from collections import defaultdict

from . import sap_reader
from .clean import remark_direction, remark_quality_flags

TOL_PRICE = 0.0051     # SAP condition list shows 2 decimals; the price lists 4
TOL_COST = 0.00006     # costed BOM unit cost shows 5 decimals

THEMES = [
    ("Raw material cost", r"steel|copper|\bcu\b|alumin|\balu\b|nickel|metal|resin|plastic|\bpp\b|\babs\b|oil|petrochem|brass|zinc|paper|pulp|raw material|material cost|ingot|silicon|rubber|glass"),
    ("Labour cost", r"labou?r|wage|worker|manpower|salary"),
    ("Freight and logistics", r"freight|shipping|container|logistic|transport|surcharge"),
    ("Exchange rate", r"exchange|currency|\bfx\b|usd|rmb|ringgit|myr|euro?\b|forex"),
    ("Duty and tariff", r"duty|tariff|tax|trade tension|customs"),
    ("Energy and utilities", r"electric|energy|power cost|utilit|gas price|fuel"),
    ("General inflation or yearly adjustment", r"inflation|general cost|yearly|annual|price revision|adjustment|increment"),
    ("Discount or competitive pricing", r"discount|promo|competitive|volume|commitment|better price|cost reduced|reduced"),
]


def themes_for(remark: str) -> list[str]:
    text = (remark or "").lower()
    return [name for name, pat in THEMES if re.search(pat, text)]


def _latest(rows, on_date):
    """Latest usable row per supplier key with effective date <= on_date."""
    best = {}
    for r in rows:
        if r["effective"] is None or r["effective"] > on_date or r["price"] is None or r["pending"]:
            continue
        key = r["vendor_id"] or ("?" + r["supplier_raw"].upper())
        if key not in best or (r["effective"], r["source"].row) >= (best[key]["effective"], best[key]["source"].row):
            best[key] = r
    return best


def _previous(rows, row):
    key = row["vendor_id"] or ("?" + row["supplier_raw"].upper())
    prior = [r for r in rows if (r["vendor_id"] or ("?" + r["supplier_raw"].upper())) == key
             and r["effective"] and row["effective"] and r["effective"] < row["effective"] and r["price"] is not None]
    return max(prior, key=lambda r: (r["effective"], r["source"].row)) if prior else None


def _sap_condition(ds, vendor_id, material, on_date):
    for c in ds.conditions:
        if c["vendor_id"] == vendor_id and c["material"] == material and c["valid_from"] <= on_date <= c["valid_to"]:
            return c
    return None


def _per(ds, row, material):
    if row.get("per"):
        return row["per"], "price list"
    c = next((c for c in ds.conditions if c["vendor_id"] == row.get("vendor_id") and c["material"] == material), None)
    if c:
        return c["per"], "SAP condition (per not written in price list)"
    return 1, "assumed 1 (not written anywhere)"


def supplier_prices_on(ds, material, on_date, flags=None):
    """Per-supplier MYR unit price on a date, as SAP would cost it.

    Uses the price list (4 decimals) for suppliers SAP knows, cross-checked against the
    SAP price condition; when they disagree, the SAP price is used (it is what the
    costed BOM uses) and the conflict is flagged.
    """
    flags = flags if flags is not None else []
    rows = ds.price_rows.get(material, [])
    latest = _latest(rows, on_date)
    out = {}
    for key, r in latest.items():
        vid = r["vendor_id"]
        if not vid:
            flags.append({"type": "supplier_not_in_sap", "detail":
                          f"'{r['supplier_raw']}' in the price list is not in the SAP vendor master; not used in the cost",
                          "source": r["source"].as_dict()})
            continue
        per, per_src = _per(ds, r, material)
        price, currency, used = r["price"], r["currency"], "price list"
        cond = _sap_condition(ds, vid, material, on_date)
        if cond is None:
            flags.append({"type": "no_sap_price", "detail":
                          f"{ds.vendor_name(vid)}: price list has {r['currency']} {r['price']} from {r['effective']} but SAP has no price valid on {on_date}; not used in the cost",
                          "source": r["source"].as_dict()})
            continue
        if cond["currency"] != currency or abs(cond["price"] / cond["per"] - price / per) * cond["per"] > TOL_PRICE:
            flags.append({"type": "price_conflict", "detail":
                          f"{ds.vendor_name(vid)}: price list says {currency} {price} per {per} (from {r['effective']}), "
                          f"SAP says {cond['currency']} {cond['price']} per {cond['per']} (from {cond['valid_from']}). SAP price used.",
                          "source": r["source"].as_dict(), "sap_source": cond["source"].as_dict()})
            price, currency, per, used = cond["price"], cond["currency"], cond["per"], "SAP condition"
        rate, fxrow = sap_reader.fx_rate(ds.fx, currency, on_date)
        if rate is None:
            flags.append({"type": "no_fx_rate", "detail": f"no {currency} rate valid on {on_date}", "source": r["source"].as_dict()})
            continue
        out[vid] = {"vendor_id": vid, "name": ds.vendor_name(vid), "currency": currency, "price": price, "per": per,
                    "per_source": per_src, "rate": rate, "myr_unit": price / per * rate, "price_from": used,
                    "row": r, "fx_source": fxrow["source"].as_dict() if fxrow else None}
    # suppliers SAP prices but the item manager's price list does not mention
    for c in ds.conditions:
        if c["material"] == material and c["valid_from"] <= on_date <= c["valid_to"] and c["vendor_id"] not in out \
                and not any(r["vendor_id"] == c["vendor_id"] for r in latest.values()):
            rate, fxrow = sap_reader.fx_rate(ds.fx, c["currency"], on_date)
            if rate is None:
                continue
            flags.append({"type": "missing_in_price_list", "detail":
                          f"{ds.vendor_name(c['vendor_id'])} has a SAP price but no row in the price list; SAP price used, no remark available",
                          "source": c["source"].as_dict()})
            out[c["vendor_id"]] = {"vendor_id": c["vendor_id"], "name": ds.vendor_name(c["vendor_id"]), "currency": c["currency"],
                                   "price": c["price"], "per": c["per"], "per_source": "SAP condition", "rate": rate,
                                   "myr_unit": c["price"] / c["per"] * rate, "price_from": "SAP condition", "row": None,
                                   "fx_source": fxrow["source"].as_dict() if fxrow else None}
    return out


def _evidence(ds, material, row, kind):
    rows = ds.price_rows.get(material, [])
    prev = _previous(rows, row)
    change = None
    if prev and prev["price"] and row["price"] is not None and prev.get("currency") == row.get("currency"):
        p_per = prev["per"] or row["per"] or 1
        r_per = row["per"] or prev["per"] or 1
        change = (row["price"] / r_per) / (prev["price"] / p_per) - 1
    flags = list(row["flags"])
    cls = row["remark_class"]
    if cls in ("blank", "vague", "pending", "suspect"):
        flags.append(f"remark_{cls}")
    direction = remark_direction(row["remark"])
    if change is not None and abs(change) > 0.0005:
        if direction and (direction > 0) != (change > 0):
            flags.append("remark_contradicts_price")
        if cls == "no_change":
            flags.append("remark_says_unchanged_but_price_changed")
    if cls != "no_change" and change is not None and abs(change) <= 0.0005 and cls == "specific" and direction:
        flags.append("remark_gives_reason_but_price_unchanged")
    flags.extend(remark_quality_flags(row["remark"], row["currency"]))
    if row["injection_suspect"]:
        flags.append("possible_instruction_in_supplier_text")
    if row["match"] in ("prefix", "fuzzy"):
        flags.append(f"supplier_name_{row['match']}_matched")
    return {
        "id": f"{material}:{row['source'].row}",
        "kind": kind,
        "material": material,
        "supplier": ds.vendor_name(row["vendor_id"]) or row["supplier_raw"],
        "supplier_as_written": row["supplier_raw"],
        "vendor_id": row["vendor_id"],
        "effective": row["effective"].isoformat() if row["effective"] else None,
        "currency": row["currency"],
        "price": row["price"],
        "per": row["per"],
        "previous_price": prev["price"] if prev else None,
        "previous_effective": prev["effective"].isoformat() if prev and prev["effective"] else None,
        "change_pct": round(change * 100, 2) if change is not None else None,
        "remark": row["remark"],
        "remark_class": cls,
        "themes": themes_for(row["remark"]) if cls == "specific" else [],
        "flags": sorted(set(flags)),
        "source": row["source"].as_dict(),
        "source_label": row["source"].label(),
    }


def compare_product(ds, product: str) -> dict:
    product = str(product).lstrip("0")
    new_lines = [l for l in ds.costed if l["product"] == product]
    if not new_lines:
        raise KeyError(f"product {product} is not in the SAP costed BOM export")
    bom_lines = {l["material"]: l for l in ds.bom if l["product"] == product}
    old = ds.old_boms.get(product)
    new_date = ds.costing_date
    old_date = old["costing_date"] if old else None
    year = new_date.year
    flags = []
    if old is None:
        flags.append({"type": "no_old_bom", "detail": f"no old product BOM sheet for {product}; every item is shown as new"})
    old_items = {it["material"]: it for it in (old["items"] if old else [])}
    old_rates = {f["currency"]: f["rate"] for f in (old["fx"] if old else [])}

    items = []
    materials = list(dict.fromkeys([l["material"] for l in new_lines] + list(old_items)))
    for mat in materials:
        new = next((l for l in new_lines if l["material"] == mat), None)
        oi = old_items.get(mat)
        iflags = []
        desc = (new or {}).get("description") or (oi or {}).get("description") or ds.materials.get(mat, {}).get("description", "")
        qty_new = new["qty"] if new else 0.0
        qty_old = oi["qty"] if oi else 0.0
        new_unit = new["unit_cost"] if new else None
        old_unit = oi["unit_cost"] if oi else None
        new_ext = new["value"] if new else 0.0
        old_ext = oi["ext_cost"] if oi and oi["ext_cost"] is not None else (qty_old * (old_unit or 0))
        if new and mat in bom_lines and abs((bom_lines[mat]["qty"] or 0) - qty_new) > 1e-9:
            iflags.append({"type": "bom_qty_conflict", "detail": "BOM listing and costed BOM show different quantities"})
        if new and oi and abs(qty_new - qty_old) > 1e-9:
            iflags.append({"type": "qty_changed", "detail": f"quantity changed from {qty_old:g} to {qty_new:g} {new['uom']}"})
        if new and not oi and old is not None:
            iflags.append({"type": "item_added", "detail": "item is in the new BOM but not in last year's BOM"})
        if oi and not new:
            iflags.append({"type": "item_removed", "detail": "item was in last year's BOM but is not in the new BOM"})

        # --- re-cost today (must reproduce SAP) -------------------------------
        cur = supplier_prices_on(ds, mat, new_date, iflags) if new else {}
        recost = sum(s["myr_unit"] for s in cur.values()) / len(cur) if cur else None
        recost_ok = recost is not None and new_unit is not None and abs(recost - new_unit) <= TOL_COST
        if new and not recost_ok:
            iflags.append({"type": "recost_mismatch", "detail":
                           f"re-costing gives {recost if recost is None else round(recost, 5)} MYR, SAP shows {new_unit}; supplier breakdown is approximate"})

        # --- old supplier values from last year's sheet -------------------------
        old_sup = {}
        for s in (oi["suppliers"] if oi else []):
            key = s["vendor_id"] or ("?" + s["supplier_raw"].upper())
            if not s["vendor_id"]:
                iflags.append({"type": "old_bom_supplier_unknown", "detail": f"old BOM supplier '{s['supplier_raw']}' is not in SAP",
                               "source": s["source"].as_dict()})
            old_sup[key] = s
        if oi and old_sup:
            avg = sum((s["myr_unit"] or 0) for s in old_sup.values()) / len(old_sup)
            if old_unit is not None and abs(avg - old_unit) > 0.0006:
                iflags.append({"type": "old_bom_inconsistent", "detail":
                               f"old BOM unit cost {old_unit} is not the average of its supplier rows ({avg:.5f})",
                               "source": oi["source"].as_dict()})

        # --- per-supplier effect on the unit cost --------------------------------
        n_new, n_old = len(cur), len(old_sup)
        suppliers = []
        for key in list(dict.fromkeys(list(cur) + list(old_sup))):
            c, o = cur.get(key), old_sup.get(key)
            entry = {"vendor_id": key if not key.startswith("?") else None,
                     "name": (c or {}).get("name") or ds.vendor_name((o or {}).get("vendor_id")) or (o or {}).get("supplier_raw"),
                     "status": "both" if c and o else ("new_supplier" if c else "dropped_supplier")}
            if o:
                entry.update(old_currency=o["currency"], old_price=o["price"], old_per=o["per"],
                             old_rate=old_rates.get(o["currency"], 1.0 if o["currency"] == "MYR" else None),
                             old_myr=o["myr_unit"], old_source=o["source"].as_dict())
            if c:
                entry.update(new_currency=c["currency"], new_price=c["price"], new_per=c["per"], new_rate=c["rate"],
                             new_myr=c["myr_unit"], price_from=c["price_from"],
                             new_source=c["row"]["source"].as_dict() if c["row"] else None, fx_source=c["fx_source"])
            if c and o and n_new:
                o_ppu = (o["price"] or 0) / (o["per"] or 1)
                c_ppu = c["price"] / c["per"]
                o_rate = entry.get("old_rate") or (o["myr_unit"] / o_ppu if o_ppu else c["rate"])
                same_cur = o["currency"] == c["currency"]
                price_eff = (c_ppu - o_ppu) * o_rate if same_cur else c["myr_unit"] - o["myr_unit"]
                fx_eff = c_ppu * (c["rate"] - o_rate) if same_cur else 0.0
                mix = o["myr_unit"] * (1 / n_new - 1 / n_old)
                entry.update(price_effect=price_eff / n_new, fx_effect=fx_eff / n_new, mix_effect=mix,
                             own_currency_change_pct=round((c_ppu / o_ppu - 1) * 100, 2) if o_ppu else None)
                if not same_cur:
                    iflags.append({"type": "currency_changed", "detail": f"{entry['name']} quoted {o['currency']} last year and {c['currency']} now"})
            elif c:
                entry.update(price_effect=0.0, fx_effect=0.0, mix_effect=c["myr_unit"] / n_new)
            elif o:
                entry.update(price_effect=0.0, fx_effect=0.0, mix_effect=-(o["myr_unit"] or 0) / n_old if n_old else 0.0)
            entry["unit_effect"] = entry["price_effect"] + entry["fx_effect"] + entry["mix_effect"]
            entry["product_effect"] = entry["unit_effect"] * qty_new
            suppliers.append(entry)

        # --- this year's remarks (evidence) and next year's quotes ---------------
        evidence, outlook = [], []
        for r in sorted(ds.price_rows.get(mat, []), key=lambda r: (r["effective"] or new_date, r["source"].row)):
            if r["effective"] is None:
                continue
            if r["effective"].year == year:
                e = _evidence(ds, mat, r, "this_year")
                if r["effective"] > new_date:
                    e["flags"].append("effective_after_costing_date")
                evidence.append(e)
            elif r["effective"].year == year + 1:
                outlook.append(_evidence(ds, mat, r, "next_year"))

        conflict_rows = {(f["source"]["file"], f["source"]["row"]) for f in iflags if f["type"] == "price_conflict" and f.get("source")}
        for e in evidence:
            if (e["source"]["file"], e["source"]["row"]) in conflict_rows:
                e["flags"].append("price_differs_from_sap")
        delta_unit = (new_unit or 0) - (old_unit or 0) if new and oi else None
        contribution = new_ext - old_ext
        fx_part = sum(s["fx_effect"] for s in suppliers) * qty_new
        price_part = sum(s["price_effect"] for s in suppliers) * qty_new
        mix_part = sum(s["mix_effect"] for s in suppliers) * qty_new
        qty_part = (qty_new - qty_old) * (old_unit or 0) if new and oi else 0.0
        if not new:
            direction = "removed"
        elif not oi:
            direction = "added"
        elif abs(contribution) < 0.00005:
            direction = "unchanged"
        else:
            direction = "up" if contribution > 0 else "down"

        # Which suppliers moved, and is each move backed by a specific remark?
        explained, partly, unexplained = [], [], []
        for s in suppliers:
            if abs(s["price_effect"]) * max(qty_new, 1) < 0.00005 and s["status"] == "both":
                continue
            vid = s["vendor_id"]
            evs = [e for e in evidence if e["vendor_id"] == vid and e["change_pct"] not in (None, 0.0)
                   and "effective_after_costing_date" not in e["flags"]]
            if s["status"] != "both":
                continue
            good = [e for e in evs if e["remark_class"] == "specific" and "remark_contradicts_price" not in e["flags"]]
            if evs and len(good) == len(evs):
                explained.append(s["name"])
            elif good:
                partly.append(s["name"])
            else:
                unexplained.append(s["name"])
        if direction in ("unchanged",):
            status = "unchanged"
        elif direction in ("added", "removed"):
            status = "bom_change"
        elif not explained and not partly and not unexplained and abs(fx_part) > 0:
            status = "exchange_rate_only"
        elif explained and not unexplained and not partly:
            status = "explained"
        elif explained or partly:
            status = "partly_explained"
        else:
            status = "unexplained"

        # next-year projection (quotes for year+1, today's exchange rates held)
        projection = None
        if new and outlook:
            nxt = supplier_prices_on(ds, mat, new_date.replace(year=year + 1, month=1, day=1), [])
            pending = [e for e in outlook if "remark_pending" in e["flags"] or e["price"] is None]
            if nxt:
                proj = sum(s["price"] / s["per"] * sap_reader.fx_rate(ds.fx, s["currency"], new_date)[0] for s in nxt.values()) / len(nxt)
                projection = {"unit_cost": proj, "change_vs_now": proj - (new_unit or 0),
                              "product_effect": (proj - (new_unit or 0)) * qty_new,
                              "pending_quotes": [e["supplier"] for e in pending],
                              "note": "next year's quotes at today's exchange rates; suppliers that have not replied keep today's price"}

        items.append({
            "material": mat, "description": desc, "item_no": (new or oi or {}).get("item_no"),
            "uom": (new or {}).get("uom") or (oi or {}).get("uom"),
            "qty_old": qty_old, "qty_new": qty_new, "old_unit": old_unit, "new_unit": new_unit,
            "delta_unit": delta_unit, "old_ext": old_ext, "new_ext": new_ext, "contribution": contribution,
            "price_part": price_part, "fx_part": fx_part, "mix_part": mix_part, "qty_part": qty_part,
            "direction": direction, "status": status, "recost_unit": recost, "recost_ok": recost_ok,
            "suppliers": suppliers, "evidence": evidence, "outlook": outlook, "projection": projection,
            "explained_by": explained, "partly_explained_by": partly, "unexplained_suppliers": unexplained, "flags": iflags,
            "sap_source": new["source"].as_dict() if new else None,
            "old_source": oi["source"].as_dict() if oi else None,
        })

    old_total = old["totals"].get("material") if old else 0.0
    new_total = sum(l["value"] for l in new_lines)
    sap_total = ds.costed_totals.get(product)
    if sap_total is not None and abs(sap_total - new_total) > 0.001:
        flags.append({"type": "sap_total_mismatch", "detail": f"SAP total {sap_total} differs from the sum of lines {new_total:.4f}"})
    recost_total = sum((i["recost_unit"] or 0) * i["qty_new"] for i in items if i["new_unit"] is not None)
    lab = (old["totals"].get("labour_pct") if old else None) or 0.08
    ovh = (old["totals"].get("overhead_pct") if old else None) or 0.12
    delta = new_total - (old_total or 0)
    for i in items:
        i["share_of_change_pct"] = round(i["contribution"] / delta * 100, 1) if abs(delta) > 1e-9 else None
    items.sort(key=lambda i: -abs(i["contribution"]))
    changed = [i for i in items if i["direction"] != "unchanged"]
    proj_total = sum((i["projection"] or {}).get("product_effect", 0) for i in items)
    return {
        "product": product,
        "description": new_lines[0]["product_description"],
        "costing_date": new_date.isoformat() if new_date else None,
        "old_costing_date": old_date.isoformat() if old_date else None,
        "old_fiscal_year": old["fiscal_year"] if old else None,
        "old_file": old["file"] if old else None,
        "totals": {
            "old_material": old_total, "new_material": new_total, "delta": delta,
            "delta_pct": round(delta / old_total * 100, 2) if old_total else None,
            "sap_material_total": sap_total, "recost_material_total": recost_total,
            "recost_matches_sap": abs(recost_total - new_total) < 0.001 * max(1, len(items)) and all(i["recost_ok"] for i in items if i["new_unit"] is not None),
            "labour_pct": lab, "overhead_pct": ovh,
            "old_product_cost": old["totals"].get("product") if old else None,
            "new_product_cost": new_total * (1 + lab + ovh),
            "delta_product_cost": new_total * (1 + lab + ovh) - (old["totals"].get("product") or 0 if old else 0),
            "price_part": sum(i["price_part"] for i in items), "fx_part": sum(i["fx_part"] for i in items),
            "mix_part": sum(i["mix_part"] for i in items), "qty_part": sum(i["qty_part"] for i in items),
            "next_year_effect": proj_total,
        },
        "counts": {
            "items": len(items), "up": sum(i["direction"] == "up" for i in items),
            "down": sum(i["direction"] == "down" for i in items), "unchanged": sum(i["direction"] == "unchanged" for i in items),
            "added": sum(i["direction"] == "added" for i in items), "removed": sum(i["direction"] == "removed" for i in items),
            "explained": sum(i["status"] == "explained" for i in changed),
            "partly_explained": sum(i["status"] == "partly_explained" for i in changed),
            "unexplained": sum(i["status"] in ("unexplained", "exchange_rate_only") for i in changed),
        },
        "items": items,
        "flags": flags,
    }
