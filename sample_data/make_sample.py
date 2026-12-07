"""Cut a small sample out of the course's (fictional) legacy files. Run from the repo root:

    python sample_data/make_sample.py --exports <SAP export folder> --company <company files folder>

Keeps 3 finished products and only the items, suppliers, prices, rates and files they use.
Lines are copied unchanged (same layout, same quirks), so the normal readers read the sample.
The products kept unseen for the evaluation (see submission/evaluation.md) are never included.
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

PRODUCTS = ["200001", "200003", "200006"]
HELD_OUT = {"200009", "200010", "200011", "200012"}
HERE = Path(__file__).resolve().parent


def code(s: str) -> str:
    return s.strip().lstrip("0")


def cut_report(src: Path, dst: Path, keep_row) -> None:
    """Copy a paged SAP report keeping title/header lines and only the wanted data and subtotal lines."""
    out = []
    for line in src.read_text(encoding="cp1252").splitlines():
        cells = line.split(";")
        first = cells[0].strip()
        if first[:1].isdigit() and len(first) >= 10:
            if keep_row(cells):
                out.append(line)
        elif first.startswith("*"):
            m = re.search(r"0*(\d{6,}):", line)
            if m is None or keep_row(None, m.group(1)):
                out.append(line)
        else:
            out.append(line)
    dst.write_text("\r\n".join(out) + "\r\n", encoding="cp1252")


def cut_se16(src: Path, dst: Path, key: str, wanted: set[str]) -> None:
    lines = src.read_text(encoding="cp1252").splitlines()
    header_idx = next(i for i, l in enumerate(lines) if l.startswith(key))
    cols = lines[header_idx].split("\t")
    k = cols.index(key)
    body = [l for l in lines[header_idx + 1:] if l.strip() and code(l.split("\t")[k]) in wanted]
    head = [re.sub(r"(Number of entries selected:\s+)\d+", lambda m: m.group(1) + str(len(body)), l)
            for l in lines[:header_idx + 1]]
    dst.write_text("\r\n".join(head + body) + "\r\n\r\n", encoding="cp1252")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exports", required=True)
    ap.add_argument("--company", required=True)
    args = ap.parse_args()
    exports, company = Path(args.exports), Path(args.company)
    assert not HELD_OUT & set(PRODUCTS)
    out_e, out_c = HERE / "exports", HERE / "company_files"
    for d in (out_e, out_c):
        if d.exists():
            shutil.rmtree(d)
    out_e.mkdir(parents=True)
    (out_c / "price_lists").mkdir(parents=True)
    (out_c / "Old Product Bom").mkdir(parents=True)

    # components used by the sample products
    comps = set()
    for line in (exports / "SAP_EXPORT_BOM.csv").read_text(encoding="cp1252").splitlines():
        c = line.split(";")
        if c[0][:1].isdigit() and code(c[0]) in PRODUCTS:
            comps.add(code(c[3]))

    def bom_keep(cells, subtotal_code=None):
        return code(cells[0]) in PRODUCTS if cells is not None else subtotal_code in PRODUCTS
    cut_report(exports / "SAP_EXPORT_BOM.csv", out_e / "SAP_EXPORT_BOM.csv", bom_keep)
    cut_report(exports / "SAP_EXPORT_COSTED_BOM.csv", out_e / "SAP_EXPORT_COSTED_BOM.csv", bom_keep)

    vendors = set()
    def cond_keep(cells, subtotal_code=None):
        if cells is None:
            return subtotal_code in vendors
        ok = code(cells[2]) in comps
        if ok:
            vendors.add(code(cells[0]))
        return ok
    cut_report(exports / "SAP_EXPORT_PRICE_CONDITIONS.csv", out_e / "SAP_EXPORT_PRICE_CONDITIONS.csv", cond_keep)
    cut_se16(exports / "SE16_MARA.txt", out_e / "SE16_MARA.txt", "MATNR", comps | set(PRODUCTS))
    cut_se16(exports / "SE16_LFA1.txt", out_e / "SE16_LFA1.txt", "LIFNR", vendors)
    shutil.copy2(exports / "SE16_TCURR.txt", out_e / "SE16_TCURR.txt")

    n_pl = 0
    for f in sorted((company / "price_lists").glob("*.xlsx")):
        m = re.search(r"PriceList_0*(\d+)_", f.name)
        if m and m.group(1) in comps:
            shutil.copy2(f, out_c / "price_lists" / f.name)
            n_pl += 1
    n_ob = 0
    for f in sorted((company / "Old Product Bom").glob("*.xlsx")):
        m = re.search(r"_0*(\d{6})_", f.name)
        if m and m.group(1) in PRODUCTS:
            shutil.copy2(f, out_c / "Old Product Bom" / f.name)
            n_ob += 1
    print(f"sample: {len(PRODUCTS)} products, {len(comps)} items, {len(vendors)} vendors, "
          f"{n_pl} price lists, {n_ob} old BOM files")


if __name__ == "__main__":
    main()
