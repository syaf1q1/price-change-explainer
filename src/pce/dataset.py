"""Load every input once into a Dataset: SAP exports + price lists + old product BOMs."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .models import Issue, OldBom, PriceEntry
from .oldbom import load_old_boms
from .pricelists import load_price_lists
from .sap import SapData, load_sap

PRICE_LIST_DIR_NAMES = ["price_lists", "price lists", "pricelists"]
OLD_BOM_DIR_NAMES = ["Old Product Bom", "old product bom", "old_product_bom", "OldProductBom"]


@dataclass
class Dataset:
    sap: SapData
    prices: dict[str, list[PriceEntry]]
    old_boms: dict[str, OldBom]
    issues: list[Issue] = field(default_factory=list)
    exports_dir: str = ""
    company_dir: str = ""

    def products(self) -> list[str]:
        return sorted(set(self.sap.costed) | set(self.old_boms), key=lambda p: (len(p), p))


def find_subfolder(company: Path, names: list[str]) -> Path | None:
    for n in names:
        if (company / n).is_dir():
            return company / n
    lowered = {p.name.lower(): p for p in company.iterdir() if p.is_dir()} if company.is_dir() else {}
    for n in names:
        if n.lower() in lowered:
            return lowered[n.lower()]
    return None


def describe_folders(exports: Path | None, company: Path | None) -> dict:
    """Plain-language summary of what a folder holds (used by the first-run pop-up)."""
    from .sap import REQUIRED_FILES
    out: dict = {}
    if exports is not None:
        exports = Path(exports)
        present = [f for f in REQUIRED_FILES if (exports / f).is_file()]
        out["exports"] = {"ok": len(present) == len(REQUIRED_FILES), "found": present,
                          "missing": [f for f in REQUIRED_FILES if f not in present]}
    if company is not None:
        company = Path(company)
        pl = find_subfolder(company, PRICE_LIST_DIR_NAMES) if company.is_dir() else None
        ob = find_subfolder(company, OLD_BOM_DIR_NAMES) if company.is_dir() else None
        n_pl = len(list(pl.glob("*.xlsx"))) if pl else 0
        n_ob = len(list(ob.glob("*.xlsx"))) if ob else 0
        out["company"] = {"ok": n_pl > 0 and n_ob > 0, "price_lists": n_pl, "old_boms": n_ob,
                          "price_list_folder": pl.name if pl else None, "old_bom_folder": ob.name if ob else None}
    return out


def load_dataset(exports_dir: str | Path, company_dir: str | Path) -> Dataset:
    exports, company = Path(exports_dir), Path(company_dir)
    sap = load_sap(exports)
    pl_dir = find_subfolder(company, PRICE_LIST_DIR_NAMES)
    ob_dir = find_subfolder(company, OLD_BOM_DIR_NAMES)
    if pl_dir is None or ob_dir is None:
        raise FileNotFoundError("The company folder must contain 'price_lists' and 'Old Product Bom' folders")
    prices, iss1 = load_price_lists(pl_dir, sap)
    old, iss2 = load_old_boms(ob_dir, sap)
    ds = Dataset(sap, prices, old, list(sap.issues) + iss1 + iss2, str(exports), str(company))
    return ds
