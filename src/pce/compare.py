"""Compare this year's costed BOM (SAP) with last year's frozen BOM and attribute every
ringgit of change to an item, then to a supplier price change, an exchange-rate change,
a change in the supplier list, or a quantity change. All arithmetic is here, in code.

Contributions add up exactly to the product's change (any residual is reported as
'unexplained' rather than hidden).
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from .costing import SupplierPrice, component_cost, latest_entries
from .dataset import Dataset
from .models import Issue, OldBomLine, OldSupplierPrice, PriceEntry
from .remarks import read_remark, movement

ZERO = Decimal(0)
D4 = Decimal("0.0001")


def _r(x: Decimal | None, places: Decimal = D4):
    return None if x is None else float(x.quantize(places))


def _pct(old: Decimal | None, new: Decimal | None):
    if old in (None, ZERO) or new is None:
        return None
    return float(((new - old) / old * 100).quantize(Decimal("0.01")))


class RemarkBook:
    """Gives every quoted remark a stable ID (R1, R2 ...) within one product report."""

    def __init__(self):
        self.items: dict[str, dict] = {}

    def add(self, record: dict) -> str:
        rid = f"R{len(self.items) + 1}"
        record["id"] = rid
        self.items[rid] = record
        return rid


def _events(ds: Dataset, material: str, vendor_name: str, start: dt.date, end: dt.date,
            book: RemarkBook) -> list[dict]:
    """Excel price changes for one supplier with effective date in (start, end]."""
    rows = sorted([e for e in ds.prices.get(material, []) if e.vendor_name == vendor_name and e.effective],
                  key=lambda e: (e.effective, e.source.row))
    out = []
    prev: PriceEntry | None = None
    for e in rows:
        if start < e.effective <= end:
            before = e.previous_price if e.previous_price is not None else (prev.price if prev else None)
            mv = movement(before, e.price) if e.price is not None else None
            reading = read_remark(e.remark, mv)
            rec = {"material": material, "supplier": vendor_name, "effective": e.effective.isoformat(),
                   "price_before": _r(before, Decimal("0.00001")), "price_after": _r(e.price, Decimal("0.00001")),
                   "currency": e.currency, "per": e.per, "change_pct": _pct(before, e.price), "movement": mv,
                   "remark": e.remark, "reading": reading.as_dict(), "source": e.source.as_dict(),
                   "source_label": e.source.label(), "pending": e.pending, "notes": e.notes}
            book.add(rec)
            out.append(rec)
        if e.price is not None:
            prev = e
    return out


def _allocate(events: list[dict], price_effect: Decimal) -> None:
    """Share a supplier's price effect across its 2026 price changes, in proportion to each step."""
    steps = []
    for ev in events:
        if ev["price_before"] is not None and ev["price_after"] is not None:
            steps.append(Decimal(str(ev["price_after"])) - Decimal(str(ev["price_before"])))
        else:
            steps.append(ZERO)
    total = sum(steps, ZERO)
    for ev, st in zip(events, steps):
        ev["contribution"] = _r(price_effect * st / total) if total != 0 else 0.0


def _old_fx_source(file: str) -> dict:
    return {"file": file, "sheet": "FX Rates", "row": None}


def _supplier_drivers(ds: Dataset, line_old: OldBomLine, new_sups: list[SupplierPrice], qty: Decimal,
                      old_date: dt.date, new_date: dt.date, old_file: str, book: RemarkBook) -> list[dict]:
    """Split qty x (new unit - old unit) across suppliers, FX and supplier-list changes."""
    drivers = []
    old_by = {s.vendor_name: s for s in line_old.suppliers}
    new_by = {s.vendor_name: s for s in new_sups}
    n_new = Decimal(len(new_sups)) if new_sups else Decimal(1)
    same_set = set(old_by) == set(new_by)
    common_total = ZERO
    for name in sorted(set(old_by) & set(new_by)):
        o: OldSupplierPrice = old_by[name]
        n: SupplierPrice = new_by[name]
        total = qty * (n.unit_myr - o.myr_per_unit) / n_new
        common_total += total
        old_fx = (o.myr_per_unit / (o.price / Decimal(o.per))) if o.price else Decimal(1)
        if o.currency == n.currency:
            price_part = qty * (n.unit_price - o.price / Decimal(o.per)) * old_fx / n_new
            fx_part = total - price_part
        else:
            price_part, fx_part = total, ZERO
        events = _events(ds, line_old.part_no, name, old_date, new_date, book)
        _allocate(events, price_part)
        price_moved = abs(n.unit_price - o.price / Decimal(o.per)) > Decimal("0.000001") or o.currency != n.currency
        d = {"kind": "supplier", "supplier": name, "vendor": n.vendor, "currency": n.currency,
             "old_price": _r(o.price, Decimal("0.00001")), "new_price": _r(n.price, Decimal("0.00001")), "per": n.per,
             "old_currency": o.currency, "old_fx": _r(old_fx, Decimal("0.00001")), "new_fx": _r(n.fx, Decimal("0.00001")),
             "price_change_pct": _pct(o.price / Decimal(o.per), n.unit_price) if o.currency == n.currency else None,
             "contribution": _r(total), "price_effect": _r(price_part), "fx_effect": _r(fx_part),
             "old_source": o.source.as_dict(), "new_source": (n.entry.source.as_dict() if n.entry else n.condition.source.as_dict()),
             "sap_source": n.condition.source.as_dict() if n.condition else None,
             "fx_source": n.fx_source.as_dict() if n.fx_source else None, "old_fx_source": _old_fx_source(old_file),
             "conflict": n.conflict, "events": events, "remark_ids": [e["id"] for e in events]}
        if price_moved and not events:
            d["unexplained"] = "Price changed but the price list has no 2026 row for this supplier: no reason recorded"
        elif price_moved and all(ev["reading"]["quality"] in {"none", "vague", "suspicious"} for ev in events):
            d["unexplained"] = "Price changed but no usable reason was recorded"
        drivers.append(d)
    item_delta = qty * ((sum((s.unit_myr for s in new_sups), ZERO) / n_new if new_sups else ZERO)
                        - line_old.unit_cost)
    if not same_set:
        added = sorted(set(new_by) - set(old_by))
        removed = sorted(set(old_by) - set(new_by))
        mix = item_delta - common_total
        events = []
        for name in added:
            events += _events(ds, line_old.part_no, name, old_date, new_date, book)
        drivers.append({"kind": "supplier_mix", "added": added, "removed": removed, "contribution": _r(mix),
                        "events": events, "remark_ids": [e["id"] for e in events],
                        "note": "The average now covers a different set of suppliers"
                                + (f"; added {', '.join(added)}" if added else "")
                                + (f"; no longer quoted {', '.join(removed)}" if removed else "")})
    return drivers


def compare_product(ds: Dataset, product: str) -> dict:
    sap = ds.sap
    costed = sap.costed.get(product)
    old = ds.old_boms.get(product)
    book = RemarkBook()
    issues: list[Issue] = []
    if costed is None or old is None:
        return {"product": product, "error": "missing_new_bom" if costed is None else "missing_old_bom",
                "message": ("This product is not in the SAP costed BOM export" if costed is None
                            else "There is no Old Product Bom file for this product, so there is nothing to compare")}
    new_date = costed.costing_date or sap.costing_date
    old_date = old.costing_date or dt.date(new_date.year - 1, 12, 31)
    old_lines = {l.part_no: l for l in old.lines}
    items = []
    new_total = sum((l.value for l in costed.lines), ZERO)
    old_total = sum((l.ext_cost for l in old.lines), ZERO)
    repro_ok, repro_max = 0, ZERO
    seen_old = set()
    for line in costed.lines:
        mat = line.component
        cc = component_cost(ds, mat, new_date)
        issues += cc.issues
        rebuilt = cc.unit_cost
        diff = abs(rebuilt - line.unit_cost) if rebuilt is not None else None
        if diff is not None and diff <= Decimal("0.00001"):
            repro_ok += 1
        if diff is not None:
            repro_max = max(repro_max, diff)
        o = old_lines.get(mat)
        rec = {"item_no": line.item_no, "material": mat, "description": line.component_desc,
               "qty_new": _r(line.qty), "uom": line.uom, "new_unit": _r(line.unit_cost, Decimal("0.00001")),
               "new_ext": _r(line.value), "new_source": line.source.as_dict(),
               "rebuilt_unit": _r(rebuilt, Decimal("0.00001")),
               "reproduced": diff is not None and diff <= Decimal("0.00001"),
               "suppliers_now": [{"supplier": s.vendor_name, "currency": s.currency, "price": _r(s.price, Decimal("0.00001")),
                                  "per": s.per, "fx": _r(s.fx, Decimal("0.00001")), "unit_myr": _r(s.unit_myr, Decimal("0.00001")),
                                  "conflict": s.conflict} for s in cc.suppliers]}
        drivers = []
        if o is None:
            rec.update(status="added", old_unit=None, old_ext=0.0, qty_old=None, old_source=None,
                       delta=_r(line.value))
            drivers.append({"kind": "component_added", "contribution": _r(line.value),
                            "note": "Component is in this year's SAP BOM but not in last year's costing sheet"})
        else:
            seen_old.add(mat)
            delta = line.value - o.ext_cost
            qty_effect = (line.qty - o.qty) * o.unit_cost
            rec.update(old_unit=_r(o.unit_cost, Decimal("0.00001")), old_ext=_r(o.ext_cost), qty_old=_r(o.qty),
                       old_source=o.source.as_dict(), delta=_r(delta),
                       unit_change_pct=_pct(o.unit_cost, line.unit_cost))
            if qty_effect != 0:
                drivers.append({"kind": "quantity", "contribution": _r(qty_effect),
                                "note": f"Quantity per product changed from {o.qty} to {line.qty}"})
            drivers += _supplier_drivers(ds, o, cc.suppliers, line.qty, old_date, new_date, old.file, book)
            explained = qty_effect + sum((Decimal(str(d["contribution"])) for d in drivers if d["kind"] != "quantity"), ZERO)
            residual = delta - explained
            if abs(residual) > Decimal("0.0005"):
                drivers.append({"kind": "unexplained", "contribution": _r(residual),
                                "note": "Difference between SAP's cost and the cost rebuilt from the price lists "
                                        "(rounding in SAP or a price SAP has that the files do not explain)"})
            rec["status"] = "up" if delta > Decimal("0.00005") else "down" if delta < Decimal("-0.00005") else "unchanged"
        rec["drivers"] = drivers
        rec["outlook"] = _outlook(ds, mat, cc.suppliers, new_date, line.qty, book)
        items.append(rec)
    for mat, o in old_lines.items():
        if mat not in seen_old:
            items.append({"item_no": o.item_no, "material": mat, "description": o.description, "status": "removed",
                          "qty_old": _r(o.qty), "qty_new": None, "old_unit": _r(o.unit_cost, Decimal("0.00001")),
                          "old_ext": _r(o.ext_cost), "new_unit": None, "new_ext": 0.0, "delta": _r(-o.ext_cost),
                          "old_source": o.source.as_dict(), "new_source": None, "reproduced": None,
                          "drivers": [{"kind": "component_removed", "contribution": _r(-o.ext_cost),
                                       "note": "Component was in last year's costing sheet but is not in this year's SAP BOM"}],
                          "outlook": None})
    delta_total = new_total - old_total
    for it in items:
        it["share_of_change_pct"] = (round(it["delta"] / float(delta_total) * 100, 1)
                                     if delta_total != 0 and it["delta"] is not None else None)
    items.sort(key=lambda it: -abs(it["delta"] or 0))
    mats = {it["material"] for it in items}
    relevant = [i for i in ds.issues if (i.material in mats) or (i.product == product)]
    seen_msgs = set()
    all_issues = []
    for i in relevant + issues:
        if i.message not in seen_msgs:
            seen_msgs.add(i.message)
            all_issues.append(i.as_dict())
    up = [it for it in items if it["status"] in {"up", "added"}]
    down = [it for it in items if it["status"] in {"down", "removed"}]
    outlook_total = sum((Decimal(str(it["outlook"]["projected_ext"])) if it.get("outlook") else Decimal(str(it["new_ext"] or 0))
                         for it in items if it["status"] != "removed"), ZERO)
    return {
        "product": product, "description": costed.description or old.description,
        "old": {"file": old.file, "costing_date": old_date.isoformat(), "material_cost": _r(old_total),
                "sheet_total": _r(old.total_material), "total_product_cost": _r(old.total_cost),
                "source": old.total_source.as_dict() if old.total_source else None, "fx": {k: float(v) for k, v in old.fx.items()}},
        "new": {"file": "SAP_EXPORT_COSTED_BOM.csv", "costing_date": new_date.isoformat(), "material_cost": _r(new_total),
                "reported_total": _r(costed.reported_total),
                "source": costed.total_source.as_dict() if costed.total_source else None},
        "delta": _r(delta_total), "delta_pct": _pct(old_total, new_total),
        "direction": "up" if delta_total > 0 else "down" if delta_total < 0 else "unchanged",
        "estimated_total_product_cost_new": _r(new_total * Decimal("1.20")),
        "reproduction": {"lines": len(costed.lines), "exact": repro_ok, "max_diff": _r(repro_max, Decimal("0.00001")),
                         "ok": repro_ok == len(costed.lines)},
        "counts": {"items": len(items), "up": len(up), "down": len(down),
                   "unchanged": len([i for i in items if i["status"] == "unchanged"])},
        "items": items, "remarks": book.items, "issues": all_issues,
        "outlook": {"projected_material_cost": _r(outlook_total), "change_vs_now": _r(outlook_total - new_total),
                    "change_pct": _pct(new_total, outlook_total)},
    }


def _outlook(ds: Dataset, material: str, now: list[SupplierPrice], on: dt.date, qty: Decimal,
             book: RemarkBook) -> dict:
    """What the 2027 quotes in the price lists would do to this component (FX held at today's rate)."""
    future = {}
    for e in ds.prices.get(material, []):
        if e.effective and e.effective > on:
            cur = future.get(e.vendor_name)
            if cur is None or e.effective > cur.effective:
                future[e.vendor_name] = e
    quotes, units = [], []
    for s in now:
        f = future.get(s.vendor_name)
        rec = {"supplier": s.vendor_name, "current_price": _r(s.price, Decimal("0.00001")), "currency": s.currency,
               "per": s.per}
        if f is None:
            rec.update(status="no 2027 quote in the price list", quote=None)
            units.append(s.unit_myr)
        elif f.price is None:
            rec.update(status="no reply yet from supplier", quote=None, source=f.source.as_dict(),
                       remark=f.remark, effective=f.effective.isoformat())
            units.append(s.unit_myr)
        else:
            per = f.per or s.per
            cur = f.currency or s.currency
            rate, _ = ds.sap.fx_rate(cur, on)
            rate = rate or s.fx
            unit = f.price / Decimal(per) * rate
            units.append(unit)
            rec.update(status="quoted", quote=_r(f.price, Decimal("0.00001")), quote_currency=cur,
                       effective=f.effective.isoformat(), remark=f.remark,
                       reading=read_remark(f.remark, movement(s.unit_price, f.price / Decimal(per))).as_dict(),
                       change_pct=_pct(s.unit_price, f.price / Decimal(per)) if cur == s.currency else None,
                       source=f.source.as_dict(), source_label=f.source.label())
        quotes.append(rec)
    for name, f in future.items():
        if name not in {s.vendor_name for s in now}:
            quotes.append({"supplier": name, "status": "quote from a supplier SAP does not cost today; not included",
                           "quote": _r(f.price, Decimal("0.00001")) if f.price is not None else None,
                           "quote_currency": f.currency, "remark": f.remark, "source": f.source.as_dict(),
                           "effective": f.effective.isoformat()})
    current_unit = sum((s.unit_myr for s in now), ZERO) / len(now) if now else ZERO
    proj = sum(units, ZERO) / len(units) if units else ZERO
    return {"current_unit": _r(current_unit, Decimal("0.00001")), "projected_unit": _r(proj, Decimal("0.00001")),
            "projected_ext": _r(proj * qty), "change_ext": _r((proj - current_unit) * qty),
            "change_pct": _pct(current_unit, proj), "quotes": quotes}


def summary_table(ds: Dataset) -> list[dict]:
    rows = []
    for p in ds.products():
        costed = ds.sap.costed.get(p)
        old = ds.old_boms.get(p)
        new_total = sum((l.value for l in costed.lines), ZERO) if costed else None
        old_total = sum((l.ext_cost for l in old.lines), ZERO) if old else None
        rows.append({"product": p,
                     "description": (costed.description if costed else old.description if old else ""),
                     "old": _r(old_total), "new": _r(new_total),
                     "delta": _r(new_total - old_total) if new_total is not None and old_total is not None else None,
                     "delta_pct": _pct(old_total, new_total),
                     "has_old": old is not None, "has_new": costed is not None})
    return rows


def all_issues(ds: Dataset) -> list[dict]:
    """Every data problem: from reading the files and from costing each product (deduplicated)."""
    out, seen = [], set()
    for i in [x.as_dict() for x in ds.issues] + [x for p in ds.products()
                                                 for x in compare_product(ds, p).get("issues", [])]:
        if i["message"] not in seen:
            seen.add(i["message"])
            out.append(i)
    order = {"error": 0, "warning": 1, "info": 2}
    out.sort(key=lambda i: (order.get(i["severity"], 3), i["kind"], i["message"]))
    return out
