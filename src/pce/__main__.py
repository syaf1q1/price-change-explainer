"""Command line: python -m pce <command>

  serve                         start the local web page (default)
  clean   --exports X --company Y --out Z   write cleaned CSV tables
  explain PRODUCT [--no-ai] [--model M] [--json]  print the answer for one product
  list                          list products with last year's and this year's cost
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_settings


def _folders(args, settings):
    e, c = settings.folders()
    return Path(args.exports) if args.exports else e, Path(args.company) if args.company else c


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="pce", description="Price change explainer (Scenario 1)")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int)
    s.add_argument("--no-browser", action="store_true")
    for name in ("clean", "explain", "list"):
        sp = sub.add_parser(name)
        sp.add_argument("--exports")
        sp.add_argument("--company")
        if name == "clean":
            sp.add_argument("--out", default="clean_data")
        if name == "explain":
            sp.add_argument("product")
            sp.add_argument("--no-ai", action="store_true")
            sp.add_argument("--model")
            sp.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    settings = load_settings()
    if args.cmd in (None, "serve"):
        from .app import serve
        serve(port=getattr(args, "port", None), open_browser=not getattr(args, "no_browser", False))
        return 0
    from .dataset import load_dataset
    e, c = _folders(args, settings)
    if e is None or c is None:
        print("Give --exports and --company, or set PCE_EXPORTS_DIR / PCE_COMPANY_DIR in .env", file=sys.stderr)
        return 2
    ds = load_dataset(e, c)
    if args.cmd == "clean":
        from .clean import write_clean
        counts = write_clean(ds, Path(args.out))
        for f, n in counts.items():
            print(f"{f:32s} {n:6d} rows")
        return 0
    if args.cmd == "list":
        from .compare import summary_table
        for r in summary_table(ds):
            print(f"{r['product']}  {r['description']:28s} {r['old']!s:>10} -> {r['new']!s:>10}  {r['delta']!s:>8} ({r['delta_pct']}%)")
        return 0
    if args.cmd == "explain":
        from .compare import compare_product
        from .explain import explain
        rep = compare_product(ds, args.product)
        ans = explain(rep, settings, use_ai=not args.no_ai, model=args.model)
        if args.json:
            print(json.dumps({"report": rep, "answer": ans}, indent=1, default=str))
            return 0
        print(ans["headline"])
        print(f"[{ans['mode']}] {ans.get('meta', {})}")
        for t in ans["themes"]:
            print(f"  {t['contribution']:+.4f}  {t['theme']}  {', '.join(t['remark_ids'])}")
        for it in ans["items"]:
            print(f"- {it['material']} {it['description']} {it['delta']:+.4f}: {it['explanation']}")
            for q in it["quotes"]:
                print(f"    {q['id']} {q['supplier']}: \"{q['text']}\" [{q['quality']}] ({q['source']})")
        for u in ans["unexplained"]:
            print(f"! unexplained {u['material']} {u['amount']:+.4f}: {u['note']}")
        for c_ in ans["cautions"]:
            print(f"! {c_}")
        for pr in ans["problems"]:
            print(f"~ checker: {pr}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
