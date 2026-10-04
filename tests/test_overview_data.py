"""Unit tests for app/overview_data.py — the figures on the Overview page (APP-01).

The point: every figure is scoped like the page it points to (an agent's own cases, a team lead's team, the
whole book for portfolio roles), and nothing breaks when a table is not built yet.
"""
import json

import duckdb
import pytest
import yaml

from app import decisions as dec
from app import overview_data as ov

AGENT = {"agent_id": "AG-1", "team_id": "T-A"}
LEAD = {"agent_id": "TL-1", "team_id": "T-A"}


@pytest.fixture
def db(tmp_path):
    con = duckdb.connect(str(tmp_path / "o.duckdb"))
    con.execute("CREATE SCHEMA gold; CREATE SCHEMA ops")
    con.execute(
        """CREATE TABLE gold.nba_recommendations (recommendation_id VARCHAR, case_id VARCHAR, assigned_agent_id VARCHAR,
           assigned_team VARCHAR, hardship_level VARCHAR, signal_conflict BOOLEAN, action VARCHAR)"""
    )
    rows = [
        ("R1", "C1", "AG-1", "T-A", "clear", False, "A4"),
        ("R2", "C2", "AG-1", "T-A", "none", True, "A2"),
        ("R3", "C3", "AG-1", "T-A", "none", False, "A1"),
        ("R4", "C4", "AG-2", "T-A", "possible", False, "A4"),
        ("R5", "C5", "AG-9", "T-B", "none", False, "A1"),
    ]
    for r in rows:
        con.execute("INSERT INTO gold.nba_recommendations VALUES (?,?,?,?,?,?,?)", list(r))
    dec.ensure_log_table(con)
    con.execute("INSERT INTO ops.decision_log (decision_id, recommendation_id, decision, ts) VALUES ('D1', 'R1', 'approve', now())")
    con.execute("INSERT INTO ops.decision_log (decision_id, recommendation_id, decision, ts) VALUES ('D2', 'R3', 'approve', now() - INTERVAL 2 DAY)")
    con.execute("INSERT INTO ops.decision_log (decision_id, recommendation_id, decision, ts) VALUES ('D3', 'R5', 'approve', now())")
    yield con
    con.close()


def test_an_agent_counts_only_their_own_cases(db):
    q = ov.queue_counts(db, "agent", AGENT)
    assert q == {"cases": 3, "needs_care": 2, "conflicts": 1, "waiting": 1, "decided_today": 1}


def test_a_team_lead_counts_their_team(db):
    q = ov.queue_counts(db, "team_lead", LEAD)
    assert q["cases"] == 4 and q["needs_care"] == 3 and q["waiting"] == 2
    assert q["decided_today"] == 1  # R1 today; R3 two days ago; R5 is another team's


def test_portfolio_roles_count_the_whole_book(db):
    assert ov.queue_counts(db, "auditor", {})["cases"] == 5
    assert ov.portfolio_counts(db) == {"cases": 5, "hardship": 2, "conflicts": 1, "hardship_offers": 2}


def test_no_identity_counts_nothing(db):
    assert ov.queue_counts(db, "agent", {"agent_id": None})["cases"] == 0


def test_kpis_follow_the_role(db):
    agent = ov.kpis(db, "agent", AGENT)
    assert [k["label"] for k in agent][0] == "Open cases in your queue" and agent[0]["value"] == "3"
    lead = ov.kpis(db, "team_lead", LEAD)
    assert lead[0]["label"] == "Open cases in your team's queue" and lead[0]["value"] == "4"
    auditor = ov.kpis(db, "auditor", {})
    assert [k["label"] for k in auditor] == ["Open cases scored", "Hardship found", "Contradictions to review", "Guardrail breaches"]
    assert auditor[3]["value"] == "—"  # no monitoring snapshot yet
    assert all(k["help"] for k in agent + lead + auditor)


def test_everything_degrades_without_a_database():
    for role, user in (("agent", AGENT), ("auditor", {})):
        assert all(k["value"] == "—" for k in ov.kpis(None, role, user))
        assert ov.feature_stats(None, role, user) == {}
    assert ov.queue_counts(None, "agent", AGENT) is None and ov.portfolio_counts(None) is None
    assert ov.golden_customers(None) is None and ov.identity_pending(None) is None
    assert ov.guardrail_breaches(None) is None and ov.gate_status(None) is None


def test_feature_stats_use_every_source_that_exists(db):
    db.execute("CREATE TABLE gold.c360_customer (golden_id VARCHAR)")
    db.execute("INSERT INTO gold.c360_customer VALUES ('G1'), ('G2')")
    db.execute("CREATE TABLE gold.identity_review_queue (pair_id VARCHAR, status VARCHAR)")
    db.execute("INSERT INTO gold.identity_review_queue VALUES ('P1', 'pending'), ('P2', 'accepted')")
    db.execute("CREATE TABLE ops.monitoring (computed_at TIMESTAMP, snapshot_json VARCHAR)")
    snap = {"guardrails": {"cap_breaches_recommended": 0, "contact_despite_cease_or_no_consent": 0}}
    db.execute("INSERT INTO ops.monitoring VALUES (now(), ?)", [json.dumps(snap)])
    s = ov.feature_stats(db, "team_lead", LEAD)
    assert s["CaseQueue"] == "4 open · 2 waiting · 1 with a conflict"
    assert s["Reviews"].endswith("1 identity pairs waiting")
    assert s["Customer360"] == "2 customers, one golden ID each"
    assert s["Trust"] == "0 guardrail breaches"
    assert ov.guardrail_breaches(db) == 0
    assert ov.kpis(db, "auditor", {})[3]["value"] == "0"


def test_snapshot_date_is_read_from_settings():
    assert ov.snapshot_date() == "28 Sep 2026"


def test_roles_table_describes_every_role():
    roles = yaml.safe_load((ov.REPO_ROOT / "config" / "roles.yaml").read_text(encoding="utf-8"))["roles"]
    rows = {r["Role"]: r for r in ov.roles_table(roles)}
    assert set(rows) == {cfg["label"] for cfg in roles.values()}
    assert rows["Team lead"]["Cases they see"] == "Their team's cases" and rows["Team lead"]["Personal data"] == "Visible"
    assert rows["Analyst"]["Personal data"] == "Masked" and rows["Analyst"]["Can decide actions"] == "No"
