"""Clean data records produced by the readers. Every record keeps its SourceRef."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from .util import SourceRef


@dataclass
class Issue:
    """A data-quality flag shown to the user instead of being hidden."""

    kind: str            # e.g. unknown_supplier, price_conflict, unreadable_date
    message: str
    source: SourceRef | None = None
    material: str | None = None
    product: str | None = None
    severity: str = "warning"   # info | warning | error

    def as_dict(self) -> dict:
        return {"kind": self.kind, "severity": self.severity, "message": self.message,
                "material": self.material, "product": self.product,
                "source": self.source.as_dict() if self.source else None}


@dataclass
class Material:
    matnr: str
    description: str
    mtype: str
    group: str
    uom: str
    source: SourceRef


@dataclass
class Vendor:
    lifnr: str
    name: str
    country: str
    city: str
    currency: str
    source: SourceRef


@dataclass
class FxRate:
    currency: str
    valid_from: dt.date
    rate: Decimal            # MYR per 1 unit of currency
    source: SourceRef


@dataclass
class BomLine:
    product: str
    product_desc: str
    item_no: str
    component: str
    component_desc: str
    qty: Decimal
    uom: str
    valid_from: dt.date | None
    source: SourceRef


@dataclass
class CostedLine:
    product: str
    product_desc: str
    item_no: str
    component: str
    component_desc: str
    qty: Decimal
    uom: str
    unit_cost: Decimal
    value: Decimal
    currency: str
    source: SourceRef


@dataclass
class CostedBom:
    product: str
    description: str
    costing_date: dt.date | None
    lines: list[CostedLine] = field(default_factory=list)
    reported_total: Decimal | None = None
    total_source: SourceRef | None = None


@dataclass
class PriceCondition:
    vendor: str
    vendor_name: str
    material: str
    net_price: Decimal
    currency: str
    per: int
    uom: str
    valid_from: dt.date
    valid_to: dt.date
    change_pct: Decimal | None
    source: SourceRef


@dataclass
class PriceEntry:
    """One row of a supplier price list (the item manager's Excel file)."""

    material: str
    supplier_raw: str
    vendor: str | None            # SAP vendor number if matched
    vendor_name: str              # canonical name (SAP name if matched)
    currency: str | None
    price: Decimal | None         # price per `per` units, in `currency`
    per: int
    effective: dt.date | None
    remark: str | None            # original words, whitespace-normalised, never rewritten
    previous_price: Decimal | None
    received: dt.date | None
    pending: bool                 # yellow row: no reply yet from supplier
    source: SourceRef
    notes: list[str] = field(default_factory=list)

    @property
    def unit_price(self) -> Decimal | None:
        if self.price is None:
            return None
        return self.price / Decimal(self.per or 1)


@dataclass
class OldSupplierPrice:
    supplier_raw: str
    vendor: str | None
    vendor_name: str
    origin: str | None
    currency: str
    price: Decimal
    per: int
    myr_per_unit: Decimal
    source: SourceRef


@dataclass
class OldBomLine:
    item_no: str
    part_no: str
    description: str
    qty: Decimal
    uom: str
    category: str
    unit_cost: Decimal
    ext_cost: Decimal
    suppliers: list[OldSupplierPrice]
    source: SourceRef


@dataclass
class OldBom:
    product: str
    description: str
    costing_date: dt.date | None
    fx: dict[str, Decimal]
    lines: list[OldBomLine]
    total_material: Decimal | None
    labour: Decimal | None
    overhead: Decimal | None
    total_cost: Decimal | None
    file: str
    total_source: SourceRef | None = None
