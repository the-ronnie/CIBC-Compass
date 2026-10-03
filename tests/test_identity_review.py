"""Unit tests for app/identity_review.py — APP-06's identity tab.

Rohan's real record_decision() (pipelines/identity/review.py) does the merge, so these tests build the tables with
his column names and run it for real: what matters is that the permission, reason and decided-once rules sit
in front of it, and that the values shown side by side are masked per role.
"""
import json

import duckdb
import pytest

from app import identity_review as ir
from app.decisions import DecisionError

TL = {"agent_id": "TL-1", "team_id": "T-A", "approver_level": "team_lead", "vulnerable_certified": True}
REASON = "same name, date of birth and phone number"
EVIDENCE = json.dumps([
    {"field": "given_name", "agreement": "exact match", "weight": 6.1},
    {"field": "dob", "agreement": "exact match", "weight": 9.4},
    {"field": "phone", "agreement": "mismatch", "weight": -2.0},
])


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "id.duckdb")
    con = duckdb.connect(path)
    con.execute("CREATE SCHEMA gold; CREATE SCHEMA ops")
    con.execute(
        """CREATE TABLE gold.identity_links (source_system VARCHAR, source_key VARCHAR, golden_id VARCHAR,
           match_method VARCHAR, match_probability DOUBLE, evidence JSON, cluster_nodes INTEGER)"""
    )
    for system, key, gid in [("crm", "C-1", "GAAAA"), ("cards", "K-1", "GAAAA"), ("crm", "C-2", "GBBBB"), ("lending", "L-2", "GBBBB")]:
        con.execute("INSERT INTO gold.identity_links VALUES (?, ?, ?, 'exact', 1.0, '{}', 2)", [system, key, gid])
    con.execute(
        """CREATE TABLE gold.identity_review_queue (
            pair_id VARCHAR, left_source_system VARCHAR, left_source_key VARCHAR, right_source_system VARCHAR,
            right_source_key VARCHAR, left_golden_id VARCHAR, right_golden_id VARCHAR, queue_reason VARCHAR,
            match_probability DOUBLE, evidence_json VARCHAR,
            left_given_name VARCHAR, right_given_name VARCHAR, left_surname VARCHAR, right_surname VARCHAR,
            left_dob VARCHAR, right_dob VARCHAR, left_phone VARCHAR, right_phone VARCHAR,
            left_postal VARCHAR, right_postal VARCHAR,
            status VARCHAR, decided_by VARCHAR, decided_at TIMESTAMP, decision_reason VARCHAR)"""
    )
    rows = [
        ("P1", "crm", "C-1", "crm", "C-2", "GAAAA", "GBBBB", "splink_review_band", 0.91, EVIDENCE,
         "Maya", "Maia", "Singh", "Singh", "1984-07-19", "1984-07-19", "+14035550142", "+14035550148", "T2N1N4", "T2N 1N4"),
        ("P2", "cards", "K-1", "lending", "L-2", "GAAAA", "GBBBB", "kept_apart_by_validation", None, "[]",
         "Dev", "Dev", "Patel", "Patel", "1979-01-30", "1979-03-01", None, None, "M5V1A1", "M5V1A1"),
        ("P3", "crm", "C-3", "crm", "C-4", "GCCCC", "GDDDD", "splink_review_band", 0.82, "[]",
         "Ann", "Anne", "Lee", "Lee", "1990-01-01", "1990-01-01", None, None, None, None),
    ]
    for r in rows:
        con.execute("INSERT INTO gold.identity_review_queue VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending',NULL,NULL,NULL)", list(r))
    con.close()
    return path


def reopen(path):
    return duckdb.connect(path, read_only=True)


# ---- who may decide ------------------------------------------------------------
@pytest.mark.parametrize("role, expected", [("team_lead", True), ("agent", True), ("auditor", False), ("analyst", False),
                                            ("data_scientist", False), ("superuser", False)])
def test_can_decide(role, expected):
    assert ir.can_decide(role) is expected


@pytest.mark.parametrize("role", ["auditor", "analyst", "data_scientist"])
def test_view_only_roles_cannot_decide_and_nothing_changes(db, role):
    with pytest.raises(DecisionError, match="cannot decide"):
        ir.decide_pair(TL, role, "P1", "accepted", REASON, db_path=db)
    con = reopen(db)
    assert con.execute("select count(*) from gold.identity_review_queue where status <> 'pending'").fetchone()[0] == 0
    con.close()


def test_a_reason_is_mandatory(db):
    for reason in ("", "   ", "ok", None):
        with pytest.raises(DecisionError, match="reason"):
            ir.decide_pair(TL, "team_lead", "P1", "accepted", reason, db_path=db)


def test_must_be_acting_as_someone(db):
    with pytest.raises(DecisionError, match="acting as"):
        ir.decide_pair({"agent_id": None}, "team_lead", "P1", "accepted", REASON, db_path=db)


def test_unknown_decision_and_unknown_pair(db):
    with pytest.raises(DecisionError, match="unknown decision"):
        ir.decide_pair(TL, "team_lead", "P1", "maybe", REASON, db_path=db)
    with pytest.raises(DecisionError, match="no longer in the queue"):
        ir.decide_pair(TL, "team_lead", "P-GONE", "accepted", REASON, db_path=db)


# ---- accepting and rejecting, through Layer 1's own code ---------------------------
def test_accept_merges_the_two_customers_and_logs_the_decision(db):
    out = ir.decide_pair(TL, "team_lead", "P1", "accepted", REASON, db_path=db)
    assert out["decision"] == "accepted" and out["golden_id"] == "GAAAA"
    con = reopen(db)
    golden = dict(con.execute("select source_key, golden_id from gold.identity_links").fetchall())
    assert set(golden.values()) == {"GAAAA"}  # both customers are now one
    manual = {r[0] for r in con.execute("select source_key from gold.identity_links where match_method = 'manual'").fetchall()}
    assert {"C-1", "C-2"} <= manual
    q = con.execute("select status, decided_by, decision_reason from gold.identity_review_queue where pair_id = 'P1'").fetchone()
    assert q == ("accepted", "TL-1", REASON)
    log = con.execute("select pair_id, decision, decided_by, reason from ops.identity_review_decisions").fetchall()
    assert log == [("P1", "accepted", "TL-1", REASON)]
    con.close()


def test_reject_records_it_and_merges_nothing(db):
    ir.decide_pair(TL, "team_lead", "P3", "rejected", "different people: Ann and Anne", db_path=db)
    con = reopen(db)
    assert con.execute("select status from gold.identity_review_queue where pair_id = 'P3'").fetchone()[0] == "rejected"
    assert con.execute("select count(distinct golden_id) from gold.identity_links").fetchone()[0] == 2  # unchanged
    assert con.execute("select count(*) from ops.identity_review_decisions").fetchone()[0] == 1
    con.close()


def test_a_pair_is_decided_once(db):
    ir.decide_pair(TL, "team_lead", "P1", "accepted", REASON, db_path=db)
    with pytest.raises(DecisionError, match="already accepted by TL-1"):
        ir.decide_pair({**TL, "agent_id": "TL-2"}, "team_lead", "P1", "rejected", "changed my mind", db_path=db)
    con = reopen(db)
    assert con.execute("select count(*) from ops.identity_review_decisions").fetchone()[0] == 1  # still one decision
    assert set(g for (g,) in con.execute("select golden_id from gold.identity_links").fetchall()) == {"GAAAA"}
    con.close()


def test_a_rejected_decision_writes_nothing_when_the_rules_fail(db):
    with pytest.raises(DecisionError):
        ir.decide_pair(TL, "team_lead", "P1", "accepted", "no", db_path=db)
    con = reopen(db)
    has_log = con.execute("select count(*) from information_schema.tables where table_name = 'identity_review_decisions'").fetchone()[0]
    assert not has_log or con.execute("select count(*) from ops.identity_review_decisions").fetchone()[0] == 0
    assert con.execute("select status from gold.identity_review_queue where pair_id = 'P1'").fetchone()[0] == "pending"
    con.close()


def test_no_queue_table_yet(tmp_path):
    path = str(tmp_path / "empty.duckdb")
    duckdb.connect(path).close()
    with pytest.raises(DecisionError, match="no identity review queue"):
        ir.decide_pair(TL, "team_lead", "P1", "accepted", REASON, db_path=path)


# ---- listing and showing ------------------------------------------------------------
def test_queue_defaults_to_pending_strongest_first(db):
    con = reopen(db)
    df = ir.load_queue(con)
    assert set(df["pair_id"]) == {"P1", "P2", "P3"}
    review = df[df["queue_reason"] == "splink_review_band"]["pair_id"].tolist()
    assert review == ["P1", "P3"]  # 0.91 before 0.82
    assert ir.load_queue(con, queue_reason="kept_apart_by_validation")["pair_id"].tolist() == ["P2"]
    assert ir.load_queue(con, status="accepted").empty
    con.close()


def test_the_list_never_carries_personal_values(db):
    con = reopen(db)
    cols = set(ir.load_queue(con).columns)
    con.close()
    assert not any(c for c in cols if any(t in c for t in ("given_name", "surname", "dob", "phone", "postal")))


def test_counts_by_reason_and_status(db):
    ir.decide_pair(TL, "team_lead", "P1", "accepted", REASON, db_path=db)
    con = reopen(db)
    got = {(r.queue_reason, r.status): r.pairs for r in ir.counts(con).itertuples()}
    con.close()
    assert got == {("kept_apart_by_validation", "pending"): 1, ("splink_review_band", "accepted"): 1, ("splink_review_band", "pending"): 1}


def test_get_pair_and_missing_pair(db):
    con = reopen(db)
    assert ir.get_pair(con, "P1")["left_source_key"] == "C-1"
    assert ir.get_pair(con, "nope") is None
    con.close()


def test_evidence_is_read_and_described_strongest_first(db):
    con = reopen(db)
    items = ir.evidence(ir.get_pair(con, "P1"))
    con.close()
    assert [i["field"] for i in items] == ["given_name", "dob", "phone"]
    lines = ir.describe_evidence(items)
    assert lines[0] == "Date of birth: exact match (weight +9.4)"
    assert lines[-1].startswith("Phone: mismatch (weight -2.0)")


def test_evidence_survives_missing_or_broken_json():
    assert ir.evidence({}) == [] and ir.evidence({"evidence_json": None}) == [] and ir.evidence({"evidence_json": "not json"}) == []
    assert ir.describe_evidence([{"field": "why_queued", "agreement": "DOB conflict"}]) == ["Why it was queued: DOB conflict"]


# ---- masking -----------------------------------------------------------------------------
def test_a_team_lead_sees_the_values_side_by_side(db):
    con = reopen(db)
    view = ir.side_by_side(ir.get_pair(con, "P1"), "team_lead")
    con.close()
    assert view.loc[view["field"] == "Given name", ["record A", "record B"]].values.tolist() == [["Maya", "Maia"]]
    assert view.loc[view["field"] == "Date of birth", "record A"].iloc[0] == "1984-07-19"
    assert view.loc[view["field"] == "Phone", "record B"].iloc[0] == "+14035550148"


@pytest.mark.parametrize("role", ["auditor", "analyst", "data_scientist"])
def test_roles_without_pii_access_see_every_value_masked(db, role):
    con = reopen(db)
    view = ir.side_by_side(ir.get_pair(con, "P1"), role)
    con.close()
    shown = " ".join(view[["record A", "record B"]].astype(str).values.ravel())
    for secret in ("Maya", "Maia", "Singh", "1984-07-19", "+14035550142", "T2N1N4"):
        assert secret not in shown, f"{secret} leaked to {role}"
    assert (view[["record A", "record B"]] == "[masked]").all().all()


def test_missing_values_show_a_dash(db):
    con = reopen(db)
    view = ir.side_by_side(ir.get_pair(con, "P3"), "team_lead")
    con.close()
    assert view.loc[view["field"] == "Phone", "record A"].iloc[0] == "—"
