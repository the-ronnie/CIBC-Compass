"""L1-11 contract gate on tiny tables and a small contract (no dataset, no LLM call)."""
import json

import duckdb
import pytest

from pipelines.gold import gate
from pipelines.gold import run as gold

CONTRACT = {
    "id": "DC-TEST", "version": "1.0.0",
    "schema": [{"name": "golden_id", "type": "VARCHAR"}, {"name": "do_not_contact", "type": "BOOLEAN"}],
    "quality_rules": [
        {"id": "Q1", "name": "unique", "severity": "critical", "type": "sql", "max_failing": 0,
         "sql": "SELECT count(*) - count(DISTINCT golden_id) AS failing, count(*) AS checked FROM {table}"},
        {"id": "Q3", "name": "no protected", "severity": "critical", "type": "no_protected_columns"},
        {"id": "Q4", "name": "schema", "severity": "critical", "type": "schema_match"},
        {"id": "Q7", "name": "safety", "severity": "critical", "type": "sql", "max_failing": 0,
         "sql": "SELECT count_if(do_not_contact IS NULL) AS failing, count(*) AS checked FROM {table}"},
        {"id": "Q9", "name": "soft", "severity": "warning", "type": "sql", "max_failing_pct": 10,
         "sql": "SELECT count_if(NOT do_not_contact) AS failing, count(*) AS checked FROM {table}"},
    ],
}


@pytest.fixture
def con(monkeypatch):
    monkeypatch.setattr(gate, "explain_drift", lambda diff, contract: ("explained " + json.dumps(diff), "template"))
    c = duckdb.connect()
    c.execute("CREATE SCHEMA gold")
    c.execute(f"CREATE TABLE {gold.PUBLISHED} AS SELECT 'OLD' AS golden_id, true AS do_not_contact")
    c.execute(f"CREATE TABLE {gold.STAGING} AS SELECT * FROM (VALUES ('G1', true), ('G2', true)) t(golden_id, do_not_contact)")
    return c


def published(con):
    return sorted(r[0] for r in con.execute(f"SELECT golden_id FROM {gold.PUBLISHED}").fetchall())


def test_clean_build_is_published_and_previous_kept(con):
    run = gate.decide(con, CONTRACT)
    assert run["decision"] == "published" and run["failed_rules"] == []
    assert published(con) == ["G1", "G2"]
    assert con.execute(f"SELECT golden_id FROM {gate.PREVIOUS}").fetchall() == [("OLD",)]


@pytest.mark.parametrize("break_sql,failed", [
    (f"INSERT INTO {gold.STAGING} VALUES ('G1', true)", ["Q1"]),
    (f"UPDATE {gold.STAGING} SET do_not_contact = NULL WHERE golden_id = 'G1'", ["Q7"]),
    (f"ALTER TABLE {gold.STAGING} ADD COLUMN gender_code VARCHAR", ["Q3", "Q4"]),
])
def test_critical_failure_blocks_and_keeps_the_live_table(con, break_sql, failed):
    con.execute(break_sql)
    run = gate.decide(con, CONTRACT)
    assert run["decision"] == "blocked"
    assert [r for r in run["failed_rules"] if r != "Q9"] == failed
    assert published(con) == ["OLD"]


def test_warning_is_logged_but_does_not_block(con):
    con.execute(f"UPDATE {gold.STAGING} SET do_not_contact = false")
    run = gate.decide(con, CONTRACT)
    assert run["decision"] == "published" and run["failed_rules"] == ["Q9"]


def test_pure_schema_drift_waits_for_a_person_then_approval_publishes(con):
    con.execute(f"ALTER TABLE {gold.STAGING} ADD COLUMN marketing_segment VARCHAR")
    run = gate.decide(con, CONTRACT)
    assert run["decision"] == "blocked_pending_approval" and run["failed_rules"] == ["Q4"]
    assert "marketing_segment" in run["explanation"]
    assert published(con) == ["OLD"]
    out = gate.approve(con, run["run_id"], "Rohan Agarwal")
    assert out["decision"] == "published_after_approval"
    assert published(con) == ["G1", "G2"]
    assert con.execute("SELECT approved_by FROM ops.contract_runs WHERE run_id = ?", [run["run_id"]]).fetchone()[0] == "Rohan Agarwal"


def test_approval_refused_when_more_than_schema_is_wrong(con):
    con.execute(f"INSERT INTO {gold.STAGING} VALUES ('G1', true)")
    con.execute(f"ALTER TABLE {gold.STAGING} ADD COLUMN marketing_segment VARCHAR")
    run = gate.decide(con, CONTRACT)
    assert run["decision"] == "blocked"
    with pytest.raises(SystemExit):
        gate.approve(con, run["run_id"], "Rohan Agarwal")


def test_runs_are_logged_with_timestamp_first(con):
    gate.decide(con, CONTRACT)
    cols = [r[0] for r in con.execute("DESCRIBE ops.contract_runs").fetchall()]
    assert cols[0] == "run_ts"
    rules = json.loads(con.execute("SELECT rule_results FROM ops.contract_runs").fetchone()[0])
    assert [r["id"] for r in rules] == ["Q1", "Q3", "Q4", "Q7", "Q9"]
