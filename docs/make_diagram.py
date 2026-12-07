"""Draw docs/architecture.png (needs matplotlib: pip install matplotlib). Run: python docs/make_diagram.py"""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

LEGACY, NEW, AI, STORE = "#e8ecf3", "#e3f1e6", "#fde9d9", "#fff6d6"
fig, ax = plt.subplots(figsize=(18, 9.6), dpi=110)
ax.set_xlim(0, 180)
ax.set_ylim(0, 96)
ax.axis("off")


def box(x, y, w, h, title, lines, color, edge="#334"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6,rounding_size=1.5", fc=color, ec=edge, lw=1.3))
    ax.text(x + 1.2, y + h - 2.2, title, fontsize=10.5, weight="bold", va="top")
    ax.text(x + 1.2, y + h - 6.0, "\n".join(lines), fontsize=8.6, va="top", family="DejaVu Sans")


def arrow(x1, y1, x2, y2, label="", color="#334", style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=14, color=color, lw=1.4,
                                 linestyle=ls))
    if label:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 1.2, label, fontsize=8, ha="center", color=color,
                bbox=dict(fc="white", ec="none", pad=0.6))


ax.text(2, 93.5, "Price change explainer (Scenario 1): architecture and data flow", fontsize=15, weight="bold")
ax.text(2, 89.8, "Grey = legacy system (unchanged, read only)   Green = new (this repository)   Orange = external AI service"
        "   Yellow = files the tool writes", fontsize=9.5, color="#444")

# legacy
box(2, 58, 38, 28, "Legacy SAP system (Docker)", ["SQL Server database: NOT accessed", "SAP screens MM03 / CS03 / ME13 / SE16",
                                                  "EXPORT writes files to exports/"], LEGACY)
ax.add_patch(FancyBboxPatch((4, 60), 34, 8, boxstyle="round,pad=0.3", fc="#f8d7d7", ec="#a33", lw=1))
ax.text(5, 64.3, "No database connection (rule)", fontsize=8.5, color="#a33", weight="bold")
box(2, 22, 38, 32, "exports/ (SAP downloads)", ["SAP_EXPORT_COSTED_BOM.csv  this year's cost", "SAP_EXPORT_BOM.csv",
                                                "SAP_EXPORT_PRICE_CONDITIONS.csv", "SE16_MARA.txt  materials",
                                                "SE16_LFA1.txt  vendors", "SE16_TCURR.txt  exchange rates"], LEGACY)
box(2, 2, 38, 17, "company_files/ (item manager's Excel)", ["price_lists/PriceList_<item>.xlsx", "   prices + supplier remarks",
                                                           "Old Product Bom/OldBOM_FY2025_*.xlsx", "   last year's frozen cost"], LEGACY)
arrow(21, 58, 21, 54.5, "export")

# new: readers
box(46, 50, 40, 36, "1  Read and clean (Python)", ["sap.py: paged reports, 1.000 / 0,52 / 3,45-",
                                                   "pricelists.py: 4 layouts, header detection,", "   text prices, mixed dates, yellow rows",
                                                   "oldbom.py: merged cells, FX sheet", "suppliers.py: 'Ho Chi' -> HO CHI MINH ...",
                                                   "filesafety.py: type/size/zip checks,", "   formulas never run",
                                                   "Every value keeps file / sheet / row"], NEW)
box(46, 14, 40, 32, "2  Cost, compare, attribute (code)", ["costing.py: SAP rule = average of supplier",
                                                           "   prices x SAP rate; rebuilds SAP cost exactly",
                                                           "   Excel vs SAP conflicts flagged", "compare.py: old BOM vs SAP costed BOM,",
                                                           "   MYR per item, supplier, FX, mix", "remarks.py: blank / vague / '?' /",
                                                           "   contradicts / suspicious, themes"], NEW)
arrow(40, 38, 46, 66, "read only")
arrow(40, 10, 46, 62, "read only")
arrow(66, 50, 66, 46)

box(94, 50, 42, 36, "3  Explain (explain.py)", ["build_payload: only needed fields,", "   remarks as ids R1..Rn (untrusted data)",
                                                 "prompts/explain_v1.md (versioned)", "validate: ids exist + right item + usable,",
                                                 "   numbers and quotes must be in the data", "fallback answer without AI",
                                                 "llm.py: timeout, retries, daily cap,", "   run log (tokens, time, cost)"], NEW)
arrow(86, 30, 94, 60, "report (numbers final)")
box(144, 62, 34, 24, "AI service (OpenAI API)", ["model from settings (switchable)", "receives: product, item deltas,",
                                                 "   remark text + quality", "never: key in browser, file paths,", "   vendor numbers, contact data"], AI)
arrow(136, 74, 144, 74, "JSON request")
arrow(144, 68, 136, 68, "themes + sentences")

box(94, 14, 42, 32, "4  Local web page (app.py, Flask)", ["127.0.0.1 only, CSRF token, CSP headers",
                                                          "first-run pop-up: key, folders, sample", "product list -> product report:",
                                                          "   answer, themes, items, quotes with", "   file / sheet / row, data problems,",
                                                          "   2027 outlook", "AI slow/down -> program's answer shown"], NEW)
arrow(115, 50, 115, 46)
box(144, 30, 34, 24, "Procurement user (browser)", ["chooses a product", "reads the answer", "clicks sources to check", "exports clean CSVs"], "#ffffff")
arrow(136, 34, 144, 40, "http://127.0.0.1")
box(144, 2, 34, 24, "%APPDATA%\\PriceChangeExplainer", ["settings.json (key, folders, model)", "logs/run_log.jsonl (AI calls)",
                                                         "clean_data/*.csv (cleaned tables)", "never inside the install folder"], STORE)
arrow(136, 14, 144, 14, "writes")

ax.text(46, 8.0, "Same code two ways:  from source  python -m pce serve  (settings from .env)\n"
        "installed  PriceChangeExplainer.exe (PyInstaller + Inno Setup; settings from the pop-up)", fontsize=8.2, color="#333")
Path(__file__).with_name("architecture.png").parent.mkdir(exist_ok=True)
plt.savefig(Path(__file__).with_name("architecture.png"), bbox_inches="tight")
print("written docs/architecture.png")
