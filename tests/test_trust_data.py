"""Unit tests for app/trust_data.py — APP-07 (the Trust page's data layer).

The point: a section whose source isn't built yet must come back as "nothing
there" rather than an exception, and nothing row-level (a reason someone typed,
a customer id) may leak into what the page shows.
"""
import json

import duckdb
import pandas as pd
import pytest

from app import decisions as dec
from app import trust_data as td


@pytest.fixture
def empty_db(tmp_path):
    con = duckdb.connect(str(tmp_path / "empty.duckdb"))
    yield con
    con.close()


@pytest.fixture
def db(tmp_path):
    con = duckdb.connect(str(tmp_path / "t.duckdb"))
    con.execute("CREATE SCHEMA gold; CREATE SCHEMA ops; CREATE SCHEMA features")
    con.execute("CREATE TABLE gold.nba_recommendations (recommendation_id VARCHAR, case_id VARCHAR)")
    con.execute("INSERT INTO gold.nba_recommendations VALUES ('R1','C1'),('R2','C2'),('R3','C3'),('R4','C4')")
    dec.ensure_log_table(con)
    rows = [
        ("d1", "R1", "C1", "AG-1", "agent", "agent", "approve", "A2", "A2", "customer asked for call 416-555-0101"),
        ("d2", "R2", "C2", "AG-1", "agent", "agent", "override", "A2", "A0", "secret customer detail"),
        ("d3", "R3", "C3", "AG-2", "agent", "hardship_specialist", "modify", "A4", "A4", "other"),
    ]
    for did, rid, case, user, role, lvl, decision, rec_a, fin_a, reason in rows:
        con.execute(
            "INSERT INTO ops.decision_log (decision_id, recommendation_id, case_id, user_id, role, required_level, "
            "decision, recommended_action, final_action, reason, ts) VALUES (?,?,?,?,?,?,?,?,?,?, now())",
            [did, rid, case, user, role, lvl, decision, rec_a, fin_a, reason],
        )
    yield con
    con.close()


# ---- committed artifacts -----------------------------------------------------
def test_missing_file_is_none():
    assert td.read_text("governance/does_not_exist.md") is None


def test_title_of_uses_first_heading_else_fallback():
    assert td.title_of("intro\n# Decision card — X\nbody", "fallback") == "Decision card — X"
    assert td.title_of("no heading here", "fallback") == "fallback"


def test_model_cards_are_found_and_nonempty():
    cards = td.model_cards()
    assert cards, "governance/model_cards/ has no cards"
    assert all(title and text.strip() for title, text in cards.items())


def test_benchmark_summary_has_what_the_page_shows():
    s = td.benchmark_summary()
    if s is None:
        pytest.skip("benchmark/dev_scores.json not committed")
    assert 0 <= s["mean_score"] <= 1 and s["dev_questions"] > 0 and "by_route" in s


def test_the_benchmark_disclaimer_is_in_the_data_the_page_will_show():
    s = td.benchmark_summary()
    if s is None:
        pytest.skip("benchmark/dev_scores.json not committed")
    assert "NOT the official scorer" in s["own_approximation_of_rubric"]


# ---- tables that are not built yet -------------------------------------------
def test_every_db_section_is_none_on_an_empty_database(empty_db):
    for fn in (td.latest_monitoring, td.feature_catalogue, td.drift, td.llm_usage, td.contract_runs, td.human_review):
        assert fn(empty_db) is None, fn.__name__


def test_every_db_section_is_none_without_a_connection():
    for fn in (td.latest_monitoring, td.feature_catalogue, td.drift, td.llm_usage, td.contract_runs, td.human_review):
        assert fn(None) is None, fn.__name__


# ---- monitoring --------------------------------------------------------------
def test_latest_monitoring_returns_the_newest_snapshot(empty_db):
    empty_db.execute("CREATE SCHEMA ops")
    empty_db.execute("CREATE TABLE ops.monitoring (computed_at TIMESTAMP, snapshot_json VARCHAR)")
    empty_db.execute("INSERT INTO ops.monitoring VALUES ('2026-10-03 10:00:00', ?)", [json.dumps({"v": "old"})])
    empty_db.execute("INSERT INTO ops.monitoring VALUES ('2026-10-04 10:00:00', ?)", [json.dumps({"v": "new"})])
    assert td.latest_monitoring(empty_db) == {"v": "new"}


def test_guardrail_checks_flag_anything_nonzero():
    snap = {"guardrails": {"cap_breaches_recommended": 0, "contact_despite_cease_or_no_consent": 3}}
    checks = {c["label"]: c for c in td.guardrail_checks(snap)}
    assert checks[td.GUARDRAIL_LABELS["cap_breaches_recommended"]]["ok"] is True
    assert checks[td.GUARDRAIL_LABELS["contact_despite_cease_or_no_consent"]]["ok"] is False
    assert checks[td.GUARDRAIL_LABELS["contact_despite_cease_or_no_consent"]]["count"] == 3


@pytest.mark.parametrize("snap", [None, {}, {"guardrails": {}}])
def test_guardrail_checks_with_nothing_to_check(snap):
    assert td.guardrail_checks(snap) == []


# ---- human review ------------------------------------------------------------
def test_human_review_counts_and_rates(db):
    hr = td.human_review(db)
    assert hr["decisions"] == 3
    assert hr["by_decision"] == {"approve": 1, "override": 1, "modify": 1}
    assert hr["override_rate"] == pytest.approx(1 / 3) and hr["modify_rate"] == pytest.approx(1 / 3)


def test_human_review_share_of_the_queue_a_person_has_seen(db):
    hr = td.human_review(db)
    assert hr["recommendations"] == 4
    assert hr["reviewed_share"] == pytest.approx(3 / 4)


def test_human_review_without_a_recommendations_table_still_works(tmp_path):
    con = duckdb.connect(str(tmp_path / "x.duckdb"))
    dec.ensure_log_table(con)
    hr = td.human_review(con)
    con.close()
    assert hr["decisions"] == 0 and hr["override_rate"] is None and hr["reviewed_share"] is None


def test_human_review_shows_where_overrides_go(db):
    ov = td.human_review(db)["overrides"]
    assert ov.to_dict("records") == [{"recommended_action": "A2", "final_action": "A0", "n": 1}]


def test_human_review_never_exposes_the_reason_text_or_customer_ids(db):
    hr = td.human_review(db)
    everything = " ".join(
        [json.dumps(hr["by_decision"])] + [hr[k].to_csv() for k in ("by_required_level", "overrides", "recent")]
    )
    assert "416-555-0101" not in everything and "secret customer detail" not in everything
    assert "reason" not in hr["recent"].columns
    assert "crm_customer_id" not in hr["recent"].columns


def test_human_review_recent_is_newest_first_and_capped(db):
    for i in range(30):
        db.execute(
            "INSERT INTO ops.decision_log (decision_id, recommendation_id, case_id, user_id, decision, ts) "
            "VALUES (?, ?, ?, 'AG-9', 'approve', now() + to_seconds(?))", [f"x{i}", f"RX{i}", f"CX{i}", i + 1]
        )
    recent = td.human_review(db)["recent"]
    assert len(recent) == 25
    assert recent.iloc[0]["case_id"] == "CX29"


# ---- LLM usage ---------------------------------------------------------------
def test_llm_usage_aggregates_by_purpose_and_model(empty_db):
    empty_db.execute("CREATE SCHEMA ops")
    empty_db.execute(
        "CREATE TABLE ops.llm_calls (call_id VARCHAR, purpose VARCHAR, model VARCHAR, prompt_name VARCHAR, "
        "prompt_version VARCHAR, tokens_in BIGINT, tokens_out BIGINT, cost_usd DOUBLE, latency_ms DOUBLE, ts TIMESTAMP)"
    )
    for cost in (0.01, 0.02):
        empty_db.execute("INSERT INTO ops.llm_calls VALUES ('c','router','m','p','v1',10,5,?,100.0,now())", [cost])
    df = td.llm_usage(empty_db)
    assert len(df) == 1 and df.iloc[0]["calls"] == 2 and df.iloc[0]["cost_usd"] == pytest.approx(0.03)
