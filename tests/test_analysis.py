"""Re-costing, comparison and linking, on the sample data cut from the legacy files."""
import shutil

import openpyxl
import pytest

from pce import analysis, dataset
from conftest import SAMPLE_CO, SAMPLE_EX


def test_files_read_without_problems(ds):
    assert ds.issues == []
    assert len(ds.products()) == 3
    assert ds.costing_date.isoformat() == "2026-12-01"
    layouts = {r["source"].sheet for rows in ds.price_rows.values() for r in rows}
    assert {"Price History", "PRICE LIST", "prices", "Sheet1"} <= layouts  # all 4 layouts read


@pytest.mark.parametrize("product", ["200001", "200004", "200006"])
def test_recosting_reproduces_sap(ds, product):
    r = analysis.compare_product(ds, product)
    assert r["totals"]["recost_matches_sap"]
    for it in r["items"]:
        assert it["recost_ok"], it["material"]


@pytest.mark.parametrize("product", ["200001", "200004", "200006"])
def test_contributions_add_up(ds, product):
    r = analysis.compare_product(ds, product)
    t = r["totals"]
    assert sum(i["contribution"] for i in r["items"]) == pytest.approx(t["delta"], abs=0.002)
    assert t["price_part"] + t["fx_part"] + t["mix_part"] + t["qty_part"] == pytest.approx(t["delta"], abs=0.01)
    old = r["totals"]["old_material"]
    assert t["delta_pct"] == pytest.approx(t["delta"] / old * 100, abs=0.01)


def test_known_answer_rice_cooker(ds):
    r = analysis.compare_product(ds, "200001")
    assert r["totals"]["old_material"] == pytest.approx(58.0214)
    assert r["totals"]["new_material"] == pytest.approx(61.6005, abs=1e-4)
    top = r["items"][0]
    assert top["material"] == "100018" and top["direction"] == "up"


def test_price_conflict_is_flagged(ds):
    r = analysis.compare_product(ds, "200001")
    basket = next(i for i in r["items"] if i["material"] == "100018")
    conflicts = [f for f in basket["flags"] if f["type"] == "price_conflict"]
    assert conflicts and "2.46" in conflicts[0]["detail"] and "2.64" in conflicts[0]["detail"]
    row = next(e for e in basket["evidence"] if e["source"]["row"] == 25)
    assert "price_differs_from_sap" in row["flags"]


def test_blank_remarks_give_no_reason(ds):
    r = analysis.compare_product(ds, "200001")
    coil = next(i for i in r["items"] if i["material"] == "100012")
    assert coil["direction"] == "down" and coil["status"] == "unexplained"
    assert all(e["remark_class"] == "blank" for e in coil["evidence"])


def test_contradicting_remark_flagged(ds):
    r = analysis.compare_product(ds, "200001")
    pot = next(i for i in r["items"] if i["material"] == "100009")
    ev = next(e for e in pot["evidence"] if e["remark"] == "supplier said cost up")
    assert ev["change_pct"] < 0 and "remark_contradicts_price" in ev["flags"]


def test_every_evidence_traceable(ds):
    for p in ds.products():
        for it in analysis.compare_product(ds, p["product"])["items"]:
            for e in it["evidence"]:
                assert e["source"]["file"].startswith("PriceList_") and e["source"]["sheet"] and e["source"]["row"] > 0


def test_unknown_product():
    ds = dataset.load(SAMPLE_EX, SAMPLE_CO)
    with pytest.raises(KeyError):
        analysis.compare_product(ds, "999999")


def test_formula_and_malformed_files_are_safe(tmp_path):
    ex = tmp_path / "exports"
    co = tmp_path / "company"
    shutil.copytree(SAMPLE_EX, ex)
    shutil.copytree(SAMPLE_CO, co)
    pl = co / "price_lists"
    (pl / "PriceList_100099_BROKEN.xlsx").write_bytes(b"this is not an excel file")
    (pl / "PriceList_100098_NOTES.txt").write_text("ignored")
    f = next(pl.glob("PriceList_100005_*.xlsx"))
    wb = openpyxl.load_workbook(f)
    ws = wb.active
    ws.cell(row=ws.max_row, column=2).value = '=HYPERLINK("http://evil","x")'
    wb.save(f)
    ds2 = dataset.load(ex, co)
    assert any(i["file"] == "PriceList_100099_BROKEN.xlsx" and i["type"] == "file_error" for i in ds2.issues)
    rows = ds2.price_rows["100005"]
    assert any("formula_in_row" in r["flags"] for r in rows)
    assert analysis.compare_product(ds2, "200001")  # still works
