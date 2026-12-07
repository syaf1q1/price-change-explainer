"""Match the supplier names typed in Excel ('Ho Chi', 'Stuttgart Technik', 'Maju Trading')
to the SAP vendor master (SE16_LFA1). A name that matches no vendor, or more than one,
is returned unmatched so it can be flagged rather than guessed."""

from __future__ import annotations

import re

from .models import Vendor

SUFFIXES = ["SDN BHD", "SDN. BHD.", "BHD", "CO LTD", "CO., LTD.", "CO. LTD", "LTD", "GMBH", "INC", "JSC",
            "PLC", "LLC", "CORP", "COMPANY"]


def tokens(name: str) -> list[str]:
    s = name.upper()
    for suf in SUFFIXES:
        s = re.sub(r"\b" + re.escape(suf) + r"\b\.?", " ", s)
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    return s.split()


class SupplierMatcher:
    def __init__(self, vendors: dict[str, Vendor]):
        self.vendors = vendors
        self._tok = {v.lifnr: tokens(v.name) for v in vendors.values()}
        self._cache: dict[str, str | None] = {}

    def match(self, raw: str | None) -> str | None:
        """Return the SAP vendor number for a typed supplier name, or None."""
        if not raw:
            return None
        key = raw.strip().upper()
        if key in self._cache:
            return self._cache[key]
        t = tokens(raw)
        hits = []
        if t:
            for lifnr, vt in self._tok.items():
                if vt == t:
                    hits = [lifnr]
                    break
                n = min(len(t), len(vt))
                # the typed name is a leading part of the full name (at least 2 words or 1 long word)
                if vt[:n] == t[:n] and (n >= 2 or len(t[0]) >= 5) and len(t) <= len(vt):
                    hits.append(lifnr)
        result = hits[0] if len(hits) == 1 else None
        self._cache[key] = result
        return result

    def name(self, lifnr: str | None, raw: str) -> str:
        if lifnr and lifnr in self.vendors:
            return self.vendors[lifnr].name
        return re.sub(r"\s+", " ", raw).strip().upper()
