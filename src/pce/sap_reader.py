"""Readers for the SAP downloads in the export folder (read only).

SAP list reports are semicolon separated, with report headers, a dashed line under
the column titles, '*' subtotal lines, comma decimals, trailing minus signs and
18-digit material numbers. SE16 table downloads are tab separated.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .clean import parse_date, parse_number, parse_per, sap_inverted_date, strip_leading_zeros, to_text
from .safe_files import read_text

BOM_FILE = "SAP_EXPORT_BOM.csv"
COSTED_FILE = "SAP_EXPORT_COSTED_BOM.csv"
CONDITIONS_FILE = "SAP_EXPORT_PRICE_CONDITIONS.csv"
VENDOR_FILE = "SE16_LFA1.txt"
MATERIAL_FILE = "SE16_MARA.txt"
FX_FILE = "SE16_TCURR.txt"


@dataclass
class Source:
    file: str
    sheet: str | None
    row: int

    def label(self) -> str:
        return f"{self.file}" + (f" / {self.sheet}" if self.sheet else "") + f" / row {self.row}"

    def as_dict(self):
        return {"file": self.file, "sheet": self.sheet, "row": self.row}


@dataclass
class SapReport:
    header: list[str]
    rows: list[tuple[int, dict]]            # (line number, {column: raw text})
    footer: dict = field(default_factory=dict)
    run_date: object = None
    costing_date: object = None


def parse_sap_list(text: str) -> SapReport:
    lines = text.splitlines()
    header, rows, footer = None, [], {}
    run_date = costing_date = None
    for i, line in enumerate(lines, start=1):
        cells = [c.strip() for c in line.split(";")]
        low = line.lower()
        if "costing date:" in low:
            costing_date = parse_date(low.split("costing date:")[1].replace(";", " ").split()[0])
        if "run date:" in low and run_date is None:
            run_date = parse_date(low.split("run date:")[1].replace(";", " ").split()[0])
        if header is None:
            nxt = lines[i] if i < len(lines) else ""
            if nxt.replace(";", "").strip().startswith("---") and len([c for c in cells if c]) >= 3:
                header = cells
            continue
        if not line.strip() or set(line.replace(";", "").strip()) <= {"-"}:
            continue
        if cells[0].startswith("*"):
            label = next((c for c in cells[1:] if c), "")
            nums = [c for c in cells[1:] if c and c != label]
            footer[label.rstrip(":")] = nums
            continue
        if not cells[0][:1].isdigit():
            continue
        rows.append((i, dict(zip(header, cells))))
    if header is None:
        raise ValueError("no column header found")
    return SapReport(header, rows, footer, run_date, costing_date)


def parse_se16(text: str):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if "\t" in line:
            header = [h.strip() for h in line.split("\t")]
            out = []
            for j, data in enumerate(lines[i + 1:], start=i + 2):
                if not data.strip():
                    continue
                out.append((j, dict(zip(header, [d.strip() for d in data.split("\t")]))))
            return out
    raise ValueError("no table header found")


def _col(row: dict, *names):
    for n in names:
        for k, v in row.items():
            if k.lower() == n.lower():
                return v
    return None


def read_vendors(folder: Path):
    vendors = {}
    for line, r in parse_se16(read_text(folder / VENDOR_FILE)):
        vid = strip_leading_zeros(r["LIFNR"])
        vendors[vid] = {"vendor_id": vid, "name": to_text(r.get("NAME1")), "country": r.get("LAND1"),
                        "city": r.get("ORT01"), "currency": r.get("WAERS"),
                        "source": Source(VENDOR_FILE, None, line)}
    return vendors


def read_materials(folder: Path):
    mats = {}
    for line, r in parse_se16(read_text(folder / MATERIAL_FILE)):
        mid = strip_leading_zeros(r["MATNR"])
        mats[mid] = {"material": mid, "type": r.get("MTART"), "group": r.get("MATKL"),
                     "description": to_text(r.get("MAKTX")), "uom": r.get("MEINS"),
                     "source": Source(MATERIAL_FILE, None, line)}
    return mats


def read_fx(folder: Path):
    """Returns list of {currency, valid_from, rate} (MYR per 1 unit of currency)."""
    out = []
    for line, r in parse_se16(read_text(folder / FX_FILE)):
        if r.get("TCURR", "MYR") != "MYR":
            continue
        rate = parse_number(r.get("UKURS"))
        ffact = parse_number(r.get("FFACT")) or 1
        tfact = parse_number(r.get("TFACT")) or 1
        out.append({"currency": r["FCURR"], "valid_from": sap_inverted_date(r["GDATU"]),
                    "rate": rate * tfact / ffact, "source": Source(FX_FILE, None, line)})
    return out


def fx_rate(fx_rows, currency: str, on_date):
    """Rate valid on a date: latest valid_from <= date. MYR = 1."""
    if currency == "MYR":
        return 1.0, None
    cands = [r for r in fx_rows if r["currency"] == currency and r["valid_from"] and r["valid_from"] <= on_date]
    if not cands:
        return None, None
    best = max(cands, key=lambda r: r["valid_from"])
    return best["rate"], best


def read_bom(folder: Path):
    rep = parse_sap_list(read_text(folder / BOM_FILE))
    out = []
    for line, r in rep.rows:
        out.append({
            "product": strip_leading_zeros(_col(r, "Product")),
            "product_description": to_text(_col(r, "Product description")),
            "item_no": _col(r, "Item"),
            "material": strip_leading_zeros(_col(r, "Component")),
            "description": to_text(_col(r, "Component description")),
            "qty": parse_number(_col(r, "Qty"), decimal_comma=True),
            "uom": _col(r, "UoM"),
            "valid_from": parse_date(_col(r, "Valid from")),
            "source": Source(BOM_FILE, None, line),
        })
    return out, rep


def read_costed_bom(folder: Path):
    rep = parse_sap_list(read_text(folder / COSTED_FILE))
    out = []
    for line, r in rep.rows:
        out.append({
            "product": strip_leading_zeros(_col(r, "Product")),
            "product_description": to_text(_col(r, "Product description")),
            "item_no": _col(r, "Item"),
            "material": strip_leading_zeros(_col(r, "Component")),
            "description": to_text(_col(r, "Component description")),
            "qty": parse_number(_col(r, "Qty"), decimal_comma=True),
            "uom": _col(r, "UoM"),
            "unit_cost": parse_number(_col(r, "Unit cost"), decimal_comma=True),
            "value": parse_number(_col(r, "Value"), decimal_comma=True),
            "currency": _col(r, "Crcy"),
            "source": Source(COSTED_FILE, None, line),
        })
    totals = {}
    for label, nums in rep.footer.items():
        if label.lower().startswith("material cost"):
            prod = strip_leading_zeros(label.split()[-1])
            totals[prod] = parse_number(nums[0], decimal_comma=True) if nums else None
    return out, totals, rep


def read_conditions(folder: Path):
    rep = parse_sap_list(read_text(folder / CONDITIONS_FILE))
    out = []
    for line, r in rep.rows:
        out.append({
            "vendor_id": strip_leading_zeros(_col(r, "Vendor")),
            "vendor_name": to_text(_col(r, "Vendor name")),
            "material": strip_leading_zeros(_col(r, "Material")),
            "price": parse_number(_col(r, "Net price"), decimal_comma=True),
            "currency": _col(r, "Crcy"),
            "per": parse_per(_col(r, "Per")) or 1,
            "uom": _col(r, "UoM"),
            "valid_from": parse_date(_col(r, "Valid from")),
            "valid_to": parse_date(_col(r, "Valid to")),
            "change_pct": parse_number(_col(r, "Chg %"), decimal_comma=True),
            "source": Source(CONDITIONS_FILE, None, line),
        })
    return out, rep
