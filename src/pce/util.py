"""Small parsing helpers shared by the readers.

All money values are kept as Decimal so that cleaning never introduces float noise.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

CURRENCIES = {"MYR", "USD", "EUR", "CNY", "SGD", "JPY", "THB", "TWD", "KRW", "VND", "GBP"}


@dataclass(frozen=True)
class SourceRef:
    """Where a value came from: file name, sheet (or 'csv'/'txt') and 1-based row/line."""

    file: str
    sheet: str
    row: int

    def label(self) -> str:
        return f"{self.file} / {self.sheet} / row {self.row}"

    def as_dict(self) -> dict:
        return {"file": self.file, "sheet": self.sheet, "row": self.row}


def sap_number(text: str) -> Decimal | None:
    """Parse an SAP list number: '1.000' = 1000, '0,52' = 0.52, '3,45-' = -3.45."""
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    negative = s.endswith("-")
    s = s.rstrip("-").replace(".", "").replace(",", ".")
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if negative else value


def sap_date(text: str) -> dt.date | None:
    """Parse 'dd.mm.yyyy'. 31.12.9999 (open end) is returned as date.max."""
    s = (text or "").strip()
    if not s:
        return None
    try:
        d, m, y = (int(p) for p in s.split("."))
    except ValueError:
        return None
    if y >= 9999:
        return dt.date.max
    return dt.date(y, m, d)


def inverted_date(gdatu: str) -> dt.date | None:
    """SAP TCURR stores dates inverted: 99999999 - yyyymmdd."""
    try:
        real = 99999999 - int(str(gdatu).strip())
        return dt.datetime.strptime(str(real), "%Y%m%d").date()
    except ValueError:
        return None


def excel_date(value) -> tuple[dt.date | None, str | None]:
    """Parse the mixed date styles found in the price lists.

    Returns (date, problem). Handles real Excel dates, 'dd/mm/yyyy' and 'dd-Mon-yy'.
    """
    if value is None or value == "":
        return None, None
    if isinstance(value, dt.datetime):
        return value.date(), None
    if isinstance(value, dt.date):
        return value, None
    s = str(value).strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        y = y + 2000 if y < 100 else y
        try:
            return dt.date(y, mo, d), None
        except ValueError:
            return None, f"invalid date '{s}'"
    m = re.fullmatch(r"(\d{1,2})[- ]([A-Za-z]{3})[- ](\d{2,4})", s)
    if m:
        d, mon, y = int(m.group(1)), m.group(2).lower(), int(m.group(3))
        y = y + 2000 if y < 100 else y
        if mon in MONTHS:
            return dt.date(y, MONTHS[mon], d), None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return dt.date(*(int(x) for x in m.groups())), None
    return None, f"unreadable date '{s}'"


def excel_price(value) -> tuple[Decimal | None, str | None, str | None]:
    """Parse a price cell. Returns (price, currency_in_cell, problem).

    Handles plain numbers and text such as 'CNY 3.74'. A formula (text starting with
    '=') is never evaluated: it is reported as a problem.
    """
    if value is None or value == "":
        return None, None, None
    if isinstance(value, bool):
        return None, None, f"unexpected value '{value}'"
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value)), None, None
    s = str(value).strip()
    if s.startswith("="):
        return None, None, f"formula not evaluated '{s[:40]}'"
    m = re.fullmatch(r"([A-Za-z]{3})?\s*([0-9]+(?:[.,][0-9]+)?)\s*([A-Za-z]{3})?", s)
    if m:
        cur = (m.group(1) or m.group(3) or "").upper() or None
        num = m.group(2).replace(",", ".")
        return Decimal(num), cur, None
    return None, None, f"unreadable price '{s[:40]}'"


def per_units(value) -> tuple[int | None, str | None]:
    """Price unit: 1, 100 or 1000. 'pc' means 1."""
    if value is None or value == "":
        return None, None
    if isinstance(value, (int, float)):
        return int(value), None
    s = str(value).strip().lower()
    if s in {"pc", "pcs", "ea", "1 ea"}:
        return 1, None
    s = s.replace(",", "").replace(".", "")
    if s.isdigit():
        return int(s), None
    return None, f"unreadable price unit '{value}'"


def clean_text(value) -> str | None:
    if value is None:
        return None
    s = re.sub(r"\s+", " ", str(value)).strip()
    return s or None


def safe_cell_text(value) -> str:
    """Neutralise spreadsheet formula injection when writing CSV for Excel users."""
    s = "" if value is None else str(value)
    if s and s[0] in "=+-@\t\r":
        return "'" + s
    return s


def q(value: Decimal | None, places: str = "0.0001") -> Decimal | None:
    return None if value is None else value.quantize(Decimal(places))
