"""SAP's costing rule, reproduced in code (never by the AI).

Worked out from CS03 and the exports, and confirmed by the note on the old costing sheets:
  unit cost of a component = simple average, over every supplier with a price condition
  valid on the costing date, of (net price / price unit) x MYR exchange rate valid on that
  date (SE16_TCURR, latest rate with valid-from <= costing date).

The SAP price-condition export shows prices rounded to 2 decimals, while SAP costs with
the full price. The full price is in the item manager's Excel price list, so for each SAP
condition the matching Excel row is used when the two agree to 2 decimals. When they do
not agree, SAP's own price is used (that is what SAP costed with) and the conflict is flagged.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from .dataset import Dataset
from .models import Issue, PriceCondition, PriceEntry
from .util import SourceRef

TWO = Decimal("0.01")


@dataclass
class SupplierPrice:
    vendor: str | None
    vendor_name: str
    currency: str
    price: Decimal               # per `per` units
    per: int
    fx: Decimal
    fx_source: SourceRef | None
    entry: PriceEntry | None      # Excel row used (full precision + remark)
    condition: PriceCondition | None
    conflict: str | None = None   # Excel and SAP disagree

    @property
    def unit_myr(self) -> Decimal:
        return self.price / Decimal(self.per) * self.fx

    @property
    def unit_price(self) -> Decimal:
        return self.price / Decimal(self.per)


@dataclass
class ComponentCost:
    material: str
    on: dt.date
    suppliers: list[SupplierPrice] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def unit_cost(self) -> Decimal | None:
        if not self.suppliers:
            return None
        return sum((s.unit_myr for s in self.suppliers), Decimal(0)) / len(self.suppliers)


def latest_entries(ds: Dataset, material: str, on: dt.date, after: dt.date | None = None) -> dict[str, PriceEntry]:
    """Latest priced Excel entry per supplier with effective date <= on (and > after if given)."""
    out: dict[str, PriceEntry] = {}
    for e in ds.prices.get(material, []):
        if e.effective is None or e.price is None or e.effective > on:
            continue
        if after is not None and e.effective <= after:
            continue
        cur = out.get(e.vendor_name)
        if cur is None or e.effective > cur.effective or (e.effective == cur.effective and e.source.row < cur.source.row):
            out[e.vendor_name] = e
    return out


def component_cost(ds: Dataset, material: str, on: dt.date) -> ComponentCost:
    cc = ComponentCost(material, on)
    excel = latest_entries(ds, material, on)
    conds = [c for c in ds.sap.conditions if c.material == material and c.valid_from <= on <= c.valid_to]
    used_names = set()
    for c in conds:
        vname = ds.sap.vendors[c.vendor].name if c.vendor in ds.sap.vendors else c.vendor_name
        e = excel.get(vname)
        used_names.add(vname)
        rate, fxr = ds.sap.fx_rate(c.currency, on)
        if rate is None:
            cc.issues.append(Issue("missing_fx", f"No {c.currency} exchange rate valid on {on}", c.source,
                                   material=material, severity="error"))
            continue
        conflict = None
        price, per, cur = c.net_price, c.per, c.currency
        if e is not None and e.currency == c.currency and e.per == c.per and \
                e.price.quantize(TWO) == c.net_price.quantize(TWO):
            price = e.price
        elif e is not None:
            conflict = (f"Excel price list says {e.price} {e.currency} per {e.per} from {e.effective} "
                        f"({e.source.label()}) but SAP has {c.net_price} {c.currency} per {c.per} valid "
                        f"{c.valid_from:%d.%m.%Y} ({c.source.label()}); SAP's price is used")
            cc.issues.append(Issue("excel_sap_conflict", conflict, e.source, material=material, severity="error"))
        else:
            conflict = (f"SAP has a price for {vname} ({c.source.label()}) but the Excel price list has no "
                        f"matching row; no remark can be found")
            cc.issues.append(Issue("missing_in_excel", conflict, c.source, material=material))
        cc.suppliers.append(SupplierPrice(c.vendor, vname, cur, price, per, rate, fxr.source if fxr else None,
                                          e, c, conflict))
    for name, e in excel.items():
        if name not in used_names:
            why = "not in the SAP vendor master" if e.vendor is None else "no SAP price condition valid then"
            cc.issues.append(Issue("excel_only_price",
                                   f"{name} has a price in the Excel list ({e.source.label()}) but is not costed by "
                                   f"SAP ({why})", e.source, material=material, severity="info"))
    return cc
