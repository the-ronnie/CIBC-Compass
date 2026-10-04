"""Data layer for the Reviews page — APP-06 (owner: Divyansh). No Streamlit, so it is testable.

The contradiction detector (features/hardship_radar.py, L3-07) compares what a
customer SAID (calls, agent notes, contacts, the case record) with what their
MONEY shows (payroll credits, deposits). When the two disagree it sets
`signal_conflict` and a person has to decide which to trust. This module joins
the radar to the recommendation and turns its raw values into the plain-English
"both sides" a reviewer reads. It shows structured values and evidence ids
only, never free text from a call or a note (those can hold personal details).
"""

from __future__ import annotations

import duckdb
import pandas as pd

from app.masking import scope_sql

CONFLICT_TEXT = {
    "text_hardship_income_stable": (
        "The customer says they have lost income (job loss, reduced pay or waiting for EI), "
        "but their payroll is steady. Either the hardship is real and not yet visible in the money, "
        "or the money is the better guide."
    ),
    "income_drop_not_disclosed": (
        "Their payroll stopped or fell by about half, but a recent call recorded no hardship. "
        "They may not have said so yet; a person should ask before treating this as ordinary arrears."
    ),
}

CONFLICT_SHORT = {
    "text_hardship_income_stable": "Said hardship, income steady",
    "income_drop_not_disclosed": "Income dropped, not disclosed",
}


def conflict_label(kind) -> str:
    """Short name of a contradiction type for tables and filters."""
    return CONFLICT_SHORT.get(kind, str(kind).replace("_", " ").capitalize()) if kind else ""


EVIDENCE_KINDS = {
    "call": "Call transcript",
    "note": "Agent note",
    "contact": "Contact record",
    "case": "Case record",
    "income": "Income data",
    "deposit": "Deposit data",
}


def table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    ).fetchone()
    return bool(row and row[0])


def load_hardship_cases(
    con: duckdb.DuckDBPyConnection | None, role: str | None = None, user: dict | None = None
) -> pd.DataFrame | None:
    """features.hardship_radar joined to today's recommendation (action, approver, who it is assigned to).
    None when either table isn't built yet. With `role`, only that role's rows are fetched (speed only):
    pass the result through masking.protect() either way."""
    if con is None or not (table_exists(con, "features", "hardship_radar") and table_exists(con, "gold", "nba_recommendations")):
        return None
    cols = {r[0] for r in con.execute("DESCRIBE gold.nba_recommendations").fetchall()}
    wanted = [c for c in (
        "recommendation_id", "assigned_agent_id", "assigned_team", "action", "action_name", "channel", "value_cad",
        "approver_level", "route_to", "reason_summary", "current_bucket", "total_overdue",
    ) if c in cols]
    sel = ", ".join(f"n.{c}" for c in wanted)
    has_log = "recommendation_id" in cols and table_exists(con, "ops", "decision_log")
    log_cols = "d.decision AS decision, d.user_id AS decided_by" if has_log else "NULL AS decision, NULL AS decided_by"
    log_join = "LEFT JOIN ops.decision_log d ON d.recommendation_id = n.recommendation_id" if has_log else ""
    where = "(r.hardship_level IN ('possible', 'clear') OR coalesce(r.signal_conflict, false))"
    params: list = []
    if role is not None:
        cond, params = scope_sql(role, user, "n", available=cols)
        if cond:
            where += f" AND {cond}"
    return con.execute(
        f"""SELECT r.case_id, r.crm_customer_id, r.hardship_level, r.text_level, r.income_level, r.hardship_reason,
                   r.conflict_type, coalesce(r.signal_conflict, false) AS signal_conflict, r.evidence_ids,
                   r.payroll_change_pct, r.deposit_payroll_change_pct, r.payroll_missed, r.ei_deposit,
                   {sel}, {log_cols}
            FROM features.hardship_radar r
            JOIN gold.nba_recommendations n USING (case_id)
            {log_join}
            WHERE {where}
            ORDER BY coalesce(n.value_cad, 0) DESC""",
        params,
    ).df()


def describe_evidence(evidence_ids) -> list[str]:
    """['call:1234#5', 'income:salary_credit_history'] -> ['Call transcript 1234, turn 5', 'Income data: salary credit history']."""
    if evidence_ids is None:
        return []
    try:
        items = list(evidence_ids)
    except TypeError:
        return []
    out = []
    for raw in items:
        kind, _, rest = str(raw).partition(":")
        label = EVIDENCE_KINDS.get(kind)
        if label is None:
            out.append(str(raw))
        elif kind == "call" and "#" in rest:
            tid, _, turn = rest.partition("#")
            out.append(f"{label} {tid}, turn {turn}" if turn not in ("", "?") else f"{label} {tid}")
        elif kind == "case":
            out.append(f"{label} {rest}")
        elif kind in ("income", "deposit"):
            out.append(f"{label}: {rest.replace('_', ' ')}")
        else:
            out.append(f"{label} {rest}")
    return out


def _num(v):
    return None if v is None or pd.isna(v) else float(v)


def describe_money(row) -> list[str]:
    """What the customer's income shows, as plain sentences (empty when there is no income data)."""
    out = []
    pay = _num(row.get("payroll_change_pct"))
    dep = _num(row.get("deposit_payroll_change_pct"))
    change = pay if pay is not None else dep
    if change is not None:
        if change <= -0.05:
            out.append(f"Last month's payroll was {abs(change):.0%} lower than the three months before.")
        elif change >= 0.05:
            out.append(f"Last month's payroll was {change:.0%} higher than the three months before.")
        else:
            out.append("Payroll is steady against the three months before.")
    missed = row.get("payroll_missed")
    if missed is not None and not pd.isna(missed) and bool(missed):
        out.append("A payroll deposit is more than 14 days late.")
    ei = row.get("ei_deposit")
    if ei is not None and not pd.isna(ei) and bool(ei):
        out.append("Employment Insurance deposits have started.")
    level = row.get("income_level")
    if isinstance(level, str) and level != "none":
        out.append(f"Overall, the income data points to hardship: {level}.")
    elif isinstance(level, str):
        out.append("Overall, the income data does not point to hardship.")
    return out


def describe_said(row) -> list[str]:
    """What the customer said, as plain sentences, without any free text from the call."""
    out = []
    level = row.get("text_level")
    reason = row.get("hardship_reason")
    if isinstance(level, str) and level != "none":
        out.append(
            f"Hardship is {level} in what they said"
            + (f" (reason on file: {str(reason).replace('_', ' ')})." if isinstance(reason, str) and reason else ".")
        )
    elif isinstance(level, str):
        out.append("Nothing they said recently points to hardship.")
    return out


def conflict_summary(df: pd.DataFrame | None) -> dict:
    """Counts for the page header: conflicts by type, hardship by level, how many still need a person."""
    if df is None or df.empty:
        return {"conflicts": 0, "by_type": {}, "hardship": {}, "undecided_conflicts": 0}
    conflicts = df[df["signal_conflict"]]
    return {
        "conflicts": int(len(conflicts)),
        "by_type": conflicts["conflict_type"].value_counts().to_dict(),
        "hardship": df["hardship_level"].value_counts().to_dict(),
        "undecided_conflicts": int(conflicts["decision"].isna().sum()) if "decision" in conflicts else int(len(conflicts)),
    }
