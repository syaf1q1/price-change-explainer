"""Reader for the item manager's Excel price lists (one workbook per item).

The workbooks come in several hand-made layouts (different sheet names, header rows,
column names, year separator rows, supplier written once then left blank, prices typed
as text such as 'CNY 3.74', dates as real dates or as '01/10/2025' / '01-Oct-25', yellow
rows for "no reply yet"). Columns are located by header text, not by position, so a new
layout with familiar column names still reads. Nothing is edited: the original remark
words are kept exactly and every entry records file, sheet and row.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import openpyxl

from .filesafety import UnsafeFile, check_file, list_files
from .models import Issue, PriceEntry
from .sap import SapData
from .suppliers import SupplierMatcher
from .util import CURRENCIES, SourceRef, clean_text, excel_date, excel_price, per_units

ROLES = {
    "date": {"date", "eff. date", "eff date", "effective", "effective date", "valid from"},
    "supplier": {"supplier", "supplier name", "vendor", "vendor name"},
    "currency": {"cur", "ccy", "curr", "currency", "crcy"},
    "per": {"per", "uom qty", "price unit", "per qty"},
    "price": {"price", "unit price", "new price", "after", "net price"},
    "previous": {"old price", "before", "previous price"},
    "remark": {"why", "supplier remarks", "reason (supplier)", "remarks", "reason", "remark"},
    "received": {"recv", "date rec'd", "received", "date received"},
    "change": {"%", "chg %", "chg", "change"},
    "origin": {"local/os", "origin"},
}
PENDING_FILLS = {"FFFFF2CC", "00FFF2CC", "FFFFFF00", "00FFFF00", "FFFFEB9C", "00FFEB9C"}
MATNR_IN_NAME = re.compile(r"PriceList_0*(\d+)_", re.I)


def _role(text) -> str | None:
    t = str(text or "").strip().lower()
    for role, names in ROLES.items():
        if t in names:
            return role
    return None


def _find_header(ws) -> tuple[int, dict[str, int]] | None:
    for r in range(1, min(ws.max_row, 15) + 1):
        cols: dict[str, int] = {}
        for c in range(1, min(ws.max_column, 20) + 1):
            role = _role(ws.cell(r, c).value)
            if role and role not in cols:
                cols[role] = c
        if {"supplier", "price"} <= cols.keys() and ("date" in cols):
            return r, cols
    return None


def _material_from_sheet(ws, header_row: int) -> str | None:
    for r in range(1, header_row):
        for c in range(1, min(ws.max_column, 12) + 1):
            v = ws.cell(r, c).value
            if v is None:
                continue
            s = str(v).strip()
            m = re.match(r"^(?:Material\s+)?(\d{6,18})\b", s)
            if m:
                return m.group(1).lstrip("0")
    return None


def _is_pending(row_cells) -> bool:
    for cell in row_cells:
        fill = cell.fill
        if fill is not None and fill.fill_type == "solid":
            rgb = str(fill.fgColor.rgb or "").upper()
            if rgb in PENDING_FILLS:
                return True
    return False


def read_price_list(path: Path, sap: SapData, matcher: SupplierMatcher) -> tuple[list[PriceEntry], list[Issue]]:
    issues: list[Issue] = []
    entries: list[PriceEntry] = []
    check_file(path)
    wb = openpyxl.load_workbook(path, data_only=False, read_only=False)
    m = MATNR_IN_NAME.search(path.name)
    material = m.group(1) if m else None
    found_sheet = False
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            issues.append(Issue("hidden_sheet", f"Hidden sheet '{ws.title}' was not read",
                                SourceRef(path.name, ws.title, 1), material=material, severity="info"))
            continue
        hdr = _find_header(ws)
        if not hdr:
            continue
        found_sheet = True
        header_row, cols = hdr
        sheet_mat = _material_from_sheet(ws, header_row)
        if material is None:
            material = sheet_mat
        elif sheet_mat and sheet_mat != material:
            issues.append(Issue("material_mismatch",
                                f"File name says material {material} but the sheet says {sheet_mat}",
                                SourceRef(path.name, ws.title, 1), material=material, severity="error"))
        if material and material not in sap.materials:
            issues.append(Issue("unknown_material", f"Material {material} is not in the SAP material master",
                                SourceRef(path.name, ws.title, 1), material=material))
        last_supplier = None
        for r in range(header_row + 1, ws.max_row + 1):
            get = lambda role: ws.cell(r, cols[role]).value if role in cols else None  # noqa: E731
            src = SourceRef(path.name, ws.title, r)
            raw_sup = clean_text(get("supplier"))
            date_v, price_v, cur_v = get("date"), get("price"), clean_text(get("currency"))
            if isinstance(date_v, str) and date_v.strip().startswith("---"):
                continue  # year separator '--- 2025 ---'
            if raw_sup is None and date_v is None and price_v is None and cur_v is None:
                continue
            if raw_sup is None:
                raw_sup = last_supplier  # supplier written once, rows below left blank
            last_supplier = raw_sup
            if raw_sup is None:
                issues.append(Issue("no_supplier", "Row has a price but no supplier", src, material=material))
                continue
            row_cells = list(ws[r])
            pending = _is_pending(row_cells)
            notes: list[str] = []
            eff, prob = excel_date(date_v)
            if prob:
                issues.append(Issue("unreadable_date", prob, src, material=material))
            price, cur_in_cell, prob = excel_price(price_v)
            if prob:
                issues.append(Issue("unreadable_price", prob, src, material=material, severity="error"))
            prev, _, _ = excel_price(get("previous"))
            currency = (cur_v or cur_in_cell or "").upper() or None
            if cur_in_cell and cur_v and cur_in_cell != cur_v.upper():
                issues.append(Issue("currency_conflict",
                                    f"Price typed as '{price_v}' but the currency column says {cur_v}", src,
                                    material=material, severity="error"))
            if cur_in_cell:
                notes.append(f"price was typed as text '{price_v}'")
                issues.append(Issue("price_typed_as_text", f"Price typed as text '{price_v}'; read as {price}",
                                    src, material=material, severity="info"))
            if currency and currency not in CURRENCIES:
                issues.append(Issue("unknown_currency", f"Unknown currency '{currency}'", src, material=material))
            vendor = matcher.match(raw_sup)
            if vendor is None:
                issues.append(Issue("unknown_supplier",
                                    f"Supplier '{raw_sup}' is not in the SAP vendor master (new or misspelt vendor)",
                                    src, material=material))
            elif currency and sap.vendors[vendor].currency and currency != sap.vendors[vendor].currency \
                    and sap.vendors[vendor].country != "MY":
                notes.append(f"quoted in {currency}; SAP vendor currency is {sap.vendors[vendor].currency}")
            per, prob = per_units(get("per"))
            if prob:
                issues.append(Issue("unreadable_per", prob, src, material=material))
            if per is None:
                per = _sap_per(sap, vendor, material)
                if per != 1:
                    notes.append(f"price unit {per} taken from the SAP info record (no 'per' column)")
            remark_raw = get("remark")
            remark = clean_text(remark_raw)
            if isinstance(remark_raw, str) and remark_raw.strip().startswith("="):
                issues.append(Issue("formula_text", "Remark cell holds a formula; shown as text, not run", src,
                                    material=material))
            if price is None and not pending:
                pending = True
                notes.append("no price recorded")
            if pending:
                issues.append(Issue("no_reply", f"{raw_sup}: no price yet (yellow row or empty price"
                                    + (f", remark '{remark}'" if remark else "") + ")", src, material=material,
                                    severity="info"))
            received, _ = excel_date(get("received"))
            entries.append(PriceEntry(
                material=material or "?", supplier_raw=raw_sup, vendor=vendor,
                vendor_name=matcher.name(vendor, raw_sup), currency=currency, price=price, per=per or 1,
                effective=eff, remark=remark, previous_price=prev, received=received, pending=pending,
                source=src, notes=notes))
    if not found_sheet:
        issues.append(Issue("unrecognised_layout", "No sheet with Date / Supplier / Price columns was found",
                            SourceRef(path.name, "-", 0), material=material, severity="error"))
    _check_previous(entries, issues)
    return entries, issues


def _sap_per(sap: SapData, vendor: str | None, material: str | None) -> int:
    pers = [c.per for c in sap.conditions if c.material == material and (vendor is None or c.vendor == vendor)]
    if not pers:
        pers = [c.per for c in sap.conditions if c.material == material]
    return max(set(pers), key=pers.count) if pers else 1


def _check_previous(entries: list[PriceEntry], issues: list[Issue]) -> None:
    """Where a sheet has an 'old price'/'before' column, it must equal the supplier's previous price."""
    by_sup: dict[str, list[PriceEntry]] = {}
    for e in entries:
        by_sup.setdefault(e.vendor_name, []).append(e)
    for rows in by_sup.values():
        rows = sorted([e for e in rows if e.effective], key=lambda e: e.effective)
        for before, after in zip(rows, rows[1:]):
            if after.previous_price is not None and before.price is not None \
                    and abs(after.previous_price - before.price) > Decimal("0.00005"):
                issues.append(Issue("previous_price_conflict",
                                    f"{after.vendor_name}: 'old price' {after.previous_price} does not match the "
                                    f"previous entry {before.price} ({before.source.label()})",
                                    after.source, material=after.material))


def load_price_lists(folder: Path, sap: SapData) -> tuple[dict[str, list[PriceEntry]], list[Issue]]:
    matcher = SupplierMatcher(sap.vendors)
    by_material: dict[str, list[PriceEntry]] = {}
    issues: list[Issue] = []
    for path in list_files(Path(folder), "*.xlsx"):
        try:
            entries, iss = read_price_list(path, sap, matcher)
        except UnsafeFile as exc:
            issues.append(Issue("file_rejected", str(exc), SourceRef(path.name, "-", 0), severity="error"))
            continue
        except Exception as exc:  # noqa: BLE001 - a broken workbook must not stop the run
            issues.append(Issue("file_unreadable", f"{path.name}: {type(exc).__name__}",
                                SourceRef(path.name, "-", 0), severity="error"))
            continue
        issues.extend(iss)
        for e in entries:
            by_material.setdefault(e.material, []).append(e)
    for mat, rows in by_material.items():
        _check_duplicates(rows, issues)
    return by_material, issues


def _check_duplicates(rows: list[PriceEntry], issues: list[Issue]) -> None:
    seen: dict[tuple, PriceEntry] = {}
    for e in rows:
        key = (e.vendor_name, e.effective)
        if e.effective is None:
            continue
        if key in seen:
            other = seen[key]
            if other.price != e.price:
                issues.append(Issue("duplicate_conflict",
                                    f"{e.vendor_name} has two prices for {e.effective}: {other.price} "
                                    f"({other.source.label()}) and {e.price}", e.source, material=e.material,
                                    severity="error"))
        else:
            seen[key] = e
