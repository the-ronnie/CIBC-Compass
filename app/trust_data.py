"""Data layer for the Trust page — APP-07 (owner: Divyansh). No Streamlit, so it is testable.

Every function reads either a committed artifact (governance/*.md, docs/*.md,
benchmark/*.json) or a table that may not exist yet, and returns None (or an
empty value) when its source is missing instead of raising. The page decides
how to say "not built yet", so a section fills in by itself the moment its
owner commits the file or builds the table, with no change here.

Nothing returned here is row-level customer data: reports are aggregates, and
the decision-log summary leaves out the free-text reason on purpose (an agent
may have typed customer details into it; APP-09 says Trust shows no row-level PII).
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]

GUARDRAIL_LABELS = {
    "cap_breaches_recommended": "Contact recommended over the 7-day cap",
    "contact_despite_cease_or_no_consent": "Contact recommended despite cease-contact or missing consent",
}


# ---------------------------------------------------------------------------
# committed artifacts
# ---------------------------------------------------------------------------

def read_text(relative_path: str) -> str | None:
    p = REPO_ROOT / relative_path
    return p.read_text(encoding="utf-8") if p.is_file() else None


def title_of(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def model_cards() -> dict[str, str]:
    """{card title: markdown} for every card in governance/model_cards/, sorted by title."""
    folder = REPO_ROOT / "governance" / "model_cards"
    cards = {}
    for p in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        text = p.read_text(encoding="utf-8")
        cards[title_of(text, p.stem)] = text
    return dict(sorted(cards.items()))


def benchmark_summary() -> dict | None:
    """benchmark/dev_scores.json, written by benchmark/score_dev.py. Deepraj's own approximation of the
    rubric, NOT the official scorer: the page has to say so."""
    raw = read_text("benchmark/dev_scores.json")
    return json.loads(raw) if raw else None


def contract_yaml() -> str | None:
    return read_text("governance/data_contract_c360.yaml")


# ---------------------------------------------------------------------------
# tables that may not exist yet
# ---------------------------------------------------------------------------

def table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    ).fetchone()
    return bool(row and row[0])


def query_df(con: duckdb.DuckDBPyConnection | None, schema: str, table: str, sql: str) -> pd.DataFrame | None:
    """Run `sql` if schema.table exists, else None."""
    if con is None or not table_exists(con, schema, table):
        return None
    return con.execute(sql).df()


def latest_monitoring(con: duckdb.DuckDBPyConnection | None) -> dict | None:
    df = query_df(con, "ops", "monitoring", "SELECT snapshot_json FROM ops.monitoring ORDER BY computed_at DESC LIMIT 1")
    return json.loads(df.iloc[0, 0]) if df is not None and len(df) else None


def guardrail_checks(snapshot: dict | None) -> list[dict]:
    """The two guardrail counts that must be zero, as [{label, count, ok}]."""
    g = (snapshot or {}).get("guardrails") or {}
    return [
        {"label": label, "count": g[key], "ok": g[key] == 0}
        for key, label in GUARDRAIL_LABELS.items()
        if key in g
    ]


def feature_catalogue(con) -> pd.DataFrame | None:
    return query_df(
        con, "features", "feature_catalogue_trust",
        "SELECT * FROM features.feature_catalogue_trust ORDER BY type DESC, feature_group, feature",
    )


def drift(con) -> pd.DataFrame | None:
    return query_df(con, "features", "drift_psi", "SELECT * FROM features.drift_psi ORDER BY psi DESC")


def llm_usage(con) -> pd.DataFrame | None:
    return query_df(
        con, "ops", "llm_calls",
        "SELECT purpose, model, count(*) AS calls, sum(tokens_in) AS tokens_in, sum(tokens_out) AS tokens_out, "
        "sum(cost_usd) AS cost_usd, avg(latency_ms) AS avg_latency_ms "
        "FROM ops.llm_calls GROUP BY purpose, model ORDER BY cost_usd DESC",
    )


def contract_runs(con) -> pd.DataFrame | None:
    """Latest contract-gate runs (L1-11), once Rohan's gate writes ops.contract_runs."""
    return query_df(con, "ops", "contract_runs", "SELECT * FROM ops.contract_runs ORDER BY 1 DESC LIMIT 20")


DECISION_LABELS = {
    "published": "Published",
    "blocked": "Blocked",
    "blocked_pending_approval": "Held for a person to approve",
    "published_after_approval": "Published after a person approved",
}


def _as_list(value) -> list:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    return [str(v) for v in list(value)]


def _rule_table(raw) -> pd.DataFrame | None:
    """One row per contract rule from the JSON the gate stores: id, name, severity, passed, failing, checked."""
    try:
        items = json.loads(raw) if isinstance(raw, str) else list(raw)
    except (TypeError, ValueError):
        return None
    rows = []
    for r in items:
        if not isinstance(r, dict):
            continue
        rows.append({
            "rule": r.get("id"), "name": r.get("name"), "severity": r.get("severity"),
            "result": "pass" if r.get("passed") else "FAIL",
            "failing": r.get("failing"), "checked": r.get("checked"), "threshold": r.get("threshold"),
        })
    return pd.DataFrame(rows) if rows else None


def contract_gate(con) -> dict | None:
    """The contract gate (L1-11) as the page shows it: what the newest build decided, how each rule did, and the history.
    A run whose note starts with 'demo:' is the deliberate break-it demonstration, not a real build, so the newest
    real run comes first when there is one. Column names and counts only: no row-level data."""
    runs = contract_runs(con)
    if runs is None or runs.empty:
        return None
    note = runs["note"].fillna("") if "note" in runs else pd.Series([""] * len(runs), index=runs.index)
    is_demo = note.str.startswith("demo:")
    pick = runs[~is_demo]
    row = (pick if len(pick) else runs).iloc[0]

    def get(name):
        v = row.get(name)
        return None if v is None or (isinstance(v, float) and pd.isna(v)) else v

    history = pd.DataFrame({
        "when": runs["run_ts"],
        "decision": runs["decision"].map(lambda d: DECISION_LABELS.get(d, d)),
        "rows checked": runs["rows_checked"] if "rows_checked" in runs else None,
        "critical failures": runs["critical_failures"] if "critical_failures" in runs else None,
        "rules that failed": runs["failed_rules"].map(lambda v: ", ".join(_as_list(v)) or "none") if "failed_rules" in runs else "",
        "approved by": runs["approved_by"] if "approved_by" in runs else None,
        "note": note.where(note != "", None),
    })
    return {
        "latest": {
            "run_ts": get("run_ts"), "decision": get("decision"),
            "decision_label": DECISION_LABELS.get(get("decision"), str(get("decision"))),
            "contract_version": get("contract_version"), "rows_checked": get("rows_checked"),
            "critical_failures": get("critical_failures"), "warnings": get("warnings"),
            "failed_rules": _as_list(get("failed_rules")), "explanation": get("explanation"),
            "explanation_source": get("explanation_source"), "approved_by": get("approved_by"),
            "is_demo": bool(str(get("note") or "").startswith("demo:")), "note": get("note"),
        },
        "rules": _rule_table(get("rule_results")),
        "history": history,
        "demo_runs": int(is_demo.sum()),
    }


def human_review(con) -> dict | None:
    """How much of today's queue a person has reviewed, and how often they change the system's mind.
    Aggregates only: no reason text, no customer ids."""
    if con is None or not table_exists(con, "ops", "decision_log"):
        return None
    by_decision = dict(con.execute("SELECT lower(decision), count(*) FROM ops.decision_log GROUP BY 1").fetchall())
    total = sum(by_decision.values())
    out: dict = {
        "decisions": total,
        "by_decision": by_decision,
        "override_rate": by_decision.get("override", 0) / total if total else None,
        "modify_rate": by_decision.get("modify", 0) / total if total else None,
        "recommendations": None,
        "reviewed_share": None,
        "by_required_level": con.execute(
            "SELECT required_level, lower(decision) AS decision, count(*) AS n FROM ops.decision_log "
            "GROUP BY 1, 2 ORDER BY 1, 2"
        ).df(),
        "overrides": con.execute(
            "SELECT recommended_action, final_action, count(*) AS n FROM ops.decision_log "
            "WHERE lower(decision) = 'override' GROUP BY 1, 2 ORDER BY n DESC LIMIT 20"
        ).df(),
        "recent": con.execute(
            "SELECT ts, case_id, user_id, role, lower(decision) AS decision, recommended_action, final_action, "
            "required_level FROM ops.decision_log ORDER BY ts DESC LIMIT 25"
        ).df(),
    }
    if table_exists(con, "gold", "nba_recommendations"):
        n = con.execute("SELECT count(*) FROM gold.nba_recommendations").fetchone()[0]
        reviewed = con.execute(
            "SELECT count(*) FROM gold.nba_recommendations n "
            "WHERE EXISTS (SELECT 1 FROM ops.decision_log d WHERE d.recommendation_id = n.recommendation_id)"
        ).fetchone()[0]
        out["recommendations"] = n
        out["reviewed_share"] = reviewed / n if n else None
    return out
