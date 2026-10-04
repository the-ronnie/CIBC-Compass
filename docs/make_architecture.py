"""Builds docs/architecture_detailed.png and .pdf, the detailed matplotlib view — GOV-03 (owner: Divyansh).

The main diagram, docs/architecture.png / .pdf, is the PlantUML version (docs/architecture.puml, Rohan's call, Sun 18:05).
This script writes to its own file names so it can never overwrite it.

    python docs/make_architecture.py

Kept as a script so the diagram can be regenerated when the design changes
(it must match what we built: PROJECT_PLAN.md section 4, changes C3-C9). Every
text block is checked against its box after rendering; the script prints a
warning for anything that overflows, so a label cannot silently spill.

Visual language: one colour per layer; ORANGE = a human reviews or approves;
RED = hardship routing; solid arrow = data flow; dashed = write-back/feedback.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parent

PAPER, INK, MUTED, EDGE = "#FBFAF6", "#1E2A32", "#5B6770", "#AEB6BC"
SRC, L1, L2, L3, L4, APP, PLAT = "#6B7280", "#35566F", "#2E7770", "#68793A", "#7B4A68", "#2F3A45", "#4B5563"
HUMAN, HUMAN_BG = "#D9731A", "#FCEBDC"
HARD, HARD_BG = "#B4373A", "#F8E3E2"

_have = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = next(f for f in ("Segoe UI", "Calibri", "Arial", "DejaVu Sans") if f in _have)

fig, ax = plt.subplots(figsize=(24, 13.5))
ax.set_xlim(0, 240)
ax.set_ylim(0, 135)
ax.axis("off")
fig.patch.set_facecolor(PAPER)
fig.subplots_adjust(0, 0, 1, 1)

_checks: list = []  # (text artist, (x0, y0, x1, y1), label)
_boxes: list = []   # (x, y, w, h, label)
_cols: list = []    # (x, y, w, h)
_pairs: list = []   # (title artist, sub artist, label) must not overlap


def _lines(x, y, w, h, text, fs, color, align="left", pad=1.1, bold_first=True):
    rows = text.split("\n")
    lead = fs * 1.38 / 7.2  # line height in data units (1 unit = 0.1in = 7.2pt)
    for i, row in enumerate(rows):
        yy = y + h / 2 + ((len(rows) - 1) / 2 - i) * lead
        xx = x + pad if align == "left" else x + w / 2
        t = ax.text(xx, yy, row, fontsize=fs, color=color, ha=align, va="center", zorder=5,
                    fontweight="bold" if (i == 0 and bold_first and len(rows) > 1) else "normal")
        _checks.append((t, (x + 0.3, y + 0.3, x + w - 0.3, y + h - 0.3), row[:38]))


def box(x, y, w, h, text, *, fc="white", ec=EDGE, lw=1.0, fs=9.8, color=INK, align="left", bold_first=True):
    _boxes.append((x, y, w, h, text.split("\n")[0][:30]))
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.7",
                                fc=fc, ec=ec, lw=lw, zorder=2))
    _lines(x, y, w, h, text, fs, color, align, bold_first=bold_first)


def column(x, y, w, h, title, color, sub=None):
    _cols.append((x, y, w, h))
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.0",
                                fc="#F2F0EA", ec=color, lw=1.4, zorder=1))
    ax.add_patch(FancyBboxPatch((x, y + h - 5), w, 5, boxstyle="round,pad=0,rounding_size=1.0",
                                fc=color, ec=color, lw=1.4, zorder=3))
    t = ax.text(x + 1.4, y + h - 2.5, title, fontsize=12, color="white", fontweight="bold",
                ha="left", va="center", zorder=6)
    _checks.append((t, (x, y + h - 5, x + w, y + h), "header " + title[:24]))
    if sub:
        u = ax.text(x + w - 1.2, y + h - 2.5, sub, fontsize=8.5, color="#E4EAEE", style="italic",
                    ha="right", va="center", zorder=6)
        _checks.append((u, (x, y + h - 5, x + w, y + h), "sub " + sub[:24]))
        _pairs.append((t, u, title[:24]))


def arrow(x1, y1, x2, y2, color=INK, lw=1.5, ls="-", ms=10):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=ms,
                                 color=color, lw=lw, linestyle=ls, zorder=7, shrinkA=0, shrinkB=0))


def elbow(points, color=INK, lw=1.5, ls="-", ms=10):
    xs, ys = zip(*points[:-1])
    ax.add_line(Line2D(xs, ys, color=color, lw=lw, linestyle=ls, zorder=7, solid_capstyle="butt"))
    arrow(*points[-2], *points[-1], color=color, lw=lw, ls=ls, ms=ms)


def badge(x, y, label="H"):
    ax.add_patch(Circle((x, y), 1.35, fc=HUMAN, ec="white", lw=1.2, zorder=9))
    ax.text(x, y - 0.05, label, fontsize=7.5, color="white", fontweight="bold", ha="center", va="center", zorder=10)


# ------------------------------------------------------------------ title + legend
ax.text(3, 131.2, "Compass Collections 360", fontsize=30, fontweight="bold", color=INK, va="center")
ax.text(3, 126.6, "Hardship-aware next best action for collections agents  ·  Team Richie Rich  ·  "
        "Maple Bank synthetic data, snapshot 28 Sep 2026", fontsize=13, color=MUTED, va="center")

lx = 142
badge(lx, 131.5)
ax.text(lx + 2.4, 131.5, "a person reviews or approves", fontsize=12.5, color=INK, va="center")
arrow(lx - 1.2, 127.6, lx + 2.6, 127.6, color=HARD, lw=2.2, ms=9)
ax.text(lx + 4.2, 127.6, "hardship routing", fontsize=12.5, color=INK, va="center")
arrow(lx + 46, 131.5, lx + 50, 131.5, color=INK, lw=1.5, ms=9)
ax.text(lx + 51.6, 131.5, "data flow", fontsize=12.5, color=INK, va="center")
arrow(lx + 46, 127.6, lx + 50, 127.6, color=MUTED, lw=1.5, ls=(0, (3, 2)), ms=9)
ax.text(lx + 51.6, 127.6, "write-back / feedback", fontsize=12.5, color=INK, va="center")

# ------------------------------------------------------------------ sources (A)
column(3, 26, 28, 96, "SOURCES", SRC)
src = [
    ("CRM", "crm_customer_id · 1.02M records"),
    ("Cards", "src_customer_ref"),
    ("Lending", "src_customer_ref"),
    ("Core banking", "10-digit CIF · deposits, bureau"),
    ("Collections", "cases, contacts, promises"),
    ("Text", "agent notes · call transcripts"),
    ("Reference documents", "policy, scripts, incidents"),
]
src_y = []
for i, (a, b) in enumerate(src):
    y0 = 106.0 - i * 12.2
    src_y.append(y0)
    box(4.5, y0, 25, 10, f"{a}\n{b}", fs=9.8)
ax.text(17, 28.8, "31 tables · 5 customer keys\nno shared customer ID · voice cut (C7)", fontsize=8,
        color=MUTED, ha="center", va="center", style="italic")
for y0 in src_y[:6]:  # collector into Layer 1
    ax.add_line(Line2D([29.5, 33.4], [y0 + 5, y0 + 5], color=MUTED, lw=1.0, zorder=6))
ax.add_line(Line2D([33.4, 33.4], [src_y[5] + 5, src_y[0] + 5], color=MUTED, lw=1.0, zorder=6))
arrow(33.4, src_y[0] + 5, 36, src_y[0] + 5, color=INK)

# ------------------------------------------------------------------ Layer 1 (B)
column(36, 71, 50, 51, "LAYER 1 · DATA PRODUCT FACTORY", L1, "SQL files + Python runner (C5)")
b_h, b_gap, b_top = 9.6, 1.9, 116.0
B = [b_top - i * (b_h + b_gap) - b_h for i in range(4)]
box(37.3, B[0], 47.4, b_h, "raw → curated\nraw: 31 tables as delivered + batch_id, record_hash\n"
    "curated: typed, deduped, rejects quarantined with a reason", fs=10.2)
box(37.3, B[1], 47.4, b_h, "Data-quality checks as code → ops.dq_results\n"
    "duplicates · bad dates · orphan keys · ID mismatch · drift", fs=10.2)
box(37.3, B[2], 47.4, b_h, "Identity matching → gold.identity_links + confidence\n"
    "1) exact keys, checked  2) Splink: ≥0.95 link, 0.80–0.95 review\n"
    "3) clusters validated pair by pair; joint holders linked, not merged", fs=10.2, ec=HUMAN, lw=1.7, fc=HUMAN_BG)
badge(84.3, B[2] + b_h - 0.3)
box(37.3, B[3], 47.4, b_h, "gold.c360_customer · one golden_id per person\n"
    "gate runs Q1–Q9 from DC-COLL-360; a failing build is blocked\nschema drift alone waits for a person to approve",
    fs=10.2, ec=HUMAN, lw=1.7, fc=HUMAN_BG)
badge(84.3, B[3] + b_h - 0.3)
for i in range(3):
    arrow(61, B[i] - 0.05, 61, B[i + 1] + b_h + 0.05, ms=7, lw=1.2)

# ------------------------------------------------------------------ Layer 3 (C)
column(91, 71, 50, 51, "LAYER 3 · FEATURE STORE", L3, "in-repo registry, no Feast (C4)")
c_h, c_gap, c_top = 7.6, 1.5, 116.0
C = [c_top - i * (c_h + c_gap) - c_h for i in range(5)]
box(92.3, C[0], 47.4, c_h, "Registry · features/registry.yaml\none SQL file per feature group;\n"
    "the loader refuses protected columns and proxies", fs=10.2)
box(92.3, C[1], 47.4, c_h, "Structured features, one definition\noffline (point-in-time) + online latest-value tables;\n"
    "parity test: offline recompute equals online", fs=10.2)
box(92.3, C[2], 47.4, c_h, "Text features, measured against human labels\n"
    "notes: TF-IDF + logistic regression on the 500 labels, no LLM (C6)\n"
    "transcripts: rules, LLM only where unsure; evidence = the exact turn", fs=10.2)
box(92.3, C[3], 47.4, c_h, "Hardship radar: none / possible / clear, with evidence\n"
    "contradiction detector: text vs income disagree → human\nwrites the result back into the C360",
    fs=10.2, ec=HARD, lw=1.9, fc=HARD_BG)
badge(138.4, C[3] + c_h - 0.3)
box(92.3, C[4], 47.4, c_h, "Drift and catalogue\nPSI per feature · feature, source, version, freshness", fs=10.2)
for i in range(4):
    arrow(116, C[i] - 0.05, 116, C[i + 1] + c_h + 0.05, ms=6.5, lw=1.1)

# ------------------------------------------------------------------ Layer 4 (D)
column(146, 71, 50, 51, "LAYER 4 · MODELS AND DECISIONING", L4)
D = [c_top - i * (c_h + c_gap) - c_h for i in range(5)]
box(147.3, D[0], 47.4, c_h, "Rules first, no AI\nearly exits: dispute, insolvency, deceased, do-not-call\n"
    "guardrails: consent · permitted hours · 7-day contact cap", fs=10.2)
box(147.3, D[1], 47.4, c_h, "Models: calibrated LightGBM\ncure in 30 days by action · promise-break · contact by slot\n"
    "uplift if test_cell randomised, else IPW (observational)", fs=10.2)
box(147.3, D[2], 47.4, c_h, "Optimiser\nvalue = cure uplift × overdue − channel cost − fatigue\n"
    "hardship possible or clear forces A4 (or A0 plus a human)", fs=10.2, ec=HARD, lw=1.9, fc=HARD_BG)
box(147.3, D[3], 47.4, c_h, "Explanations\nSHAP top 3 → plain English; guardrails; why runner-up lost\n"
    "fact-check rejects unsupported claims, template fallback", fs=10.2)
box(147.3, D[4], 47.4, c_h, "gold.nba_recommendations + gold.compass_model_scores\n"
    "action · channel · slot · reasons · hardship level · evidence", fs=10.2)
for i in range(4):
    arrow(171, D[i] - 0.05, 171, D[i + 1] + c_h + 0.05, ms=6.5, lw=1.1)

# ------------------------------------------------------------------ Layer 2 (bottom row)
column(36, 26, 160, 42, "LAYER 2 · INSIGHT AND NLP (ASK)", L2, "one code path for the app and the benchmark")
pw, pg, px0, py, ph = 29.0, 3.1, 37.3, 47, 12
steps = [
    "Pre-check, rules only\nprotected attributes, bulk PII,\nactions on a customer → refuse",
    "Router (LLM)\nmetric · ranking · drivers\npolicy · customer · refuse",
    "Planner → compiler\nLLM writes a JSON plan;\ncompiler writes the SQL, no AI",
    "SQL guard (sqlglot)\nSELECT only · role allow-list\nprotected columns blocked · LIMIT",
    "Answerer\nevery number must match a row;\nanswer + SQL + as-of + caveats",
]
for i, txt in enumerate(steps):
    box(px0 + i * (pw + pg), py, pw, ph, txt, fs=9.8)
    if i:
        arrow(px0 + i * (pw + pg) - pg + 0.1, py + ph / 2, px0 + i * (pw + pg) - 0.1, py + ph / 2, ms=8, lw=1.3)
qw, qg, qy, qh = 37.3, 2.7, 29.5, 12.5
extras = [
    "Policy RAG\ncurrent versions only; cites document\nand section; English and French",
    "Customer search\nnotes and transcripts for one golden_id;\nPII-masked; cites the exact turn",
    "Refusals\nevery refusal gives a reason and a safe\nalternative → ops.audit_log",
    "Reads our own output\nnba_recommendations and\ncompass_model_scores are queryable",
]
for i, txt in enumerate(extras):
    box(px0 + i * (qw + qg), qy, qw, qh, txt, fs=9.8)

# ------------------------------------------------------------------ App (E)
column(201, 26, 36, 96, "APP · ONE STREAMLIT APP (C9)", APP)
box(202.3, 104, 33.4, 12, "Python modules called directly,\nno separate API\nrole switcher · PII masked by role\nagents see only their own cases",
    fs=9.8, bold_first=False)
box(202.3, 89, 33.4, 10, "Hardship and conflict queue\ntext vs income conflicts and routed\ncases need a hardship specialist",
    fs=9.8, ec=HARD, lw=1.9, fc=HARD_BG)
badge(234.2, 98.7)
box(202.3, 71.5, 33.4, 15.5, "Case queue: human review\napprove, modify or override every\naction; a reason is mandatory\n→ ops.decision_log. Tier by what is\noffered: A4 its programme's, A6 / A7\na team lead; consented channels only",
    fs=9.8, ec=HUMAN, lw=1.9, fc=HUMAN_BG)
badge(234.2, 86.7)
box(202.3, 59.5, 33.4, 8, "Review queues\nidentity pairs · hardship · conflicts\nboth sides shown side by side", fs=9.8, ec=HUMAN, lw=1.7, fc=HUMAN_BG)
badge(234.2, 67.2)
box(202.3, 48, 33.4, 10, "Ask\nunderstood-as chips · SQL panel\nrefusals shown with the reason", fs=9.8)
box(202.3, 38, 33.4, 8.5, "Customer 360\ncontact rules first · sources · products\nonly customers in your own queue", fs=9.8)
box(202.3, 27.5, 33.4, 9, "Trust\nhuman review · guardrails · model cards\nfairness · benchmark · DQ · LLM cost", fs=9.8)

# ------------------------------------------------------------------ flows between columns
arrow(86, 111.5, 91, 111.5)                                   # curated / gold -> features
arrow(141, 103.1, 146, 103.1)                                 # features -> models
elbow([(141, C[3] + c_h / 2), (143.5, C[3] + c_h / 2), (143.5, D[2] + c_h / 2), (146, D[2] + c_h / 2)],
      color=HARD, lw=2.3, ms=10)                              # hardship radar -> optimiser
elbow([(91, C[3] + c_h / 2), (88.5, C[3] + c_h / 2), (88.5, B[3] + b_h / 2), (86, B[3] + b_h / 2)],
      color=HARD, lw=1.8, ls=(0, (3, 2)), ms=9)               # radar -> C360 write-back
arrow(196, D[2] + c_h / 2, 201, D[2] + c_h / 2, color=HARD, lw=2.3)   # optimiser -> vulnerable queue
arrow(196, D[4] + c_h / 2, 201, D[4] + c_h / 2)               # recommendations -> case queue
arrow(61, 71, 61, 68.2)                                       # C360 -> Layer 2
arrow(171, 71, 171, 68.2, color=MUTED, ls=(0, (3, 2)))        # scores -> Layer 2 (read back)
arrow(31, src_y[6] + 5, 37.4, src_y[6] + 5)                   # documents -> RAG
arrow(196, 53, 201, 53)                                       # Ask -> app

# ------------------------------------------------------------------ shared platform
ax.text(3, 19.2, "SHARED PLATFORM", fontsize=11, fontweight="bold", color=PLAT, va="center")
plat = [
    "DuckDB · data/compass.duckdb\nschemas raw · curated · gold · features · ops\neach laptop builds its own with make",
    "LLM gateway (C3)\nPII masked by regex before any call\n(Presidio hook exists, not installed)\nhosted LLM, provider set in .env\nevery call logged to ops.llm_calls; budget cap",
    "Config as contract\nprotected_columns.yaml · roles.yaml\nsettings.yaml: thresholds and dates",
    "Governance\ndata contract · DQ report · match report\nmodel cards · fairness check (auditor only)",
    "Benchmark\nsame code path as Ask → answers CSV\nno hand edits, scored on the dev answers",
]
for i, txt in enumerate(plat):
    box(3 + i * 47.5, 3.6, 44, 12.4, txt, fs=9.8, ec=PLAT, lw=1.2)

ax.text(3, 1.0, "Design changes shown: C3 rule-based PII masking before a hosted LLM · C4 in-repo feature registry · C5 SQL files, no dbt · "
        "C6 notes classifier trained on the public labels, no LLM labelling (free-tier quota) · C7 voice cut · C8 own contract gate · C9 one Streamlit app.",
        fontsize=9, color=MUTED, va="center")

# ------------------------------------------------------------------ overflow check + save
fig.canvas.draw()
renderer = fig.canvas.get_renderer()
inv = ax.transData.inverted()
overflow = 0
for art, (x0, y0, x1, y1), label in _checks:
    bb = art.get_window_extent(renderer).transformed(inv)
    if bb.x0 < x0 - 0.05 or bb.x1 > x1 + 0.05 or bb.y0 < y0 - 0.05 or bb.y1 > y1 + 0.05:
        overflow += 1
        print(f"OVERFLOW  [{label}]  text x {bb.x0:.1f}-{bb.x1:.1f} (box {x0:.1f}-{x1:.1f}), "
              f"y {bb.y0:.1f}-{bb.y1:.1f} (box {y0:.1f}-{y1:.1f})")
for (bx, by, bw, bh, label) in _boxes:
    for (cx, cy, cw, ch) in _cols:
        if cx <= bx + bw / 2 <= cx + cw and cy <= by + bh / 2 <= cy + ch:
            if bx < cx - 0.01 or by < cy - 0.01 or bx + bw > cx + cw + 0.01 or by + bh > cy + ch + 0.01:
                overflow += 1
                print(f"OUTSIDE COLUMN  [{label}]  box x {bx:.1f}-{bx + bw:.1f} vs column {cx:.1f}-{cx + cw:.1f}")
for t, u, label in _pairs:
    tb = t.get_window_extent(renderer).transformed(inv)
    ub = u.get_window_extent(renderer).transformed(inv)
    if tb.x1 + 1.0 > ub.x0:
        overflow += 1
        print(f"HEADER CLASH  [{label}]  title ends {tb.x1:.1f}, caption starts {ub.x0:.1f}")
print(f"{len(_checks)} text blocks + {len(_boxes)} boxes checked, {overflow} problem(s)")

fig.savefig(OUT / "architecture_detailed.png", dpi=150, facecolor=PAPER)
fig.savefig(OUT / "architecture_detailed.pdf", facecolor=PAPER)
print("wrote docs/architecture_detailed.png and docs/architecture_detailed.pdf")
