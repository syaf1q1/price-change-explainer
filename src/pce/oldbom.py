"""Reader for the frozen 'Old Product Bom' costing workbooks (last year's BOM cost).

Each component spans several rows: the first row has the item, part number, quantity
and the averaged unit cost (cells merged downwards), the rows below list one supplier
each. Category header rows ('PLASTIC PARTS') and sub-total rows sit between items.
The FX Rates sheet holds the rates the costing used.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import openpyxl

from .filesafety import UnsafeFile, check_file, list_files
from .models import Issue, OldBom, OldBomLine, OldSupplierPrice
from .sap import SapData
from .suppliers import SupplierMatcher
from .util import SourceRef, clean_text, excel_date, excel_price, per_units

HEADER_NAMES = {
    "item": {"item"}, "part": {"part no", "part no.", "material"}, "desc": {"part description", "description"},
    "qty": {"qty", "quantity"}, "uom": {"uom"}, "supplier": {"supplier", "vendor"}, "origin": {"origin"},
    "currency": {"cur", "ccy", "currency"}, "price": {"price"}, "per": {"per"}, "myr": {"myr / unit", "myr/unit"},
    "unit_cost": {"unit cost (avg)", "unit cost"}, "ext": {"ext. cost", "ext cost", "extended cost"},
}


def _num(v) -> Decimal | None:
    p, _, _ = excel_price(v)
    return p


def _find_header(ws) -> tuple[int, dict[str, int]] | None:
    for r in range(1, min(ws.max_row, 20) + 1):
        cols = {}
        for c in range(1, min(ws.max_column, 25) + 1):
            t = str(ws.cell(r, c).value or "").strip().lower()
            for role, names in HEADER_NAMES.items():
                if t in names and role not in cols:
                    cols[role] = c
        if {"part", "qty", "supplier", "unit_cost"} <= cols.keys():
            return r, cols
    return None


def read_old_bom(path: Path, sap: SapData, matcher: SupplierMatcher) -> tuple[OldBom | None, list[Issue]]:
    issues: list[Issue] = []
    check_file(path)
    wb = openpyxl.load_workbook(path, data_only=False)
    ws = wb.worksheets[0]
    hdr = _find_header(ws)
    if not hdr:
        return None, [Issue("unrecognised_layout", "No costing table found", SourceRef(path.name, ws.title, 0),
                            severity="error")]
    header_row, cols = hdr
    product = desc = None
    costing_date = None
    for r in range(1, header_row):
        label = str(ws.cell(r, 1).value or "").strip().lower()
        if label == "product":
            vals = [ws.cell(r, c).value for c in range(2, 10) if ws.cell(r, c).value is not None]
            if vals:
                product = str(vals[0]).strip().lstrip("0")
                desc = str(vals[1]).strip() if len(vals) > 1 else ""
        for c in range(1, 12):
            v = ws.cell(r, c).value
            if isinstance(v, str) and v.strip().lower().startswith("costing date") and costing_date is None:
                costing_date, _ = excel_date(ws.cell(r, c + 1).value)
    m = re.search(r"_0*(\d{6,})_", path.name)
    if product is None and m:
        product = m.group(1)
    elif m and product != m.group(1):
        issues.append(Issue("product_mismatch", f"File name says product {m.group(1)}, sheet says {product}",
                            SourceRef(path.name, ws.title, 2), product=product, severity="error"))

    fx: dict[str, Decimal] = {}
    for sheet in wb.worksheets[1:]:
        if "fx" in sheet.title.lower() or "rate" in sheet.title.lower():
            for row in sheet.iter_rows(min_row=1, values_only=True):
                if row and isinstance(row[0], str) and len(row[0].strip()) == 3 and row[0].strip().isupper():
                    rate = _num(row[1]) if len(row) > 1 else None
                    if rate is not None:
                        fx[row[0].strip()] = rate

    lines: list[OldBomLine] = []
    current: OldBomLine | None = None
    category = ""
    totals: dict[str, tuple[Decimal | None, SourceRef]] = {}
    get = lambda r, role: ws.cell(r, cols[role]).value if role in cols else None  # noqa: E731
    for r in range(header_row + 1, ws.max_row + 1):
        a = ws.cell(r, 1).value
        part = get(r, "part")
        sup = clean_text(get(r, "supplier"))
        src = SourceRef(path.name, ws.title, r)
        label = str(a or "").strip()
        if label and part is None and sup is None:
            low = label.lower()
            value = _num(get(r, "ext"))
            if low.startswith("total material"):
                totals["material"] = (value, src)
            elif low.startswith("assembly labour"):
                totals["labour"] = (value, src)
            elif low.startswith("factory overhead"):
                totals["overhead"] = (value, src)
            elif low.startswith("total product"):
                totals["total"] = (value, src)
            elif not low.startswith("sub-total") and label.isupper():
                category = label.title()
            current = None if low.startswith(("sub-total", "total")) else current
            continue
        if part is not None:
            qty = _num(get(r, "qty"))
            unit = _num(get(r, "unit_cost"))
            ext = _num(get(r, "ext"))
            if qty is None or unit is None:
                issues.append(Issue("unreadable_line", "Old BOM line without quantity or unit cost", src,
                                    product=product, severity="error"))
            current = OldBomLine(item_no=str(a or "").strip(), part_no=str(part).strip().lstrip("0"),
                                 description=clean_text(get(r, "desc")) or "", qty=qty or Decimal(0),
                                 uom=clean_text(get(r, "uom")) or "", category=category,
                                 unit_cost=unit or Decimal(0), ext_cost=ext or Decimal(0), suppliers=[], source=src)
            lines.append(current)
        if sup and current is not None:
            price = _num(get(r, "price"))
            per, _ = per_units(get(r, "per"))
            myr = _num(get(r, "myr"))
            cur = (clean_text(get(r, "currency")) or "").upper()
            vendor = matcher.match(sup)
            if vendor is None:
                issues.append(Issue("unknown_supplier", f"Old BOM supplier '{sup}' is not in the SAP vendor master",
                                    src, product=product, material=current.part_no))
            if price is None or myr is None:
                issues.append(Issue("unreadable_line", "Supplier row without price", src, product=product,
                                    material=current.part_no))
                continue
            current.suppliers.append(OldSupplierPrice(sup, vendor, matcher.name(vendor, sup),
                                                      clean_text(get(r, "origin")), cur, price, per or 1, myr, src))
    bom = OldBom(product=product or "?", description=desc or "", costing_date=costing_date, fx=fx, lines=lines,
                 total_material=totals.get("material", (None, None))[0],
                 labour=totals.get("labour", (None, None))[0], overhead=totals.get("overhead", (None, None))[0],
                 total_cost=totals.get("total", (None, None))[0], file=path.name,
                 total_source=totals.get("material", (None, None))[1])
    _check(bom, issues)
    return bom, issues


def _check(bom: OldBom, issues: list[Issue]) -> None:
    """Recompute the frozen sheet's own arithmetic and flag any line that does not add up."""
    for line in bom.lines:
        if line.suppliers:
            avg = sum((s.myr_per_unit for s in line.suppliers), Decimal(0)) / len(line.suppliers)
            if abs(avg - line.unit_cost) > Decimal("0.0001"):
                issues.append(Issue("old_bom_arithmetic",
                                    f"Unit cost {line.unit_cost} is not the average of its supplier prices ({avg:.5f})",
                                    line.source, product=bom.product, material=line.part_no))
        for s in line.suppliers:
            rate = Decimal(1) if s.currency == "MYR" else bom.fx.get(s.currency)
            if rate is not None and abs(s.price / s.per * rate - s.myr_per_unit) > Decimal("0.0001"):
                issues.append(Issue("old_bom_arithmetic",
                                    f"{s.vendor_name}: {s.price} {s.currency} per {s.per} at {rate} is not "
                                    f"{s.myr_per_unit} MYR/unit", s.source, product=bom.product,
                                    material=line.part_no))
    if bom.total_material is not None:
        total = sum((l.ext_cost for l in bom.lines), Decimal(0))
        if abs(total - bom.total_material) > Decimal("0.001") * max(1, len(bom.lines)):
            issues.append(Issue("old_bom_arithmetic",
                                f"Lines add up to {total} but the sheet total is {bom.total_material}",
                                bom.total_source, product=bom.product))


def load_old_boms(folder: Path, sap: SapData) -> tuple[dict[str, OldBom], list[Issue]]:
    matcher = SupplierMatcher(sap.vendors)
    out: dict[str, OldBom] = {}
    issues: list[Issue] = []
    for path in list_files(Path(folder), "*.xlsx"):
        try:
            bom, iss = read_old_bom(path, sap, matcher)
        except UnsafeFile as exc:
            issues.append(Issue("file_rejected", str(exc), SourceRef(path.name, "-", 0), severity="error"))
            continue
        except Exception as exc:  # noqa: BLE001
            issues.append(Issue("file_unreadable", f"{path.name}: {type(exc).__name__}", SourceRef(path.name, "-", 0),
                                severity="error"))
            continue
        issues.extend(iss)
        if bom:
            if bom.product in out:
                issues.append(Issue("duplicate_old_bom", f"Two old BOM files for product {bom.product}: "
                                    f"{out[bom.product].file} and {bom.file}; the later one is used",
                                    SourceRef(path.name, "-", 0), product=bom.product))
            out[bom.product] = bom
    return out, issues
