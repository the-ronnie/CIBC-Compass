"""Draws docs/demo_assets/lin_wei_as_delivered.png: the demo persona's six records exactly as each source system
delivered them (values from docs/demo_script.md, "Her records as delivered"). Used as a cut-in in act 2 of the video,
because the app shows how the records were linked, not the raw values. Run: python docs/demo_assets/make_records_card.py
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = Path(__file__).with_name("lin_wei_as_delivered.png")
RED, BURGUNDY, INK, MUTED, LINE, PANEL = "#A6192E", "#7A1C2E", "#2B2826", "#6B6461", "#E3DDDA", "#F6F4F3"
HEAD = ["System", "Key", "Name", "Date of birth", "Phone", "Note"]
ROWS = [
    ["CRM", "LIW-2445", "Lin D Wei", "1984-07-16", "587.429.7965", "postal T9K1G9"],
    ["CRM (duplicate)", "LIW-4805", "Lin D Wei", "1984-07-16", "(587) 429-7965", "same national-ID hash"],
    ["Cards", "CX8585246", "LIN WEI", "16-07-1984", "587429xxx65", "masked phone, day-first date"],
    ["Lending (3 loans)", "B48185346", "Lin Wei", "1984/07/16", "+1 (587) 429 7965", ""],
    ["Core banking", "6964385 / 0006964385", "WEI L D", "19840716", "", "leading zeros lost on one account"],
    ["Bureau", "on her CIF", "WEI, LIN DESIREE", "", "", "postal inside the address line"],
]
WIDTHS = [0.15, 0.17, 0.16, 0.12, 0.15, 0.25]

fig = plt.figure(figsize=(13.33, 5.2), dpi=150)
fig.patch.set_facecolor("white")
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
ax.text(0.04, 0.9, "One customer, six records, five systems", fontsize=22, fontweight="bold", color=INK, va="center")
ax.text(0.04, 0.82, "Lin Wei as each system delivered her: no shared ID, every field formatted differently",
        fontsize=13, color=MUTED, va="center")
top, row_h, x0 = 0.72, 0.095, 0.04
xs = [x0]
for w in WIDTHS[:-1]:
    xs.append(xs[-1] + w * 0.92)
ax.add_patch(plt.Rectangle((x0 - 0.01, top - row_h * 0.62), 0.94, row_h, color=BURGUNDY, lw=0))
for x, h in zip(xs, HEAD):
    ax.text(x, top - 0.012, h, color="white", fontsize=12, fontweight="bold", va="center")
for i, r in enumerate(ROWS, 1):
    y = top - i * row_h
    if i % 2 == 0:
        ax.add_patch(plt.Rectangle((x0 - 0.01, y - row_h * 0.62), 0.94, row_h, color=PANEL, lw=0))
    for j, (x, v) in enumerate(zip(xs, r)):
        weight = "bold" if j == 2 else "normal"
        color = RED if (j in (2, 3, 4) and i == 3) or (j == 1 and i == 5) else INK
        ax.text(x, y - 0.012, v, color=color, fontsize=12, va="center", fontweight=weight, family="DejaVu Sans")
ax.plot([x0 - 0.01, 0.93], [top - len(ROWS) * row_h - row_h * 0.62] * 2, color=LINE, lw=1)
ax.text(0.04, 0.035, "Compass links all six into golden ID G4C977800344; the card only through probabilistic matching.",
        fontsize=12, color=BURGUNDY, va="center", fontweight="bold")
fig.savefig(OUT, facecolor="white")
print("wrote", OUT)
