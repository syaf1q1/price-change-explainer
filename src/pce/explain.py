"""Turn a product comparison into one answer for procurement.

1. build_payload(): only the fields the AI needs (no file paths, no vendor numbers, no
   contact data), with every remark under an id.
2. The AI groups remarks into themes and writes short sentences (prompts/explain_v1.md).
3. validate(): every cited id must exist, belong to that item and be a usable remark;
   every number in the AI's text must exist in the payload; anything that fails is
   dropped and replaced by the program's own wording. The original remark words and all
   amounts shown to the user always come from the data, never from the AI.
4. fallback_answer(): the same answer without AI (used when the AI is off, slow, fails
   validation or the daily limit is reached).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from .config import Settings, app_root
from .llm import LLMClient, LLMError
from .remarks import THEMES

USABLE = {"ok", "uncertain"}
MAX_ITEMS = 25


def load_prompt(name: str = "explain_v1.md") -> tuple[str, str, str]:
    """Return (version, system, user_template) from the versioned prompt file."""
    text = (app_root() / "prompts" / name).read_text(encoding="utf-8")
    version = re.search(r"^# version:\s*(\S+)", text, re.M).group(1)
    system = text.split("## system", 1)[1].split("## user", 1)[0].strip()
    user = text.split("## user", 1)[1].strip()
    return version, system, user


def changed_items(report: dict) -> list[dict]:
    return [it for it in report["items"] if it["status"] != "unchanged"][:MAX_ITEMS]


def build_payload(report: dict) -> dict:
    items, used_ids = [], []
    for it in changed_items(report):
        drivers = []
        for d in it["drivers"]:
            dd = {"kind": d["kind"], "contribution_myr": d.get("contribution")}
            if d["kind"] == "supplier":
                dd.update(supplier=d["supplier"], currency=d["currency"], price_change_pct=d.get("price_change_pct"),
                          price_effect_myr=d.get("price_effect"), fx_effect_myr=d.get("fx_effect"),
                          price_conflict_between_excel_and_sap=bool(d.get("conflict")),
                          remark_ids=d.get("remark_ids", []))
                if d.get("unexplained"):
                    dd["note"] = d["unexplained"]
            elif d["kind"] == "supplier_mix":
                dd.update(added=d.get("added"), removed=d.get("removed"), remark_ids=d.get("remark_ids", []))
            else:
                dd["note"] = d.get("note")
            used_ids += dd.get("remark_ids", [])
            drivers.append(dd)
        items.append({"material": it["material"], "description": it["description"], "status": it["status"],
                      "change_myr": it["delta"], "share_of_product_change_pct": it.get("share_of_change_pct"),
                      "unit_cost_old_myr": it.get("old_unit"), "unit_cost_new_myr": it.get("new_unit"),
                      "unit_change_pct": it.get("unit_change_pct"), "drivers": drivers})
    remarks = {}
    for rid in used_ids:
        r = report["remarks"][rid]
        remarks[rid] = {"material": r["material"], "supplier": r["supplier"], "effective": r["effective"],
                        "price_change_pct": r["change_pct"], "contribution_myr": r.get("contribution"),
                        "text": r["remark"] or "",
                        "quality": r["reading"]["quality"]}
    data_problems = sorted({i["kind"] for i in report["issues"] if i["severity"] in {"error", "warning"}})
    return {"product": report["product"], "description": report["description"],
            "old_costing_date": report["old"]["costing_date"], "new_costing_date": report["new"]["costing_date"],
            "material_cost_old_myr": report["old"]["material_cost"], "material_cost_new_myr": report["new"]["material_cost"],
            "change_myr": report["delta"], "change_pct": report["delta_pct"],
            "items": items, "remarks": remarks, "data_problem_types": data_problems}


# ---------------------------------------------------------------- validation

NUM = re.compile(r"(?<![A-Za-z0-9])[-+]?\d+(?:[.,]\d+)?")


def _allowed_numbers(payload: dict) -> set[str]:
    allowed = {"2024", "2025", "2026", "2027", "1", "2", "3", "50"}
    def walk(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            for v in {x, abs(x)}:
                allowed.update({str(v), f"{v:.2f}", f"{v:.1f}", f"{v:.0f}", f"{v:.3f}", f"{v:.4f}"})
        elif isinstance(x, str):
            allowed.update(NUM.findall(x))
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(payload)
    return {a.lstrip("+-") for a in allowed}


def _numbers_ok(text: str, allowed: set[str]) -> bool:
    for n in NUM.findall(text or ""):
        n = n.lstrip("+-").replace(",", ".")
        if n not in allowed and n.rstrip("0").rstrip(".") not in {a.rstrip("0").rstrip(".") for a in allowed if "." in a}:
            return False
    return True


def _clean_text(s, limit=600) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:limit]


def validate(raw: str, payload: dict, report: dict) -> tuple[dict | None, list[str]]:
    problems: list[str] = []
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None, ["AI answer was not valid JSON"]
    if not isinstance(data, dict):
        return None, ["AI answer was not a JSON object"]
    allowed = _allowed_numbers(payload)
    remark_owner = {rid: r["material"] for rid, r in payload["remarks"].items()}
    quality = {rid: r["quality"] for rid, r in payload["remarks"].items()}
    no_effect = {rid for rid, r in payload["remarks"].items() if abs(r.get("contribution_myr") or 0) < 0.00005}
    out = {"headline": None, "themes": [], "items": {}, "unexplained": [], "cautions": []}

    h = _clean_text(data.get("headline"))
    if h and _numbers_ok(h, allowed):
        out["headline"] = h
    elif h:
        problems.append("Headline used a number that is not in the data; replaced by the program's headline")

    used = set()
    for t in data.get("themes") or []:
        if not isinstance(t, dict):
            continue
        ids = [i for i in t.get("remark_ids") or [] if isinstance(i, str)]
        good = []
        for i in ids:
            if i not in quality:
                problems.append(f"Theme cited {i}, which does not exist; removed")
            elif quality[i] not in USABLE:
                problems.append(f"Theme cited {i}, a {quality[i]} remark, as a reason; removed")
            elif i in no_effect:
                problems.append(f"Theme cited {i}, a price step that did not change the cost, as a reason; removed")
            elif i in used:
                continue
            else:
                good.append(i)
                used.add(i)
        summary = _clean_text(t.get("summary"), 300)
        if summary and not _numbers_ok(summary, allowed):
            problems.append(f"Theme '{_clean_text(t.get('theme'), 60)}' summary used a number not in the data; summary dropped")
            summary = ""
        if good:
            out["themes"].append({"theme": _clean_text(t.get("theme"), 60) or "Other", "remark_ids": good,
                                  "summary": summary})

    for it in data.get("items") or []:
        if not isinstance(it, dict):
            continue
        mat = str(it.get("material", ""))
        if mat not in {x["material"] for x in payload["items"]}:
            problems.append(f"AI wrote about material {mat}, which is not a changed item; ignored")
            continue
        ids = []
        for i in it.get("remark_ids") or []:
            if i not in remark_owner:
                problems.append(f"{mat}: cited {i}, which does not exist; removed")
            elif remark_owner[i] != mat:
                problems.append(f"{mat}: cited {i}, which belongs to another item; removed")
            elif quality[i] not in USABLE:
                problems.append(f"{mat}: cited {i}, a {quality[i]} remark, as a reason; removed")
            elif i in no_effect:
                problems.append(f"{mat}: cited {i}, a price step that did not change the cost, as a reason; removed")
            else:
                ids.append(i)
        text = _clean_text(it.get("explanation"), 400)
        if text and not _numbers_ok(text, allowed):
            problems.append(f"{mat}: explanation used a number not in the data; replaced")
            text = ""
        for quoted in re.findall(r"[\"“']([^\"”']{4,})[\"”']", text):
            if not any(quoted.lower() in (payload["remarks"][i]["text"] or "").lower() for i in ids):
                problems.append(f"{mat}: explanation quoted words that are not in a cited remark; replaced")
                text = ""
                break
        out["items"][mat] = {"explanation": text, "remark_ids": ids}

    for u in data.get("unexplained") or []:
        if isinstance(u, dict) and str(u.get("material")) in {x["material"] for x in payload["items"]}:
            out["unexplained"].append({"material": str(u["material"]), "note": _clean_text(u.get("note"), 200)})
    for c in data.get("cautions") or []:
        c = _clean_text(c, 300)
        if c and _numbers_ok(c, allowed):
            out["cautions"].append(c)
    return out, problems


# ---------------------------------------------------------------- answer assembly

def _usable_events(it: dict) -> list[dict]:
    evs = []
    for d in it["drivers"]:
        for e in d.get("events", []):
            evs.append(e)
    return evs


def _theme_rows(report: dict, theme_map: list[dict]) -> list[dict]:
    """Ringgit per theme, computed in code from each remark's share of its supplier's price effect."""
    rows = []
    for t in theme_map:
        total = sum(report["remarks"][i].get("contribution") or 0 for i in t["remark_ids"])
        if abs(total) < 0.00005:
            continue  # e.g. "no change" remarks: nothing to explain
        rows.append({"theme": t["theme"], "summary": t.get("summary", ""), "remark_ids": t["remark_ids"],
                     "contribution": round(total, 4), "source": "remarks"})
    fx = sum(d.get("fx_effect") or 0 for it in report["items"] for d in it["drivers"] if d["kind"] == "supplier")
    mix = sum(d.get("contribution") or 0 for it in report["items"] for d in it["drivers"] if d["kind"] == "supplier_mix")
    qty = sum(d.get("contribution") or 0 for it in report["items"] for d in it["drivers"]
              if d["kind"] in {"quantity", "component_added", "component_removed"})
    themed = {i for t in theme_map for i in t["remark_ids"]}
    unexplained = sum(_unexplained_amount(it)[0] for it in report["items"])
    ungrouped = sum(e.get("contribution") or 0 for it in report["items"] for d in it["drivers"]
                    if d["kind"] == "supplier" for e in d.get("events", [])
                    if e["reading"]["quality"] in USABLE and e["id"] not in themed)
    if abs(ungrouped) > 0.00005:
        rows.append({"theme": "Other recorded reasons", "summary": "Usable remarks not placed in a theme.",
                     "remark_ids": [], "contribution": round(ungrouped, 4), "source": "price lists"})
    if abs(fx) > 0.00005:
        rows.append({"theme": "Exchange rates (SAP rate table)", "summary": "Change in the MYR value of foreign-currency "
                     "prices between last year's and this year's costing rates.", "remark_ids": [],
                     "contribution": round(fx, 4), "source": "SE16_TCURR.txt and the old BOM 'FX Rates' sheet"})
    if abs(mix) > 0.00005:
        rows.append({"theme": "Change in the list of suppliers", "summary": "SAP now averages a different set of "
                     "suppliers for some items.", "remark_ids": [], "contribution": round(mix, 4), "source": "SAP price conditions"})
    if abs(qty) > 0.00005:
        rows.append({"theme": "BOM structure (quantity or component changes)", "summary": "", "remark_ids": [],
                     "contribution": round(qty, 4), "source": "SAP BOM vs old BOM"})
    if abs(unexplained) > 0.00005:
        rows.append({"theme": "No usable reason recorded", "summary": "Price changes whose remark is blank, vague, "
                     "contradictory or suspicious.", "remark_ids": [], "contribution": round(unexplained, 4),
                     "source": "price lists"})
    rows.sort(key=lambda r: -abs(r["contribution"]))
    return rows


def _fallback_themes(report: dict) -> list[dict]:
    groups = defaultdict(list)
    for it in changed_items(report):
        for e in _usable_events(it):
            if e["reading"]["quality"] in USABLE:
                groups[e["reading"]["theme"]].append(e["id"])
    return [{"theme": THEMES.get(k, k), "remark_ids": v, "summary": ""} for k, v in groups.items()]


def _fmt(x) -> str:
    return f"{x:,.4f}" if x is not None else "-"


def _fallback_headline(report: dict, rows: list[dict]) -> str:
    top = [r for r in rows if r["contribution"] * (report["delta"] or 0) > 0][:3]
    themes = ", ".join(f"{r['theme'].lower()} ({r['contribution']:+.4f} MYR)" for r in top)
    verb = {"up": "rose", "down": "fell"}.get(report["direction"], "did not change")
    return (f"{report['description']} material cost {verb} from {_fmt(report['old']['material_cost'])} MYR to "
            f"{_fmt(report['new']['material_cost'])} MYR ({report['delta']:+.4f} MYR, {report['delta_pct']:+.2f}%)."
            + (f" Main drivers: {themes}." if themes else ""))


def _unexplained_amount(it: dict) -> tuple[float, set[str]]:
    """MYR of an item's change that no usable remark (or FX / supplier-list fact) explains."""
    amount, kinds = 0.0, set()
    for d in it["drivers"]:
        if d["kind"] == "unexplained":
            amount += d.get("contribution") or 0
            kinds.add("SAP cost differs from the rebuilt cost")
        if d["kind"] != "supplier":
            continue
        evs = d.get("events", [])
        if not evs and abs(d.get("price_effect") or 0) >= 0.00005:
            amount += d["price_effect"]
            kinds.add("no reason recorded")
        for e in evs:
            if e["reading"]["quality"] not in USABLE and abs(e.get("contribution") or 0) >= 0.00005:
                amount += e["contribution"]
                kinds.add({"none": "no reason recorded", "vague": "vague remark only",
                           "contradicts": "remark contradicts the price movement",
                           "suspicious": "suspicious remark ignored"}[e["reading"]["quality"]])
    return amount, kinds


def _fallback_item_text(it: dict) -> str:
    parts = []
    for d in it["drivers"]:
        if d["kind"] == "supplier" and abs(d.get("contribution") or 0) >= 0.00005:
            good = [e for e in d.get("events", []) if e["reading"]["quality"] in USABLE
                    and abs(e.get("contribution") or 0) >= 0.00005]
            why = "; ".join(f"\"{e['remark']}\"" for e in good) or "no reason recorded"
            pct = f"{d['price_change_pct']:+.2f}%" if d.get("price_change_pct") is not None else "currency changed"
            fx = f", exchange rate {d['fx_effect']:+.4f} MYR" if abs(d.get("fx_effect") or 0) >= 0.00005 else ""
            parts.append(f"{d['supplier'].title()} {pct} ({d['price_effect']:+.4f} MYR{fx}): {why}")
        elif d["kind"] in {"supplier_mix", "quantity", "component_added", "component_removed", "unexplained"}:
            parts.append(d.get("note", d["kind"]))
    return " | ".join(parts)


def explain(report: dict, settings: Settings | None = None, client: LLMClient | None = None,
            use_ai: bool = True, model: str | None = None) -> dict:
    """Build the final answer. Always returns an answer; mode says whether the AI was used."""
    if "error" in report:
        return {"mode": "none", "headline": report["message"], "themes": [], "items": [], "unexplained": [],
                "cautions": [], "problems": []}
    payload = build_payload(report)
    ai, problems, meta = None, [], {}
    if use_ai and settings is not None:
        version, system, user_t = load_prompt()
        user = user_t.replace("{payload}", json.dumps(payload, ensure_ascii=False))
        client = client or LLMClient(settings)
        try:
            res = client.chat_json(system, user, version, tag=f"explain:{report['product']}", model=model)
            ai, problems = validate(res.text, payload, report)
            meta = {"model": res.model, "prompt_version": version, "tokens_in": res.tokens_in,
                    "tokens_out": res.tokens_out, "seconds": round(res.seconds, 2), "cost_usd": round(res.cost_usd, 6)}
            if ai is None:
                meta["fallback_reason"] = problems[0]
        except LLMError as exc:
            meta = {"fallback_reason": str(exc)}
    theme_map = ai["themes"] if ai and ai["themes"] else _fallback_themes(report)
    rows = _theme_rows(report, theme_map)
    items_out = []
    unexplained = []
    for it in changed_items(report):
        ai_item = (ai or {}).get("items", {}).get(it["material"]) if ai else None
        quotes = []
        for d in it["drivers"]:
            for e in d.get("events", []):
                quotes.append({"id": e["id"], "supplier": e["supplier"], "effective": e["effective"],
                               "price_before": e["price_before"], "price_after": e["price_after"],
                               "currency": e["currency"], "change_pct": e["change_pct"],
                               "text": e["remark"] if e["remark"] else "no reason recorded",
                               "quality": e["reading"]["quality"], "note": e["reading"]["note"],
                               "theme": e["reading"]["theme_label"], "contribution": e.get("contribution"),
                               "source": e["source_label"],
                               "cited_by_ai": bool(ai_item and e["id"] in ai_item["remark_ids"])})
        flags = [d["conflict"] for d in it["drivers"] if d.get("conflict")]
        flags += [d["unexplained"] for d in it["drivers"] if d.get("unexplained")]
        items_out.append({"material": it["material"], "description": it["description"], "status": it["status"],
                          "delta": it["delta"], "share_of_change_pct": it.get("share_of_change_pct"),
                          "old_unit": it.get("old_unit"), "new_unit": it.get("new_unit"),
                          "unit_change_pct": it.get("unit_change_pct"),
                          "explanation": (ai_item["explanation"] if ai_item and ai_item["explanation"]
                                          else _fallback_item_text(it)),
                          "explanation_by": "ai" if ai_item and ai_item["explanation"] else "program",
                          "quotes": quotes, "flags": flags, "drivers": it["drivers"]})
        amount, kinds = _unexplained_amount(it)
        if abs(amount) >= 0.00005:
            unexplained.append({"material": it["material"], "description": it["description"],
                                "amount": round(amount, 4), "note": "; ".join(sorted(kinds))})
    cautions = list((ai or {}).get("cautions", []))
    for i in report["issues"]:
        if i["severity"] == "error":
            cautions.append(i["message"])
    return {"mode": "ai" if ai else "fallback", "headline": (ai or {}).get("headline") or _fallback_headline(report, rows),
            "headline_by": "ai" if ai and ai.get("headline") else "program", "themes": rows, "items": items_out,
            "unexplained": unexplained, "cautions": cautions, "problems": problems, "meta": meta,
            "payload_size_chars": len(json.dumps(payload))}
