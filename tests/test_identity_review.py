"""L1-09: recording review decisions (no dataset; tiny gold tables)."""
import duckdb
import pytest

from pipelines.identity import review


@pytest.fixture
def con():
    c = duckdb.connect()
    for s in ("gold", "ops"):
        c.execute(f"CREATE SCHEMA {s}")
    c.execute("""CREATE TABLE gold.identity_links AS SELECT * FROM (VALUES
        ('crm', 'A', 'G1', 'exact', 1.0, '{}'::JSON, 2),
        ('cards', 'C1', 'G1', 'exact', 1.0, '{}'::JSON, 2),
        ('core_banking', '0000000001', 'G2', 'unlinked', NULL, '{}'::JSON, 1)
      ) t(source_system, source_key, golden_id, match_method, match_probability, evidence, cluster_nodes)""")
    c.execute("""CREATE TABLE gold.identity_review_queue AS SELECT * FROM (VALUES
        ('p1', 'crm', 'A', 'core_banking', '0000000001', 'G1', 'G2', 'pending', NULL::VARCHAR, NULL::TIMESTAMP, NULL::VARCHAR),
        ('p2', 'cards', 'C1', 'core_banking', '0000000001', 'G1', 'G2', 'pending', NULL::VARCHAR, NULL::TIMESTAMP, NULL::VARCHAR)
      ) t(pair_id, left_source_system, left_source_key, right_source_system, right_source_key,
          left_golden_id, right_golden_id, status, decided_by, decided_at, decision_reason)""")
    return c


def test_accept_merges_now_and_marks_manual(con):
    out = review.record_decision(con, "p1", "accepted", "team_lead_1", "same person, DOB typo")
    assert out["golden_id"] == "G1"
    links = dict(con.execute("SELECT source_key, golden_id FROM gold.identity_links").fetchall())
    assert links == {"A": "G1", "C1": "G1", "0000000001": "G1"}
    assert con.execute("SELECT match_method FROM gold.identity_links WHERE source_key = '0000000001'").fetchone()[0] == "manual"
    assert con.execute("SELECT max(cluster_nodes) FROM gold.identity_links WHERE golden_id = 'G1'").fetchone()[0] == 3
    assert con.execute("SELECT status FROM gold.identity_review_queue WHERE pair_id = 'p1'").fetchone()[0] == "accepted"


def test_reject_changes_nothing_now_but_is_kept_for_rebuilds(con):
    review.record_decision(con, "p2", "rejected", "team_lead_1", "different people")
    assert con.execute("SELECT golden_id FROM gold.identity_links WHERE source_key = '0000000001'").fetchone()[0] == "G2"
    accepted, rejected = review.decided_pairs(con)
    assert accepted == [] and rejected == [("cards:C1", "core_banking:0000000001")]


def test_latest_decision_wins(con):
    review.record_decision(con, "p2", "rejected", "lead", None)
    review.record_decision(con, "p2", "accepted", "lead", "second look")
    accepted, rejected = review.decided_pairs(con)
    assert accepted == [("cards:C1", "core_banking:0000000001")] and rejected == []


def test_bad_input_is_refused(con):
    with pytest.raises(ValueError):
        review.record_decision(con, "p1", "maybe", "lead")
    with pytest.raises(ValueError):
        review.record_decision(con, "nope", "accepted", "lead")
