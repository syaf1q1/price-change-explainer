import datetime as dt
from decimal import Decimal

import openpyxl
import pytest
from openpyxl.styles import PatternFill

from pce.filesafety import UnsafeFile, check_file
from pce.pricelists import read_price_list
from pce.sap import SapData, load_sap
from pce.suppliers import SupplierMatcher
from pce.util import excel_date, excel_price, inverted_date, per_units, safe_cell_text, sap_date, sap_number


def test_sap_numbers_and_dates():
    assert sap_number("1.000") == Decimal(1000)
    assert sap_number("0,52") == Decimal("0.52")
    assert sap_number("3,45-") == Decimal("-3.45")
    assert sap_number("") is None
    assert sap_date("01.10.2025") == dt.date(2025, 10, 1)
    assert sap_date("31.12.9999") == dt.date.max
    assert inverted_date("79738998") == dt.date(2026, 10, 1)


@pytest.mark.parametrize("value,expected", [
    (dt.datetime(2026, 1, 1), dt.date(2026, 1, 1)),
    ("01/10/2025", dt.date(2025, 10, 1)),
    ("01-Oct-25", dt.date(2025, 10, 1)),
    ("01-Jan-27", dt.date(2027, 1, 1)),
])
def test_excel_dates(value, expected):
    assert excel_date(value) == (expected, None)


def test_excel_date_garbage_is_reported():
    d, problem = excel_date("next year")
    assert d is None and "unreadable" in problem


def test_excel_prices():
    assert excel_price(2.12) == (Decimal("2.12"), None, None)
    assert excel_price("CNY 3.74") == (Decimal("3.74"), "CNY", None)
    p, c, prob = excel_price("=1+1")
    assert p is None and "formula" in prob
    assert per_units("pc") == (1, None)
    assert per_units(1000) == (1000, None)


def test_csv_formula_injection_is_neutralised():
    assert safe_cell_text("=HYPERLINK(\"x\")").startswith("'")
    assert safe_cell_text("labour cost") == "labour cost"


def test_supplier_aliases(sample_ds):
    m = SupplierMatcher(sample_ds.sap.vendors)
    names = {v.lifnr: v.name for v in sample_ds.sap.vendors.values()}
    assert names[m.match("Stuttgart Technik")] == "STUTTGART TECHNIK KOMPONENTEN GMBH"
    assert names[m.match("Ho Chi")] == "HO CHI MINH HARDWARE JSC"
    assert names[m.match("TAIPEI THERMAL CONTROLS CO LTD")] == "TAIPEI THERMAL CONTROLS CO LTD"
    assert m.match("Kedah Metalcraft") is None  # unknown vendor stays unmatched, not guessed


def test_sap_report_reader_skips_page_headers(sample_ds):
    sap = sample_ds.sap
    assert set(sap.costed) == {"200001", "200003", "200006"}
    assert len(sap.costed["200001"].lines) == 15
    assert sap.costed["200001"].reported_total == Decimal("61.6005")
    assert sap.costing_date == dt.date(2026, 12, 1)
    assert all(c.per in (1, 100, 1000) for c in sap.conditions)


def test_missing_export_file_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="missing"):
        load_sap(tmp_path)


def test_file_safety(tmp_path):
    bad = tmp_path / "evil.exe"
    bad.write_bytes(b"MZ")
    with pytest.raises(UnsafeFile, match="not accepted"):
        check_file(bad)
    fake = tmp_path / "fake.xlsx"
    fake.write_text("not a zip")
    with pytest.raises(UnsafeFile, match="not a valid"):
        check_file(fake)
    big = tmp_path / "big.csv"
    big.write_bytes(b"x" * (11 * 1024 * 1024))
    with pytest.raises(UnsafeFile, match="larger"):
        check_file(big)


def _sap_stub(sample_ds) -> SapData:
    return sample_ds.sap


def test_price_list_layout_master(tmp_path, sample_ds):
    """'MASTER PRICE LIST' layout: supplier written once, old/new price columns, yellow pending row,
    a formula typed in the remark column and a price typed as text."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "PRICE LIST"
    ws["A1"] = "MASTER PRICE LIST"
    ws["A2"], ws["B2"] = "Item Code", "100005"
    ws.append([])
    ws.append([])
    ws.append(["Supplier", "Local/OS", "Effective", "Cur", "Per", "Old Price", "New Price", "%", "Reason (supplier)", "Date rec'd"])
    ws.append(["ANGGUN PACKAGING SDN BHD", "Local", dt.datetime(2025, 1, 1), "MYR", 1, None, 0.5914, None, None])
    ws.append([None, None, "01/07/2026", "MYR", "pc", 0.5914, "MYR 0.70", 0.18, "=HYPERLINK(\"http://x\")"])
    ws.append([None, None, "01-Jan-27", "MYR", 1, 0.70, None, None, "TBC"])
    for c in ws[8]:
        c.fill = PatternFill("solid", fgColor="FFF2CC")
    path = tmp_path / "PriceList_100005_TEST.xlsx"
    wb.save(path)
    entries, issues = read_price_list(path, sample_ds.sap, SupplierMatcher(sample_ds.sap.vendors))
    assert [e.vendor_name for e in entries] == ["ANGGUN PACKAGING SDN BHD"] * 3
    assert entries[1].price == Decimal("0.70") and entries[1].effective == dt.date(2026, 7, 1)
    assert entries[1].remark.startswith("=HYPERLINK")       # kept as text, never run
    assert entries[2].pending and entries[2].price is None
    kinds = {i.kind for i in issues}
    assert {"formula_text", "price_typed_as_text", "no_reply"} <= kinds
    assert all(e.source.file == path.name and e.source.row >= 6 for e in entries)


def test_price_list_without_per_column_takes_unit_from_sap(tmp_path, sample_ds):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Price history: Screw"])
    ws.append(["Material 100043"])
    ws.append([])
    ws.append(["Date", "Supplier", "Cur", "Price", "Why"])
    ws.append([dt.datetime(2026, 1, 1), "ANGGUN PACKAGING SDN BHD", "MYR", 17.94, "Promo price"])
    path = tmp_path / "PriceList_100043_SCREW.xlsx"
    wb.save(path)
    entries, _ = read_price_list(path, sample_ds.sap, SupplierMatcher(sample_ds.sap.vendors))
    assert entries[0].per == 1000
    assert entries[0].unit_price == Decimal("0.01794")
