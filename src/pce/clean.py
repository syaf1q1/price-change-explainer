"""Write the cleaned, linked data as plain CSV files (one table per file).

Each row keeps its source file, sheet and row so anyone can check it against the original.
Text cells are protected against spreadsheet formula injection when opened in Excel.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .compare import all_issues, compare_product
from .dataset import Dataset
from .remarks import movement, read_remark
from .util import safe_cell_text


def _write(path: Path, header: list[str], rows) -> int:
    n = 0
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow([safe_cell_text(v) if isinstance(v, str) else ("" if v is None else v) for v in r])
            n += 1
    return n


def write_clean(ds: Dataset, out: Path) -> dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    s = ds.sap
    counts = {}
    counts["materials.csv"] = _write(out / "materials.csv", ["material", "description", "type", "group", "uom", "source"],
                                     ([m.matnr, m.description, m.mtype, m.group, m.uom, m.source.label()]
                                      for m in s.materials.values()))
    counts["vendors.csv"] = _write(out / "vendors.csv", ["vendor", "name", "country", "city", "currency", "source"],
                                   ([v.lifnr, v.name, v.country, v.city, v.currency, v.source.label()]
                                    for v in s.vendors.values()))
    counts["fx_rates.csv"] = _write(out / "fx_rates.csv", ["currency", "valid_from", "myr_per_unit", "source"],
                                    ([f.currency, f.valid_from, f.rate, f.source.label()]
                                     for f in sorted(s.fx, key=lambda f: (f.currency, f.valid_from))))
    counts["bom.csv"] = _write(out / "bom.csv", ["product", "product_description", "item", "component",
                                                 "component_description", "qty", "uom", "valid_from", "source"],
                               ([l.product, l.product_desc, l.item_no, l.component, l.component_desc, l.qty, l.uom,
                                 l.valid_from, l.source.label()] for ls in s.bom.values() for l in ls))
    counts["costed_bom.csv"] = _write(out / "costed_bom.csv", ["product", "item", "component", "description", "qty",
                                                               "uom", "unit_cost_myr", "value_myr", "costing_date", "source"],
                                      ([l.product, l.item_no, l.component, l.component_desc, l.qty, l.uom, l.unit_cost,
                                        l.value, b.costing_date, l.source.label()]
                                       for b in s.costed.values() for l in b.lines))
    counts["price_conditions.csv"] = _write(
        out / "price_conditions.csv", ["vendor", "vendor_name", "material", "net_price_2dp", "currency", "per", "valid_from",
                                       "valid_to", "change_pct", "source"],
        ([c.vendor, c.vendor_name, c.material, c.net_price, c.currency, c.per, c.valid_from,
          "" if c.valid_to.year == 9999 else c.valid_to, c.change_pct, c.source.label()] for c in s.conditions))

    def price_rows():
        for mat, entries in sorted(ds.prices.items()):
            by = {}
            for e in sorted(entries, key=lambda e: (e.vendor_name, e.effective or e.source.row)):
                prev = by.get(e.vendor_name)
                before = e.previous_price if e.previous_price is not None else (prev.price if prev else None)
                rd = read_remark(e.remark, movement(before, e.price) if e.price is not None else None)
                yield [mat, s.materials[mat].description if mat in s.materials else "", e.vendor or "", e.vendor_name,
                       e.supplier_raw, e.currency, e.price, e.per, e.effective, before, e.remark or "",
                       rd.quality, rd.theme, "yes" if e.pending else "", "; ".join(e.notes),
                       e.source.file, e.source.sheet, e.source.row]
                if e.price is not None:
                    by[e.vendor_name] = e
    counts["price_list_entries.csv"] = _write(
        out / "price_list_entries.csv",
        ["material", "material_description", "vendor", "vendor_name", "supplier_as_typed", "currency", "price", "per",
         "effective", "previous_price", "remark_original", "remark_quality", "remark_theme", "pending_no_reply", "notes",
         "source_file", "source_sheet", "source_row"], price_rows())
    counts["old_bom_lines.csv"] = _write(
        out / "old_bom_lines.csv", ["product", "item", "material", "description", "qty", "uom", "category",
                                    "unit_cost_myr", "ext_cost_myr", "costing_date", "source"],
        ([b.product, l.item_no, l.part_no, l.description, l.qty, l.uom, l.category, l.unit_cost, l.ext_cost,
          b.costing_date, l.source.label()] for b in ds.old_boms.values() for l in b.lines))
    counts["old_bom_supplier_prices.csv"] = _write(
        out / "old_bom_supplier_prices.csv", ["product", "material", "vendor", "vendor_name", "supplier_as_typed", "origin",
                                              "currency", "price", "per", "myr_per_unit", "source"],
        ([b.product, l.part_no, sp.vendor or "", sp.vendor_name, sp.supplier_raw, sp.origin, sp.currency, sp.price,
          sp.per, sp.myr_per_unit, sp.source.label()] for b in ds.old_boms.values() for l in b.lines for sp in l.suppliers))

    comp_rows, issue_rows = [], []
    for p in ds.products():
        rep = compare_product(ds, p)
        if "error" in rep:
            continue
        for it in rep["items"]:
            comp_rows.append([p, rep["description"], it["material"], it["description"], it["status"], it.get("qty_old"),
                              it.get("qty_new"), it.get("old_unit"), it.get("new_unit"), it.get("old_ext"),
                              it.get("new_ext"), it["delta"], it.get("share_of_change_pct"), it.get("reproduced")])
    counts["product_comparison.csv"] = _write(
        out / "product_comparison.csv", ["product", "product_description", "material", "description", "status", "qty_old",
                                         "qty_new", "old_unit_myr", "new_unit_myr", "old_ext_myr", "new_ext_myr",
                                         "change_myr", "share_of_change_pct", "sap_cost_reproduced"], comp_rows)
    for i in all_issues(ds):
        src = i["source"]
        issue_rows.append([i["severity"], i["kind"], i["product"] or "", i["material"] or "", i["message"],
                           f"{src['file']} / {src['sheet']} / row {src['row']}" if src else ""])
    counts["issues.csv"] = _write(out / "issues.csv", ["severity", "kind", "product", "material", "message", "source"],
                                  issue_rows)
    return counts
