"""Load every source file once into one linked, cleaned data set.

Nothing is written back to the source folders.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import excel_reader, sap_reader
from .clean import SupplierMatcher, classify_remark, looks_like_injection
from .safe_files import UnsafeFileError

OLD_BOM_DIR_NAMES = ["Old Product Bom", "Old Product BOM", "old_product_bom", "OldProductBom"]
PRICE_LIST_DIR_NAMES = ["price_lists", "Price Lists", "price lists", "PriceLists"]


def _find_dir(base: Path, names: list[str]) -> Path | None:
    for n in names:
        if (base / n).is_dir():
            return base / n
    for p in base.iterdir() if base.is_dir() else []:
        if p.is_dir() and p.name.lower().replace(" ", "").replace("_", "") in {n.lower().replace(" ", "").replace("_", "") for n in names}:
            return p
    return None


@dataclass
class DataSet:
    export_dir: Path
    company_dir: Path
    vendors: dict = field(default_factory=dict)
    materials: dict = field(default_factory=dict)
    fx: list = field(default_factory=list)
    bom: list = field(default_factory=list)
    costed: list = field(default_factory=list)
    costed_totals: dict = field(default_factory=dict)
    costing_date: object = None
    run_date: object = None
    conditions: list = field(default_factory=list)
    price_rows: dict = field(default_factory=lambda: defaultdict(list))   # material -> rows
    old_boms: dict = field(default_factory=dict)                           # product -> parsed sheet
    issues: list = field(default_factory=list)
    matcher: SupplierMatcher | None = None

    def products(self):
        seen = {}
        for line in self.costed or self.bom:
            seen.setdefault(line["product"], line["product_description"])
        return [{"product": p, "description": d, "has_old_bom": p in self.old_boms} for p, d in sorted(seen.items())]

    def vendor_name(self, vid):
        return self.vendors.get(vid, {}).get("name") if vid else None


def describe_folder(export_dir: Path | None, company_dir: Path | None) -> dict:
    """Plain-language check of the two folders for the first-run pop-up."""
    out = {"export_ok": False, "company_ok": False, "export_found": [], "company_found": {}, "messages": []}
    if export_dir and export_dir.is_dir():
        need = [sap_reader.BOM_FILE, sap_reader.COSTED_FILE, sap_reader.CONDITIONS_FILE,
                sap_reader.VENDOR_FILE, sap_reader.MATERIAL_FILE, sap_reader.FX_FILE]
        out["export_found"] = [n for n in need if (export_dir / n).is_file()]
        missing = [n for n in need if n not in out["export_found"]]
        out["export_ok"] = not missing
        out["messages"].append(f"SAP export folder: found {len(out['export_found'])} of 6 SAP files"
                               + (f"; missing {', '.join(missing)}" if missing else ""))
    else:
        out["messages"].append("SAP export folder: not found or not a folder")
    if company_dir and company_dir.is_dir():
        pl = _find_dir(company_dir, PRICE_LIST_DIR_NAMES)
        ob = _find_dir(company_dir, OLD_BOM_DIR_NAMES)
        npl = len(list(pl.glob("*.xlsx"))) if pl else 0
        nob = len(list(ob.glob("*.xlsx"))) if ob else 0
        out["company_found"] = {"price_lists": npl, "old_boms": nob}
        out["company_ok"] = npl > 0 and nob > 0
        out["messages"].append(f"Company folder: {npl} price lists and {nob} old product BOM sheets")
    else:
        out["messages"].append("Company folder: not found or not a folder")
    return out


def load(export_dir: Path, company_dir: Path) -> DataSet:
    ds = DataSet(Path(export_dir), Path(company_dir))
    ex = ds.export_dir

    def guarded(label, fn, *args):
        try:
            return fn(*args)
        except (UnsafeFileError, ValueError, KeyError, OSError) as exc:
            ds.issues.append({"type": "file_error", "file": label, "sheet": None, "detail": str(exc)})
            return None

    ds.vendors = guarded(sap_reader.VENDOR_FILE, sap_reader.read_vendors, ex) or {}
    ds.materials = guarded(sap_reader.MATERIAL_FILE, sap_reader.read_materials, ex) or {}
    ds.fx = guarded(sap_reader.FX_FILE, sap_reader.read_fx, ex) or []
    res = guarded(sap_reader.BOM_FILE, sap_reader.read_bom, ex)
    if res:
        ds.bom, rep = res
        ds.run_date = rep.run_date
    res = guarded(sap_reader.COSTED_FILE, sap_reader.read_costed_bom, ex)
    if res:
        ds.costed, ds.costed_totals, rep = res
        ds.costing_date = rep.costing_date or rep.run_date
    res = guarded(sap_reader.CONDITIONS_FILE, sap_reader.read_conditions, ex)
    if res:
        ds.conditions, _ = res
    ds.matcher = SupplierMatcher({k: v["name"] for k, v in ds.vendors.items()})

    pl_dir = _find_dir(ds.company_dir, PRICE_LIST_DIR_NAMES)
    if pl_dir:
        for path in sorted(pl_dir.glob("*.xls*")):
            if path.name.startswith("~$"):
                continue  # Excel lock file
            res = guarded(path.name, excel_reader.read_price_list, path)
            if not res:
                continue
            rows, issues = res
            ds.issues.extend(issues)
            for r in rows:
                vid, method = ds.matcher.match(r["supplier_raw"])
                r["vendor_id"], r["match"] = vid, method
                r["remark_class"] = classify_remark(r["remark"])
                r["injection_suspect"] = looks_like_injection(r["remark"])
                if r["injection_suspect"]:
                    r["remark_class"] = "suspect"  # shown as a quote, never used as a reason
                if not vid:
                    r["flags"].append("supplier_not_in_sap")
                if r["material"] not in ds.materials:
                    r["flags"].append("material_not_in_sap")
                ds.price_rows[r["material"]].append(r)
    else:
        ds.issues.append({"type": "missing_folder", "file": "price_lists", "sheet": None,
                          "detail": "no price list folder found in the company folder"})

    ob_dir = _find_dir(ds.company_dir, OLD_BOM_DIR_NAMES)
    if ob_dir:
        for path in sorted(ob_dir.glob("*.xls*")):
            if path.name.startswith("~$"):
                continue
            res = guarded(path.name, excel_reader.read_old_bom, path)
            if not res:
                continue
            sheet, issues = res
            ds.issues.extend(issues)
            for it in sheet["items"]:
                for s in it["suppliers"]:
                    s["vendor_id"], s["match"] = ds.matcher.match(s["supplier_raw"])
            if sheet["product"] in ds.old_boms:
                ds.issues.append({"type": "duplicate_old_bom", "file": path.name, "sheet": None,
                                  "detail": f"second old BOM for product {sheet['product']}; the later fiscal year is used"})
                if (sheet["fiscal_year"] or "") < (ds.old_boms[sheet["product"]]["fiscal_year"] or ""):
                    continue
            ds.old_boms[sheet["product"]] = sheet
    else:
        ds.issues.append({"type": "missing_folder", "file": "Old Product Bom", "sheet": None,
                          "detail": "no old product BOM folder found in the company folder"})
    return ds
