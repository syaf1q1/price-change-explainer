"""Draw docs/flow.png, the "How it works" picture in README.md (needs matplotlib). Run: python docs/make_flow.py"""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

LEGACY, NEW, AI, OUT = "#e8ecf3", "#e3f1e6", "#fde9d9", "#fff6d6"
fig, ax = plt.subplots(figsize=(18, 6.4), dpi=110)
ax.set_xlim(0, 180)
ax.set_ylim(0, 64)
ax.axis("off")


def box(x, y, w, h, title, lines, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6,rounding_size=1.5", fc=color, ec="#334", lw=1.3))
    ax.text(x + 1.0, y + h - 1.8, title, fontsize=10.5, weight="bold", va="top")
    ax.text(x + 1.0, y + h - 7.4, "\n".join(lines), fontsize=8.8, va="top", linespacing=1.45)


def arrow(x1, y1, x2, y2):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=16, color="#334", lw=1.5))


ax.text(1, 61, "Price change explainer (Scenario 1): how one question is answered", fontsize=15, weight="bold")
ax.text(1, 57.2, "Grey = legacy files (read only, never changed)   Green = this program   Orange = AI service"
        "   Yellow = the answer", fontsize=9.5, color="#444")

box(1, 30, 22, 20, "SAP export files", ["costed BOM, BOM,", "prices, exchange", "rates, materials,", "vendors"], LEGACY)
box(1, 4, 22, 20, "Company Excel files", ["price lists with", "supplier remarks,", "old product BOM", "sheets"], LEGACY)
steps = [
    ("1. Read and clean", ["per 1/100/1000,", "currencies, SAP", "number formats,", "dates: in code"], NEW),
    ("2. Compare", ["rebuild SAP's cost,", "compare with last", "year's BOM, MYR", "per item"], NEW),
    ("3. Check remarks", ["blank, vague,", "contradicting or", "\"?\" remarks are", "flagged, not used"], NEW),
    ("4. AI groups", ["usable remarks", "into themes;", "only relevant rows", "are sent"], AI),
    ("5. Check the AI", ["every cited remark", "must exist; if AI", "fails: answer", "without AI"], NEW),
    ("Answer", ["themes with MYR,", "unexplained part,", "supplier's words +", "file, sheet, row"], OUT),
]
x = 29
for i, (title, lines, color) in enumerate(steps):
    box(x, 17, 21, 22, title, lines, color)
    if i:
        arrow(x - 4.6, 28, x - 0.8, 28)
    x += 25.2
arrow(23.8, 40, 28.2, 31)
arrow(23.8, 14, 28.2, 25)

out = Path(__file__).with_name("flow.png")
fig.savefig(out, bbox_inches="tight", facecolor="white")
print(out)
