"""Cut a small sample out of the full legacy folders, without hand editing.

    python sample_data/make_sample.py --exports <SAP export folder> --company <company folder>

Keeps 3 finished products and only the items, suppliers, prices, price lists and old
product BOM sheets they use. The files keep their original layout, so the same code
reads the sample and the real folders. Products kept unseen for the evaluation
(see submission/evaluation.md) are never put in the sample.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

SAMPLE_PRODUCTS = ["200001", "200004", "200006"]
UNSEEN_PRODUCTS = ["200009", "200010", "200011", "200012"]   # evaluation only
HERE = Path(__file__).resolve().parent


def code(cell: str) -> str:
    return cell.strip().lstrip("0")


def cut_sap_list(src: Path, dst: Path, keep_row, group_col: int | None = None):
    """Copy an SAP list report, keeping header lines, the kept rows and the matching '*' subtotals."""
    lines = src.read_text(encoding="utf-8").splitlines()
    out, kept, groups, in_data = [], 0, set(), False
    for line in lines:
        cells = line.split(";")
        if cells[0][:1].isdigit():
            in_data = True
            if keep_row(cells):
                out.append(line)
                kept += 1
                if group_col is not None:
                    groups.add(cells[group_col].strip())
            continue
        if line.startswith("**"):
            parts = line.split(";")
            for i, p in enumerate(parts):
                if p.strip().isdigit():
                    parts[i] = str(kept)
            out.append(";".join(parts))
            continue
        if line.startswith("*"):
            if any(g and g in line for g in groups):
                out.append(line)
            continue
        if not in_data:
            out.append(line)
    dst.write_text("\r\n".join(out) + "\r\n", encoding="utf-8")
    return kept


def cut_se16(src: Path, dst: Path, keep_row):
    lines = src.read_text(encoding="utf-8").splitlines()
    head_i = next(i for i, l in enumerate(lines) if "\t" in l)
    body = [l for l in lines[head_i + 1:] if l.strip() and keep_row(l.split("\t"))]
    top = [l.replace(l.split(":")[-1].strip(), str(len(body))) if l.startswith("Number of entries") else l for l in lines[:head_i + 1]]
    dst.write_text("\r\n".join(top + body) + "\r\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--exports", required=True, type=Path)
    ap.add_argument("--company", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=HERE)
    a = ap.parse_args(argv)
    assert not set(SAMPLE_PRODUCTS) & set(UNSEEN_PRODUCTS)
    ex_out, co_out = a.out / "exports", a.out / "company_files"
    for d in (ex_out, co_out):
        if d.exists():
            shutil.rmtree(d)
    (co_out / "price_lists").mkdir(parents=True)
    (co_out / "Old Product Bom").mkdir(parents=True)
    ex_out.mkdir(parents=True)

    # materials used by the sample products, from the BOM export
    materials = set()
    for line in (a.exports / "SAP_EXPORT_BOM.csv").read_text(encoding="utf-8").splitlines():
        c = line.split(";")
        if c[0][:1].isdigit() and code(c[0]) in SAMPLE_PRODUCTS:
            materials.add(code(c[3]))
    keep_prod = lambda c: code(c[0]) in SAMPLE_PRODUCTS
    cut_sap_list(a.exports / "SAP_EXPORT_BOM.csv", ex_out / "SAP_EXPORT_BOM.csv", keep_prod, 0)
    cut_sap_list(a.exports / "SAP_EXPORT_COSTED_BOM.csv", ex_out / "SAP_EXPORT_COSTED_BOM.csv", keep_prod, 0)
    vendors = set()
    for line in (a.exports / "SAP_EXPORT_PRICE_CONDITIONS.csv").read_text(encoding="utf-8").splitlines():
        c = line.split(";")
        if c[0][:1].isdigit() and code(c[2]) in materials:
            vendors.add(code(c[0]))
    cut_sap_list(a.exports / "SAP_EXPORT_PRICE_CONDITIONS.csv", ex_out / "SAP_EXPORT_PRICE_CONDITIONS.csv",
                 lambda c: code(c[2]) in materials, 0)
    cut_se16(a.exports / "SE16_LFA1.txt", ex_out / "SE16_LFA1.txt", lambda c: code(c[0]) in vendors)
    cut_se16(a.exports / "SE16_MARA.txt", ex_out / "SE16_MARA.txt", lambda c: code(c[0]) in materials | set(SAMPLE_PRODUCTS))
    shutil.copy2(a.exports / "SE16_TCURR.txt", ex_out / "SE16_TCURR.txt")

    n_pl = 0
    for f in sorted((a.company / "price_lists").glob("PriceList_*.xlsx")):
        if f.name.split("_")[1].lstrip("0") in materials:
            shutil.copy2(f, co_out / "price_lists" / f.name)
            n_pl += 1
    n_ob = 0
    for f in sorted((a.company / "Old Product Bom").glob("OldBOM_*.xlsx")):
        if f.name.split("_")[2].lstrip("0") in SAMPLE_PRODUCTS:
            shutil.copy2(f, co_out / "Old Product Bom" / f.name)
            n_ob += 1
    print(f"sample: {len(SAMPLE_PRODUCTS)} products, {len(materials)} items, {len(vendors)} suppliers, "
          f"{n_pl} price lists, {n_ob} old BOM sheets -> {a.out}")


if __name__ == "__main__":
    main()
