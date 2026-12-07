"""Readers for the SAP list exports (semicolon reports with page headers) and SE16 dumps.

The reports repeat their title block and column header on every page, use German number
format ('1.000' = one thousand, '0,52' = 0.52, '3,45-' = minus 3.45), zero-pad material
and vendor numbers and pad descriptions with spaces. Subtotal lines start with '*'.
Columns are found by header name, so a re-ordered export still reads correctly.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .filesafety import read_text
from .models import (BomLine, CostedBom, CostedLine, FxRate, Issue, Material, PriceCondition,
                     Vendor)
from .util import SourceRef, inverted_date, sap_date, sap_number

BOM_FILE = "SAP_EXPORT_BOM.csv"
COSTED_FILE = "SAP_EXPORT_COSTED_BOM.csv"
CONDITIONS_FILE = "SAP_EXPORT_PRICE_CONDITIONS.csv"
MARA_FILE = "SE16_MARA.txt"
LFA1_FILE = "SE16_LFA1.txt"
TCURR_FILE = "SE16_TCURR.txt"
REQUIRED_FILES = [BOM_FILE, COSTED_FILE, CONDITIONS_FILE, MARA_FILE, LFA1_FILE, TCURR_FILE]


def strip_zeros(code: str) -> str:
    code = (code or "").strip()
    return code.lstrip("0") or code


@dataclass
class SapData:
    materials: dict[str, Material] = field(default_factory=dict)
    vendors: dict[str, Vendor] = field(default_factory=dict)
    fx: list[FxRate] = field(default_factory=list)
    bom: dict[str, list[BomLine]] = field(default_factory=dict)
    costed: dict[str, CostedBom] = field(default_factory=dict)
    conditions: list[PriceCondition] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    costing_date: dt.date | None = None

    def fx_rate(self, currency: str, on: dt.date) -> tuple[Decimal | None, FxRate | None]:
        """MYR per unit of `currency` valid on `on` (latest rate with valid_from <= on)."""
        if currency == "MYR":
            return Decimal(1), None
        best = None
        for r in self.fx:
            if r.currency == currency and r.valid_from <= on and (best is None or r.valid_from > best.valid_from):
                best = r
        return (best.rate, best) if best else (None, None)


def _report_rows(path: Path, header_first: str):
    """Yield (line_no, dict) for data rows of a paged SAP list report."""
    lines = read_text(path)
    header: list[str] | None = None
    for no, line in enumerate(lines, start=1):
        cells = [c.strip() for c in line.split(";")]
        if not line.strip() or all(not c for c in cells):
            continue
        if cells[0] == header_first:
            header = [c.lower() for c in cells]
            continue
        if header is None or set(cells[0]) <= {"-"} or cells[0].startswith("*"):
            continue
        if not cells[0][:1].isdigit():
            continue  # repeated title lines: 'Plant: 1000 ...', 'Run date ...'
        yield no, dict(zip(header, cells)), cells


def _meta_date(path: Path, label: str) -> dt.date | None:
    for line in read_text(path)[:6]:
        m = re.search(label + r"\s*:?\s*(\d{2}\.\d{2}\.\d{4})", line)
        if m:
            return sap_date(m.group(1))
    return None


def read_materials(folder: Path, data: SapData) -> None:
    path = folder / MARA_FILE
    rows = _se16_rows(path)
    for no, rec in rows:
        m = strip_zeros(rec.get("MATNR", ""))
        if not m:
            continue
        data.materials[m] = Material(m, rec.get("MAKTX", ""), rec.get("MTART", ""), rec.get("MATKL", ""),
                                     rec.get("MEINS", ""), SourceRef(path.name, "SE16", no))


def read_vendors(folder: Path, data: SapData) -> None:
    path = folder / LFA1_FILE
    for no, rec in _se16_rows(path):
        v = strip_zeros(rec.get("LIFNR", ""))
        if not v:
            continue
        data.vendors[v] = Vendor(v, rec.get("NAME1", ""), rec.get("LAND1", ""), rec.get("ORT01", ""),
                                 rec.get("WAERS", ""), SourceRef(path.name, "SE16", no))


def read_fx(folder: Path, data: SapData) -> None:
    path = folder / TCURR_FILE
    for no, rec in _se16_rows(path):
        if rec.get("TCURR") != "MYR":
            continue
        valid = inverted_date(rec.get("GDATU", ""))
        try:
            rate = Decimal(rec.get("UKURS", "").replace(",", "."))
            ffact = Decimal(rec.get("FFACT") or 1)
            tfact = Decimal(rec.get("TFACT") or 1)
        except Exception:  # noqa: BLE001 - reported, not raised
            valid = None
        if valid is None:
            data.issues.append(Issue("unreadable_fx", f"Exchange-rate line {no} could not be read",
                                     SourceRef(path.name, "SE16", no)))
            continue
        data.fx.append(FxRate(rec["FCURR"], valid, rate * tfact / ffact, SourceRef(path.name, "SE16", no)))


def _se16_rows(path: Path):
    lines = read_text(path)
    header = None
    for no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("\t")]
        if header is None:
            if len(parts) > 2 and all(p.isupper() or p.isdigit() for p in parts if p):
                header = parts
            continue
        if len(parts) < len(header):
            continue
        yield no, dict(zip(header, parts))


def read_bom(folder: Path, data: SapData) -> None:
    path = folder / BOM_FILE
    for no, rec, _ in _report_rows(path, "Product"):
        prod = strip_zeros(rec.get("product", ""))
        line = BomLine(prod, rec.get("product description", ""), rec.get("item", ""),
                       strip_zeros(rec.get("component", "")), rec.get("component description", ""),
                       sap_number(rec.get("qty", "")) or Decimal(0), rec.get("uom", ""),
                       sap_date(rec.get("valid from", "")), SourceRef(path.name, "csv", no))
        data.bom.setdefault(prod, []).append(line)


def read_costed(folder: Path, data: SapData) -> None:
    path = folder / COSTED_FILE
    data.costing_date = _meta_date(path, "Costing date")
    for no, rec, _ in _report_rows(path, "Product"):
        prod = strip_zeros(rec.get("product", ""))
        bom = data.costed.setdefault(prod, CostedBom(prod, rec.get("product description", ""), data.costing_date))
        bom.lines.append(CostedLine(prod, rec.get("product description", ""), rec.get("item", ""),
                                    strip_zeros(rec.get("component", "")), rec.get("component description", ""),
                                    sap_number(rec.get("qty", "")) or Decimal(0), rec.get("uom", ""),
                                    sap_number(rec.get("unit cost", "")) or Decimal(0),
                                    sap_number(rec.get("value", "")) or Decimal(0), rec.get("crcy", ""),
                                    SourceRef(path.name, "csv", no)))
    # reported subtotals: '*;;;;Material cost 000000000000200001:;;;;61,6005;MYR'
    for no, line in enumerate(read_text(path), start=1):
        m = re.search(r"Material cost\s+0*(\d+):", line)
        if m and line.startswith("*"):
            prod = m.group(1)
            cells = [c.strip() for c in line.split(";")]
            nums = [sap_number(c) for c in cells[5:] if sap_number(c) is not None]
            if prod in data.costed and nums:
                data.costed[prod].reported_total = nums[-1]
                data.costed[prod].total_source = SourceRef(path.name, "csv", no)


def read_conditions(folder: Path, data: SapData) -> None:
    path = folder / CONDITIONS_FILE
    for no, rec, _ in _report_rows(path, "Vendor"):
        price = sap_number(rec.get("net price", ""))
        vf, vt = sap_date(rec.get("valid from", "")), sap_date(rec.get("valid to", ""))
        if price is None or vf is None:
            data.issues.append(Issue("unreadable_condition", f"Price condition line {no} could not be read",
                                     SourceRef(path.name, "csv", no)))
            continue
        data.conditions.append(PriceCondition(
            strip_zeros(rec.get("vendor", "")), rec.get("vendor name", ""), strip_zeros(rec.get("material", "")),
            price, rec.get("crcy", ""), int(sap_number(rec.get("per", "1")) or 1), rec.get("uom", ""),
            vf, vt or dt.date.max, sap_number(rec.get("chg %", "")), SourceRef(path.name, "csv", no)))


def load_sap(folder: Path) -> SapData:
    folder = Path(folder)
    missing = [f for f in REQUIRED_FILES if not (folder / f).exists()]
    if missing:
        raise FileNotFoundError("SAP export folder is missing: " + ", ".join(missing))
    data = SapData()
    read_materials(folder, data)
    read_vendors(folder, data)
    read_fx(folder, data)
    read_bom(folder, data)
    read_costed(folder, data)
    read_conditions(folder, data)
    _cross_check(data)
    return data


def _cross_check(data: SapData) -> None:
    """Flag BOM vs costed-BOM differences and unknown materials instead of hiding them."""
    for prod, lines in data.bom.items():
        costed = {(l.item_no, l.component) for l in data.costed.get(prod, CostedBom(prod, "", None)).lines}
        plain = {(l.item_no, l.component) for l in lines}
        for item, comp in sorted(plain ^ costed):
            data.issues.append(Issue("bom_mismatch",
                                     f"Item {item} component {comp} is in only one of the BOM and costed BOM exports",
                                     product=prod, material=comp))
    for prod, bom in data.costed.items():
        total = sum((l.value for l in bom.lines), Decimal(0))
        if bom.reported_total is not None and abs(total - bom.reported_total) > Decimal("0.0005") * max(1, len(bom.lines)):
            data.issues.append(Issue("total_mismatch",
                                     f"Costed BOM lines add up to {total} but the report total is {bom.reported_total}",
                                     bom.total_source, product=prod))
        for l in bom.lines:
            if l.component not in data.materials:
                data.issues.append(Issue("unknown_material", f"Component {l.component} is not in the material master",
                                         l.source, material=l.component, product=prod))
