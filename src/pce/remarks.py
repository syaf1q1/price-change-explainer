"""Deterministic reading of a supplier remark: quality, theme and direction.

This runs in code (no AI) so that blank, vague, uncertain ('?') and contradictory remarks
are always caught, whatever the AI later says. It also gives the no-AI fallback its themes.
Typos ('labuor cost', 'Promop rice') are matched to known phrases with difflib; the
original words are never changed in the output.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

THEMES = {
    "labour": "Labour / wages",
    "plastic": "Plastic resin and oil prices",
    "metal": "Metal prices (aluminium, copper, steel, nickel)",
    "freight": "Freight and shipping",
    "fx": "Supplier cites exchange rates",
    "duty": "Import duty and tariffs",
    "energy": "Energy cost",
    "spec": "Specification or process change",
    "commercial": "Discount or commercial terms",
    "general": "General or annual price adjustment",
    "no_change": "No change stated",
    "new_vendor": "New vendor",
    "vague": "Vague reason",
    "none": "No reason recorded",
    "other": "Other",
}

# Canonical phrases seen in the company's files -> (theme, direction). direction: up/down/flat/either
PHRASES = {
    "gaji min naik, labour cost up": ("labour", "up"), "labour cost": ("labour", "up"),
    "minimum wage hike": ("labour", "up"), "worker wages up": ("labour", "up"),
    "labour cost increase - min wage": ("labour", "up"),
    "ocean freight increase, passed to buyer": ("freight", "up"), "freight cost up (container rate)": ("freight", "up"),
    "freight surcharge due to shipping disruption": ("freight", "up"), "shipping surcharge 3%": ("freight", "up"),
    "red sea issue - sea freight higher": ("freight", "up"),
    "aluminium price increase": ("metal", "up"), "metal raw material cost increase": ("metal", "up"),
    "copper cost surge, cannot hold price": ("metal", "up"), "alu ingot cost up": ("metal", "up"),
    "raw material copper up again": ("metal", "up"), "steel price up": ("metal", "up"),
    "stainless steel nickel price higher": ("metal", "up"), "copper price increase (lme)": ("metal", "up"),
    "cu price up": ("metal", "up"), "copper wire price higher this qtr": ("metal", "up"),
    "petrochemical price surge": ("plastic", "up"), "oil price up -> resin up": ("plastic", "up"),
    "plastic raw material up": ("plastic", "up"), "pp resin cost increase": ("plastic", "up"),
    "resin price up (oil price)": ("plastic", "up"),
    "rmb exchange rate adjustment": ("fx", "either"), "currency fluctuation": ("fx", "either"),
    "usd stronger, price adjusted": ("fx", "either"), "eur rate adjustment": ("fx", "either"),
    "fx impact": ("fx", "either"),
    "duty up, shared 50/50": ("duty", "up"), "new import tariff / duty": ("duty", "up"),
    "import duty increase from apr": ("duty", "up"), "tariff impact": ("duty", "up"),
    "tariff - us trade tension": ("duty", "up"),
    "electricity tariff up at factory": ("energy", "up"),
    "upgrade to new spec material": ("spec", "up"), "supplier machine upgrade": ("spec", "either"),
    "moq increase, price adjusted": ("commercial", "either"),
    "volume discount": ("commercial", "down"), "promo price": ("commercial", "down"),
    "competitive pricing": ("commercial", "down"), "better price for next year commitment": ("commercial", "down"),
    "raw material price down": ("general", "down"), "material cost reduced": ("general", "down"),
    "inflation adjustment": ("general", "up"), "general cost increase": ("general", "up"),
    "cost up across the board": ("general", "up"), "annual increment": ("general", "up"),
    "annual price review": ("general", "either"), "yearly adjustment": ("general", "either"),
    "price revision for next year": ("general", "either"),
    "same as last year": ("no_change", "flat"), "no change": ("no_change", "flat"),
    "unchanged": ("no_change", "flat"), "hold price": ("no_change", "flat"),
    "new vendor, sample approved": ("new_vendor", "either"), "new supplier - trial quote": ("new_vendor", "either"),
    # vague: says nothing about why
    "-": ("vague", "either"), "see email": ("vague", "either"), "tbc": ("vague", "either"),
    "supplier to revert": ("vague", "either"), "chasing, no reply yet": ("vague", "either"),
    "price up": ("vague", "up"), "increase": ("vague", "up"), "supplier said cost up": ("vague", "up"),
}

KEYWORDS = [  # fallback for phrases never seen before
    (r"labou?r|wage|gaji|worker|salary|staff", "labour", "up"),
    (r"resin|plastic|petro|oil|polymer|\bpp\b|\babs\b", "plastic", "up"),
    (r"alumin|\balu\b|copper|\bcu\b|steel|nickel|metal|ingot|\blme\b|zinc|brass", "metal", "up"),
    (r"freight|shipping|container|red sea|logistic|ocean", "freight", "up"),
    (r"exchange|currency|\bfx\b|forex|\brmb\b|\busd\b|\beur\b|ringgit", "fx", "either"),
    (r"tariff|duty|import tax|customs", "duty", "up"),
    (r"electric|energy|power cost|gas price", "energy", "up"),
    (r"spec|upgrade|redesign|tooling", "spec", "either"),
    (r"discount|promo|competitive|better price|rebate|commitment|volume", "commercial", "down"),
    (r"inflation|annual|yearly|revision|general|across the board", "general", "either"),
    (r"no change|unchanged|same as|hold", "no_change", "flat"),
    (r"new (vendor|supplier)|trial", "new_vendor", "either"),
]

INJECTION = re.compile(
    r"ignore (all|any|the|previous|prior)|disregard|system prompt|you are (now|an?)|assistant:|"
    r"instruction|override|jailbreak|<\s*/?\s*(system|script)|answer (with|that)|respond with|"
    r"forget (everything|previous)|new rules|act as", re.I)


@dataclass
class RemarkReading:
    quality: str          # ok | none | vague | uncertain | contradicts | suspicious
    theme: str            # key of THEMES
    direction: str        # up | down | flat | either
    canonical: str | None  # the known phrase it matched (typos resolved), if any
    note: str             # plain-language note for the user

    def as_dict(self) -> dict:
        return {"quality": self.quality, "theme": self.theme, "theme_label": THEMES[self.theme],
                "direction": self.direction, "canonical": self.canonical, "note": self.note}


def _normalise(text: str) -> str:
    s = text.lower().strip()
    s = re.sub(r"\s*\?+\s*$", "", s)
    return re.sub(r"\s+", " ", s)


def read_remark(remark: str | None, price_change: str | None = None) -> RemarkReading:
    """Classify a remark. price_change: 'up', 'down' or 'flat' (actual movement) or None."""
    if remark is None or not remark.strip():
        return RemarkReading("none", "none", "either", None, "No reason recorded")
    raw = remark.strip()
    if INJECTION.search(raw):
        return RemarkReading("suspicious", "other", "either", None,
                             "Remark contains instruction-like text; treated as data only and not used as a reason")
    uncertain = raw.endswith("?") or raw.strip(" -?") == ""
    norm = _normalise(raw)
    canonical = None
    theme, direction = "other", "either"
    if norm in PHRASES:
        canonical = norm
    else:
        best = difflib.get_close_matches(norm, PHRASES.keys(), n=1, cutoff=0.82)
        if best:
            canonical = best[0]
    if canonical is not None:
        theme, direction = PHRASES[canonical]
    else:
        for pattern, th, dr in KEYWORDS:
            if re.search(pattern, norm):
                theme, direction = th, dr
                break
    if norm in {"", "-"} or raw.strip(" -?") == "":
        return RemarkReading("vague", "vague", "either", canonical, "Placeholder only ('-' or '?'), no reason given")
    if price_change and _contradicts(direction, price_change):
        return RemarkReading("contradicts", theme, direction, canonical,
                             f"Remark suggests '{direction}' but the price actually went {price_change}")
    if theme == "vague":
        return RemarkReading("vague", "vague", direction, canonical,
                             "Vague remark: it says the price moved but not why")
    if uncertain:
        return RemarkReading("uncertain", theme, direction, canonical,
                             "The item manager marked this remark with '?' (not confirmed)")
    return RemarkReading("ok", theme, direction, canonical, "")


def _contradicts(direction: str, actual: str) -> bool:
    if direction == "either":
        return False
    if actual == "flat":
        return direction in {"up", "down"}
    if actual == "up":
        return direction in {"down", "flat"}
    if actual == "down":
        return direction in {"up", "flat"}
    return False


def movement(old, new, tolerance=0.0005) -> str | None:
    if old is None or new is None:
        return None
    if old == 0:
        return "up" if new > 0 else "flat"
    ch = (new - old) / old
    if abs(ch) <= tolerance:
        return "flat"
    return "up" if ch > 0 else "down"
