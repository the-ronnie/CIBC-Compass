"""Figures for the Overview page (app/Home.py) — APP-01 (owner: Divyansh). No Streamlit, so it is testable.

Every figure is scoped like the pages it points to: an agent's numbers are their own cases, a team lead's are
their team's, the portfolio roles see the whole book. Every function returns None (or leaves a figure out)
when its source table is not built yet, so the Overview always renders.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import yaml

from app import trust_data as td
from app.masking import role_config, scope_sql

REPO_ROOT = Path(__file__).resolve().parents[1]
RECS = "gold.nba_recommendations"


def table_exists(con, schema: str, table: str) -> bool:
    return con is not None and td.table_exists(con, schema, table)


def _columns(con, schema: str, table: str) -> set[str]:
    return {r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = ? AND table_name = ?",
        [schema, table]).fetchall()}


def snapshot_date() -> str | None:
    """The data's as-of date from config/settings.yaml, as '28 Sep 2026'."""
    try:
        raw = yaml.safe_load((REPO_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8")).get("snapshot_date")
        return date.fromisoformat(str(raw)).strftime("%d %b %Y").lstrip("0")
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def queue_counts(con: duckdb.DuckDBPyConnection | None, role: str, user: dict | None) -> dict | None:
    """Open cases in scope, how many need care (hardship or conflict), conflicts, waiting for a decision,
    decided today. None until the recommendations exist."""
    if not table_exists(con, "gold", "nba_recommendations"):
        return None
    have = _columns(con, "gold", "nba_recommendations")
    cond, params = scope_sql(role, user, alias="r", available=have)
    where = f"WHERE {cond}" if cond else ""
    hardship = "r.hardship_level IN ('possible', 'clear')" if "hardship_level" in have else "false"
    conflict = "coalesce(r.signal_conflict, false)" if "signal_conflict" in have else "false"
    logged = table_exists(con, "ops", "decision_log")
    waiting = ("r.recommendation_id NOT IN (SELECT recommendation_id FROM ops.decision_log)" if logged else "true")
    row = con.execute(
        f"""SELECT count(*), count(*) FILTER (WHERE {hardship} OR {conflict}), count(*) FILTER (WHERE {conflict}),
                   count(*) FILTER (WHERE {waiting})
            FROM {RECS} r {where}""",
        params,
    ).fetchone()
    today = 0
    if logged:
        today = con.execute(
            f"""SELECT count(*) FROM ops.decision_log d
                WHERE CAST(d.ts AS DATE) = current_date
                  AND d.recommendation_id IN (SELECT r.recommendation_id FROM {RECS} r {where})""",
            params,
        ).fetchone()[0]
    return {"cases": row[0], "needs_care": row[1], "conflicts": row[2], "waiting": row[3], "decided_today": today}


def portfolio_counts(con: duckdb.DuckDBPyConnection | None) -> dict | None:
    """The whole book: scored cases, hardship found, contradictions, hardship offers."""
    if not table_exists(con, "gold", "nba_recommendations"):
        return None
    have = _columns(con, "gold", "nba_recommendations")
    hardship = "hardship_level IN ('possible', 'clear')" if "hardship_level" in have else "false"
    conflict = "coalesce(signal_conflict, false)" if "signal_conflict" in have else "false"
    offer = "action = 'A4'" if "action" in have else "false"
    row = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE {hardship}), count(*) FILTER (WHERE {conflict}), "
        f"count(*) FILTER (WHERE {offer}) FROM {RECS}"
    ).fetchone()
    return {"cases": row[0], "hardship": row[1], "conflicts": row[2], "hardship_offers": row[3]}


def golden_customers(con) -> int | None:
    if not table_exists(con, "gold", "c360_customer"):
        return None
    return con.execute("SELECT count(*) FROM gold.c360_customer").fetchone()[0]


def identity_pending(con) -> int | None:
    if not table_exists(con, "gold", "identity_review_queue"):
        return None
    return con.execute("SELECT count(*) FROM gold.identity_review_queue WHERE status = 'pending'").fetchone()[0]


def guardrail_breaches(con) -> int | None:
    """Sum of the must-be-zero guardrail counts in the latest monitoring snapshot."""
    checks = td.guardrail_checks(td.latest_monitoring(con)) if con is not None else []
    return sum(int(c["count"]) for c in checks) if checks else None


def gate_status(con) -> str | None:
    """'Published', 'Blocked', ... for the newest real contract-gate run."""
    gate = td.contract_gate(con) if con is not None else None
    return gate["latest"]["decision_label"] if gate else None


def _n(x) -> str:
    return "—" if x is None else f"{int(x):,}"


def kpis(con, role: str, user: dict | None) -> list[dict]:
    """Four headline figures for whoever is signed in: {label, value, help}."""
    scope = role_config(role)["scope"]
    if scope in ("own_cases", "team_cases"):
        q = queue_counts(con, role, user) or {}
        whose = "your" if scope == "own_cases" else "your team's"
        return [
            {"label": f"Open cases in {whose} queue", "value": _n(q.get("cases")),
             "help": "Cases with a recommended next action that you can see."},
            {"label": "Hardship or conflict", "value": _n(q.get("needs_care")),
             "help": "Possible or clear financial hardship, or what the customer said disagrees with their money. "
                     "These are offered a programme first or reviewed by a specialist."},
            {"label": "Waiting for a decision", "value": _n(q.get("waiting")),
             "help": "No one has approved, modified or overridden the recommendation yet."},
            {"label": "Decided today", "value": _n(q.get("decided_today")),
             "help": "Decisions recorded today on cases in this queue."},
        ]
    p = portfolio_counts(con) or {}
    return [
        {"label": "Open cases scored", "value": _n(p.get("cases")),
         "help": "Open collections cases with a recommended next action."},
        {"label": "Hardship found", "value": _n(p.get("hardship")),
         "help": "Cases where the hardship radar found possible or clear hardship."},
        {"label": "Contradictions to review", "value": _n(p.get("conflicts")),
         "help": "What the customer said disagrees with what their money shows: a person reviews these."},
        {"label": "Guardrail breaches", "value": _n(guardrail_breaches(con)),
         "help": "Recommendations over the 7-day contact cap, or contact despite a cease request or missing consent. Must be 0."},
    ]


def feature_stats(con, role: str, user: dict | None) -> dict[str, str]:
    """One live line per Overview card, scoped to the person. Cards without a figure are left out."""
    out: dict[str, str] = {}
    q = queue_counts(con, role, user)
    if q is not None and role_config(role)["scope"] != "portfolio":
        out["CaseQueue"] = f"{q['cases']:,} open · {q['waiting']:,} waiting · {q['conflicts']:,} with a conflict"
        out["Reviews"] = f"{q['conflicts']:,} contradictions · {q['needs_care']:,} hardship or conflict cases"
    p = portfolio_counts(con)
    if p is not None and "CaseQueue" not in out:
        out["CaseQueue"] = f"{p['cases']:,} open cases scored · {p['hardship_offers']:,} hardship offers"
        out["Reviews"] = f"{p['conflicts']:,} contradictions · {p['hardship']:,} hardship cases"
    pending = identity_pending(con)
    if pending is not None:
        out["Reviews"] = (out.get("Reviews", "") + (" · " if out.get("Reviews") else "") + f"{pending:,} identity pairs waiting")
    customers = golden_customers(con)
    if customers is not None:
        out["Customer360"] = f"{customers:,} customers, one golden ID each"
    gate, breaches = gate_status(con), guardrail_breaches(con)
    bits = ([f"Contract gate: {gate.lower()}"] if gate else []) + ([f"{breaches} guardrail breaches"] if breaches is not None else [])
    if bits:
        out["Trust"] = " · ".join(bits)
    if p is not None:
        out["Ask"] = f"Questions over {p['cases']:,} scored cases and the golden customer record"
    return out


def roles_table(roles_cfg: dict) -> list[dict]:
    """Who sees what, in words, from config/roles.yaml."""
    scope_text = {"own_cases": "Their own cases", "team_cases": "Their team's cases", "portfolio": "Whole portfolio (aggregates)"}
    rows = []
    for key, cfg in roles_cfg.items():
        rows.append({
            "Role": cfg["label"],
            "What they do": cfg.get("description", ""),
            "Cases they see": scope_text.get(cfg.get("scope"), cfg.get("scope", "")),
            "Personal data": "Visible" if cfg.get("sees_direct_pii") else "Masked",
            "Can decide actions": "Yes, up to " + cfg["can_approve_up_to"].replace("_", " ") if cfg.get("can_approve_up_to") else "No",
        })
    return rows
