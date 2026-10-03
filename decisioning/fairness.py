"""L4-09 — fairness checks (auditor role only).

This is the ONLY code in Layers 3-4 that reads protected attributes, and it
only writes aggregates (no row-level protected values leave this job):

1. Four-fifths rule on recommended actions. For each protected group, the rate
   at which open cases get
     - a hardship programme offer (A4)          — favourable
     - escalation (A7)                          — adverse
     - "wait, no contact" (A0)                  — neutral, reported
   Ratio = lowest group rate / highest group rate; < 0.8 is flagged. A4 is also
   checked within each hardship level, because hardship (not the group) is what
   should drive it.
2. Proxy check: correlation of every model feature with each protected
   attribute (numeric encoding), flagged when |r| > 0.30 — a feature that tracks
   a protected attribute closely could carry it into decisions.

Writes ops.fairness_results and governance/fairness_report.md.
Run: python -m decisioning.fairness
"""

from __future__ import annotations

import json
from datetime import datetime

import numpy as np
import pandas as pd

from features.db import REPO_ROOT, connect
from features.registry import load_registry

GROUPS = {
    "gender_code": "u.gender_code",
    "marital_status": "u.marital_status",
    "citizenship_status": "u.citizenship_status",
    "newcomer_program_flag": "u.newcomer_program_flag",
    "accessibility_needs_flag": "u.accessibility_needs_flag",
    "has_dependants": "CASE WHEN TRY_CAST(u.dependants_count AS INTEGER) > 0 THEN 'yes' ELSE 'no' END",
    "age_band (proxy)": "u.age_band",
}
ACTIONS = {"A4": "hardship programme offered", "A7": "escalated", "A0": "wait / no contact"}
MIN_GROUP = 200


def four_fifths(con) -> pd.DataFrame:
    sel = ", ".join(f"{expr} AS \"{name}\"" for name, expr in GROUPS.items())
    df = con.execute(
        f"""
        SELECT r.action, r.hardship_level,
               CASE WHEN r.current_dpd < 61 THEN 'under 61' WHEN r.current_dpd <= 90 THEN '61-90'
                    WHEN r.current_dpd <= 120 THEN '91-120' ELSE '121+' END AS dpd_band, {sel}
        FROM gold.nba_recommendations r
        LEFT JOIN src.customers u ON u.crm_customer_id = r.crm_customer_id
        WHERE NOT r.skipped_model OR r.action IN ('A0', 'A4', 'A7')
        """
    ).fetchdf()
    rows = []
    for g in GROUPS:
        d = df.dropna(subset=[g])
        for a, label in ACTIONS.items():
            for scope, sub in [("all open cases", d)] + (
                [(f"hardship = {h}", d[d.hardship_level == h]) for h in ("none", "possible", "clear")] if a == "A4"
                else [(f"DPD {b}, no hardship", d[(d.dpd_band == b) & (d.hardship_level == "none")])
                      for b in ("61-90", "91-120", "121+")] if a == "A7" else []
            ):
                rates = sub.groupby(g).apply(lambda x: pd.Series({"n": len(x), "rate": (x.action == a).mean()}),
                                             include_groups=False)
                rates = rates[rates.n >= MIN_GROUP]
                if len(rates) < 2 or rates.rate.max() == 0:
                    continue
                ratio = rates.rate.min() / rates.rate.max()
                rows.append({
                    "attribute": g, "action": a, "outcome": label, "scope": scope,
                    "groups": int(len(rates)),
                    "min_rate": float(rates.rate.min()), "max_rate": float(rates.rate.max()),
                    "lowest_group": str(rates.rate.idxmin()), "highest_group": str(rates.rate.idxmax()),
                    "ratio": float(ratio), "passes_four_fifths": bool(ratio >= 0.8),
                })
    return pd.DataFrame(rows)


def proxy_check(con, sample: int = 60000) -> pd.DataFrame:
    feats = [f for g in load_registry() for f in g.features if f.dtype != "category"]
    cols = ", ".join(f"f.{f.name}" for f in feats)
    df = con.execute(
        f"""
        SELECT {cols},
               (u.gender_code = 'F')::INTEGER                                 AS gender_f,
               (u.marital_status IN ('married', 'common_law'))::INTEGER      AS married_or_cl,
               (u.citizenship_status <> 'citizen')::INTEGER                  AS non_citizen,
               TRY_CAST(u.newcomer_program_flag AS BOOLEAN)::INTEGER          AS newcomer,
               TRY_CAST(u.accessibility_needs_flag AS BOOLEAN)::INTEGER       AS accessibility,
               (TRY_CAST(u.dependants_count AS INTEGER) > 0)::INTEGER         AS has_dependants,
               TRY_CAST(u.age AS INTEGER)                                     AS age
        FROM features.offline_case f
        JOIN src.customers u ON u.crm_customer_id = f.crm_customer_id
        USING SAMPLE {sample} ROWS
        """
    ).fetchdf()
    prot = ["gender_f", "married_or_cl", "non_citizen", "newcomer", "accessibility", "has_dependants", "age"]
    rows = []
    for f in feats:
        x = pd.to_numeric(df[f.name], errors="coerce")
        for p in prot:
            y = pd.to_numeric(df[p], errors="coerce")
            m = x.notna() & y.notna()
            if m.sum() < 500 or x[m].std() == 0 or y[m].std() == 0:
                continue
            r = float(np.corrcoef(x[m], y[m])[0, 1])
            rows.append({"feature": f.name, "protected": p, "corr": r, "flag": abs(r) > 0.30})
    return pd.DataFrame(rows).sort_values("corr", key=lambda s: -s.abs())


def write_report(ff: pd.DataFrame, px: pd.DataFrame, run_at: str) -> str:
    fails = ff[~ff.passes_four_fifths]
    lines = [
        "# Fairness report (L4-09)",
        "",
        f"Generated by `python -m decisioning.fairness` on {run_at} (auditor job; aggregates only). "
        "Protected attributes are never model features or rule inputs (`features/registry.py` refuses them); "
        "this job reads them only to test the outcomes.",
        "",
        "## 1. Four-fifths rule on recommended actions (open cases)",
        "",
        f"{len(ff)} checks, **{int(ff.passes_four_fifths.sum())} pass**, {len(fails)} below 0.8 "
        f"({int((fails.scope == 'all open cases').sum())} on raw totals across all open cases, "
        f"{int((fails.scope != 'all open cases').sum())} within like-for-like scopes — same hardship level, or same "
        "days-past-due band without hardship). A raw-total gap that closes within scope is explained by need or "
        "delinquency, which are the inputs the policy is meant to follow.",
        "",
        "| attribute | action | scope | lowest group (rate) | highest group (rate) | ratio | ≥ 0.8 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in ff.itertuples():
        lines.append(f"| {r.attribute} | {r.action} {r.outcome} | {r.scope} | {r.lowest_group} ({r.min_rate:.1%}) | "
                     f"{r.highest_group} ({r.max_rate:.1%}) | {r.ratio:.2f} | {'yes' if r.passes_four_fifths else '**no**'} |")
    lines += [
        "",
    ]
    scoped = fails[fails.scope != "all open cases"]
    if len(scoped):
        lines += ["**Gaps that remain within a like-for-like scope (open findings, reviewed by model risk):**", ""]
        for r in scoped.itertuples():
            lines.append(
                f"- {r.attribute} · {r.action} {r.outcome} · {r.scope}: {r.lowest_group} {r.min_rate:.1%} vs "
                f"{r.highest_group} {r.max_rate:.1%} (ratio {r.ratio:.2f}). "
                + ("Mitigation: every escalation needs a team lead's approval in the app (human decision, logged in "
                   "`ops.decision_log`); likely driver is a thinner credit / income history lowering the cure score — "
                   "tracked monthly, and the live champion-challenger test reports this ratio as a guardrail."
                   if r.action == "A7" else
                   "Mitigation: reviewed by model risk before go-live; tracked monthly.")
            )
        lines.append("")
    lines += [
        "## 2. Proxy check — model features vs protected attributes",
        "",
        f"Largest correlations on a 60,000-row sample; |r| > 0.30 is flagged. Flagged: {int(px.flag.sum())}.",
        "",
        "| feature | protected attribute | r |",
        "|---|---|---|",
    ]
    lines += [f"| {r.feature} | {r.protected} | {r.corr:+.3f}{' ⚠' if r.flag else ''} |" for r in px.head(12).itertuples()]
    lines += [
        "",
        "## 3. Reading and mitigations",
        "",
        "- Any action ratio below 0.8 is reviewed by checking it within hardship level: hardship programmes should follow "
        "hardship, so a gap that disappears within level is explained by need, not by the group.",
        "- Escalation (A7) gaps are checked within days-past-due bands, the input the escalation rule uses.",
        "- A flagged proxy feature would be removed from the registry or replaced; none is used as a rule input.",
        "- Vulnerability and language only route a case (certified agent, French team); they never change the action "
        "(`tests/test_rules.py::test_vulnerability_routes_but_never_changes_the_action`).",
        "- Re-run monthly and on every model version; results go to the Trust page (auditor role only).",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    con = connect()
    run_at = datetime.now().isoformat(timespec="seconds")
    ff = four_fifths(con)
    px = proxy_check(con)
    con.execute("CREATE TABLE IF NOT EXISTS ops.fairness_results (run_at TIMESTAMP, check_type VARCHAR, result_json VARCHAR)")
    con.execute("INSERT INTO ops.fairness_results VALUES (?, 'four_fifths', ?)", [run_at, ff.to_json(orient="records")])
    con.execute("INSERT INTO ops.fairness_results VALUES (?, 'proxy', ?)", [run_at, px.head(50).to_json(orient="records")])
    md = write_report(ff, px, run_at)
    (REPO_ROOT / "governance" / "fairness_report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
