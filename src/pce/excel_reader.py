"""Readers for the company's own Excel files (read only, never modified).

* price_lists/PriceList_<material>_*.xlsx : one per item, several different layouts.
* Old Product Bom/OldBOM_FY<year>_<product>_*.xlsx : frozen costing sheet of last year.

Columns are found by their header text, not by position, so a re-ordered or renamed
column in a newly generated file is still read.
"""
from __future__ import annotations

import re
from pathlib import Path

from .clean import parse_date, parse_number, parse_per, strip_leading_zeros, to_text
from .safe_files import formula_cells, open_workbook
from .sap_reader import Source

PRICE_COLUMNS = {
    "date": ["eff. date", "effective", "eff date", "date", "valid from"],
    "supplier": ["supplier name", "supplier", "vendor", "vendor name"],
    "origin": ["origin", "local/os", "local / os"],
    "currency": ["cur", "ccy", "curr", "currency", "crcy"],
    "per": ["per", "uom qty", "price unit"],
    "old_price": ["old price", "before", "previous price"],
    "price": ["new price", "unit price", "after", "price", "net price"],
    "change": ["chg %", "%", "chg", "change"],
    "remark": ["why", "supplier remarks", "reason (supplier)", "remarks", "reason", "remark", "comments"],
    "received": ["recv", "date rec'd", "received", "date received"],
    "no": ["no.", "no", "#"],
}


def _norm(h) -> str:
    return to_text(h).lower().strip(" :")


def map_header(cells) -> dict[str, int]:
    """Map logical column -> 1-based column index using the synonyms above."""
    found = {}
    norm = [_norm(c) for c in cells]
    for key, names in PRICE_COLUMNS.items():
        for name in names:                       # synonyms in priority order
            for idx, h in enumerate(norm, start=1):
                if h == name and idx not in found.values():
                    found[key] = idx
                    break
            if key in found:
                break
    return found


def is_yellow(cell) -> bool:
    fill = cell.fill
    if not fill or not fill.fill_type:
        return False
    rgb = fill.fgColor.rgb if isinstance(fill.fgColor.rgb, str) else None
    if not rgb or len(rgb) < 6:
        return False
    r, g, b = (int(rgb[-6:][i:i + 2], 16) for i in (0, 2, 4))
    return r > 200 and g > 190 and b < r - 25


def _material_from_filename(name: str):
    m = re.search(r"PriceList_0*(\d+)", name, re.IGNORECASE)
    return m.group(1) if m else None


def read_price_list(path: Path):
    """Returns (rows, issues). Each row is a price event with its source cell."""
    issues = []
    wb, wbf = open_workbook(path)
    material = _material_from_filename(path.name)
    rows = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            issues.append({"type": "hidden_sheet", "file": path.name, "sheet": ws.title,
                           "detail": "hidden sheet not used"})
            continue
        fcells = formula_cells(wbf[ws.title])
        header_row, colmap = None, {}
        for r in range(1, min(ws.max_row, 30) + 1):
            cm = map_header([c.value for c in ws[r]])
            if {"date", "supplier", "price"} <= cm.keys() or ({"date", "price"} <= cm.keys() and len(cm) >= 4):
                header_row, colmap = r, cm
                break
        if not header_row:
            continue
        # material number written in the sheet header area, cross-checked with the file name
        head_text = " ".join(to_text(c.value) for r in range(1, header_row) for c in ws[r] if c.value is not None)
        m = re.search(r"\b(1\d{5})\b", head_text)
        if m and material and m.group(1) != material:
            issues.append({"type": "material_mismatch", "file": path.name, "sheet": ws.title,
                           "detail": f"file name says {material}, sheet says {m.group(1)}"})
        last_supplier = None
        for r in range(header_row + 1, ws.max_row + 1):
            cells = ws[r]
            get = lambda k: cells[colmap[k] - 1].value if k in colmap and colmap[k] - 1 < len(cells) else None
            values = [c.value for c in cells]
            if not any(v is not None and to_text(v) != "" for v in values):
                continue
            first = to_text(values[0])
            if re.fullmatch(r"-+\s*\d{4}\s*-+", first) or (first.startswith("---") and sum(v is not None for v in values) == 1):
                continue  # year divider
            supplier_raw = to_text(get("supplier"))
            if supplier_raw:
                last_supplier = supplier_raw
                carried = False
            else:
                supplier_raw, carried = last_supplier, True
            raw_date, raw_price = get("date"), get("price")
            eff = parse_date(raw_date)
            price = parse_number(raw_price)
            remark = to_text(get("remark"))
            yellow = any(is_yellow(c) for c in cells)
            flags = []
            if isinstance(raw_price, str) and raw_price.strip():
                flags.append("price_written_as_text")
            if raw_date is not None and eff is None:
                flags.append("unreadable_date")
            if any((r, c.column) in fcells for c in cells):
                flags.append("formula_in_row")
            if carried:
                flags.append("supplier_carried_down")
            rows.append({
                "material": material,
                "supplier_raw": supplier_raw or "",
                "effective": eff,
                "currency": to_text(get("currency")).upper() or None,
                "per": parse_per(get("per")),
                "per_raw": to_text(get("per")),
                "price": price,
                "old_price": parse_number(get("old_price")),
                "origin": to_text(get("origin")),
                "remark": remark,
                "received": parse_date(get("received")),
                "pending": yellow or price is None,
                "yellow": yellow,
                "flags": flags,
                "source": Source(path.name, ws.title, r),
            })
    if not rows:
        issues.append({"type": "no_rows", "file": path.name, "sheet": None,
                       "detail": "no price table found in this file"})
    return rows, issues


# --- old product BOM ------------------------------------------------------

OLD_BOM_COLUMNS = {
    "item_no": ["item"], "material": ["part no", "part no.", "material"], "description": ["part description", "description"],
    "qty": ["qty", "quantity"], "uom": ["uom"], "supplier": ["supplier"], "origin": ["origin"],
    "currency": ["cur", "currency"], "price": ["price"], "per": ["per"], "myr_unit": ["myr / unit", "myr/unit"],
    "unit_cost": ["unit cost (avg)", "unit cost"], "ext_cost": ["ext. cost", "ext cost", "value"],
}


def _map_old(cells):
    norm = [_norm(c) for c in cells]
    out = {}
    for key, names in OLD_BOM_COLUMNS.items():
        for idx, h in enumerate(norm, start=1):
            if h in names:
                out[key] = idx
                break
    return out


def read_old_bom(path: Path):
    issues = []
    wb, _ = open_workbook(path)
    m = re.search(r"OldBOM_FY(\d{4})_0*(\d+)", path.name, re.IGNORECASE)
    fiscal_year, product = (m.group(1), m.group(2)) if m else (None, None)
    ws = next((s for s in wb.worksheets if s.title.lower().startswith("costing")), wb.worksheets[0])
    costing_date, header_row, colmap = None, None, {}
    for r in range(1, min(ws.max_row, 30) + 1):
        vals = [c.value for c in ws[r]]
        texts = [_norm(v) for v in vals]
        if "product" in texts:
            idx = texts.index("product")
            nxt = next((v for v in vals[idx + 1:] if v is not None), None)
            if nxt is not None and strip_leading_zeros(nxt) != product:
                issues.append({"type": "product_mismatch", "file": path.name, "sheet": ws.title,
                               "detail": f"file name {product}, sheet {nxt}"})
        for i, t in enumerate(texts):
            if t.startswith("costing date"):
                costing_date = next((parse_date(v) for v in vals[i + 1:] if parse_date(v)), None)
        cm = _map_old(vals)
        if {"material", "qty", "unit_cost"} <= cm.keys():
            header_row, colmap = r, cm
            break
    if not header_row:
        raise ValueError(f"{path.name}: costing table not found")
    items, totals, current = [], {}, None
    for r in range(header_row + 1, ws.max_row + 1):
        cells = ws[r]
        get = lambda k: cells[colmap[k] - 1].value if k in colmap and colmap[k] - 1 < len(cells) else None
        first = to_text(cells[0].value)
        mat = to_text(get("material"))
        supplier = to_text(get("supplier"))
        if mat and re.fullmatch(r"\d+", mat):
            current = {
                "product": product, "item_no": to_text(get("item_no")), "material": strip_leading_zeros(mat),
                "description": to_text(get("description")), "qty": parse_number(get("qty")), "uom": to_text(get("uom")),
                "unit_cost": parse_number(get("unit_cost")), "ext_cost": parse_number(get("ext_cost")),
                "suppliers": [], "source": Source(path.name, ws.title, r),
            }
            items.append(current)
        elif not mat and supplier and current is None:
            continue
        if supplier and current is not None and (mat or not first):
            current["suppliers"].append({
                "supplier_raw": supplier, "origin": to_text(get("origin")), "currency": to_text(get("currency")).upper(),
                "price": parse_number(get("price")), "per": parse_per(get("per")) or 1,
                "myr_unit": parse_number(get("myr_unit")), "source": Source(path.name, ws.title, r),
            })
        label = first.lower()
        ext = parse_number(get("ext_cost"))
        if label.startswith("total material"):
            totals["material"] = ext
        elif label.startswith("assembly labour") or label.startswith("labour"):
            totals["labour"] = ext
            pct = re.search(r"(\d+(?:\.\d+)?)\s*%", first)
            totals["labour_pct"] = float(pct.group(1)) / 100 if pct else None
        elif label.startswith("factory overhead") or label.startswith("overhead"):
            totals["overhead"] = ext
            pct = re.search(r"(\d+(?:\.\d+)?)\s*%", first)
            totals["overhead_pct"] = float(pct.group(1)) / 100 if pct else None
        elif label.startswith("total product cost"):
            totals["product"] = ext
        if first and not mat and not supplier and first.isupper() and ext is None and not label.startswith("total"):
            current = None  # category heading such as 'METAL PARTS'
    fx = []
    fx_ws = next((s for s in wb.worksheets if "fx" in s.title.lower() or "rate" in s.title.lower()), None)
    if fx_ws is not None:
        for r in range(1, fx_ws.max_row + 1):
            vals = [c.value for c in fx_ws[r]]
            cur = to_text(vals[0]).upper() if vals else ""
            rate = parse_number(vals[1]) if len(vals) > 1 else None
            if re.fullmatch(r"[A-Z]{3}", cur) and rate:
                fx.append({"currency": cur, "rate": rate, "valid_from": parse_date(vals[2]) if len(vals) > 2 else None,
                           "source": Source(path.name, fx_ws.title, r)})
    return {"product": product, "fiscal_year": fiscal_year, "costing_date": costing_date,
            "items": items, "totals": totals, "fx": fx, "file": path.name}, issues
