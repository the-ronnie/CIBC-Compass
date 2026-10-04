"""Unit tests for app/reviews_data.py — APP-06 (the Reviews page's data layer).

The reviewer sees both sides of a contradiction in plain English, from
structured values and evidence ids only: no free text from a call or a note.
"""
import re

import duckdb
import pandas as pd
import pytest

from app import decisions as dec
from app import reviews_data as rd
from app.decisions import REPO_ROOT


@pytest.fixture
def db(tmp_path):
    con = duckdb.connect(str(tmp_path / "r.duckdb"))
    con.execute("CREATE SCHEMA features; CREATE SCHEMA gold")
    con.execute(
        """CREATE TABLE features.hardship_radar (
            case_id VARCHAR, crm_customer_id VARCHAR, as_of_date DATE, text_level VARCHAR, income_level VARCHAR,
            hardship_level VARCHAR, hardship_reason VARCHAR, conflict_type VARCHAR, evidence_ids VARCHAR[],
            payroll_change_pct DOUBLE, deposit_payroll_change_pct DOUBLE, payroll_missed BOOLEAN, ei_deposit BOOLEAN,
            signal_conflict BOOLEAN)"""
    )
    con.execute(
        """INSERT INTO features.hardship_radar VALUES
        ('C1','K1','2026-09-28','clear','none','clear','job_loss','text_hardship_income_stable',['call:77#4','case:C1'],0.01,NULL,false,false,true),
        ('C2','K2','2026-09-28','none','clear','possible',NULL,'income_drop_not_disclosed',['income:salary_credit_history'],-0.62,NULL,true,false,true),
        ('C3','K3','2026-09-28','possible','possible','clear','reduced_income',NULL,['note:55'],-0.3,NULL,false,true,false),
        ('C4','K4','2026-09-28','none','none','none',NULL,NULL,[],0.0,NULL,false,false,false),
        ('C5','K5','2026-09-28','possible','none','possible',NULL,NULL,['contact:9'],NULL,NULL,NULL,NULL,NULL)"""
    )
    con.execute(
        """CREATE TABLE gold.nba_recommendations (recommendation_id VARCHAR, case_id VARCHAR, assigned_agent_id VARCHAR,
            assigned_team VARCHAR, action VARCHAR, action_name VARCHAR, channel VARCHAR, value_cad DOUBLE,
            approver_level VARCHAR, route_to VARCHAR, reason_summary VARCHAR)"""
    )
    con.execute(
        """INSERT INTO gold.nba_recommendations VALUES
        ('R1','C1','AG-1','T-A','A2','Call','call',10.0,'hardship_specialist','hardship_specialist','x'),
        ('R2','C2','AG-1','T-A','A0','Wait','none',30.0,'hardship_specialist',NULL,'x'),
        ('R3','C3','AG-2','T-A','A4','Hardship','call',20.0,'agent',NULL,'x'),
        ('R4','C4','AG-2','T-A','A2','Call','call',99.0,'agent',NULL,'x'),
        ('R5','C5','AG-9','T-B','A1','Digital','sms',5.0,'agent',NULL,'x')"""
    )
    yield con
    con.close()


# ---- loading ---------------------------------------------------------------
def test_missing_tables_give_none(tmp_path):
    con = duckdb.connect(str(tmp_path / "e.duckdb"))
    assert rd.load_hardship_cases(con) is None
    assert rd.load_hardship_cases(None) is None
    con.execute("CREATE SCHEMA features")
    con.execute("CREATE TABLE features.hardship_radar (case_id VARCHAR)")
    assert rd.load_hardship_cases(con) is None  # the recommendations table is still missing
    con.close()


def test_only_hardship_and_conflict_cases_are_loaded_best_value_first(db):
    df = rd.load_hardship_cases(db)
    assert df["case_id"].tolist() == ["C2", "C3", "C1", "C5"]  # C4 is neither; by value 30, 20, 10, 5
    assert set(df["hardship_level"]) <= {"possible", "clear"}


def test_a_null_signal_conflict_counts_as_no_conflict(db):
    df = rd.load_hardship_cases(db).set_index("case_id")
    assert bool(df.loc["C5", "signal_conflict"]) is False
    assert bool(df.loc["C1", "signal_conflict"]) is True


def test_the_decision_is_joined_on_once_someone_has_decided(db):
    assert rd.load_hardship_cases(db)["decision"].isna().all()  # no decision_log yet
    dec.ensure_log_table(db)
    db.execute("INSERT INTO ops.decision_log (decision_id, recommendation_id, case_id, user_id, decision, ts) "
               "VALUES ('d', 'R1', 'C1', 'AG-1', 'override', now())")
    df = rd.load_hardship_cases(db).set_index("case_id")
    assert df.loc["C1", "decision"] == "override" and df.loc["C1", "decided_by"] == "AG-1"
    assert pd.isna(df.loc["C2", "decision"])


def test_rows_can_be_scoped_like_every_other_page(db):
    from app.masking import scope_rows

    df = rd.load_hardship_cases(db)
    mine = scope_rows(df, "agent", {"agent_id": "AG-1"})
    assert set(mine["case_id"]) == {"C1", "C2"}
    assert set(scope_rows(df, "team_lead", {"team_id": "T-A"})["case_id"]) == {"C1", "C2", "C3"}


# ---- plain English -----------------------------------------------------------
@pytest.mark.parametrize(
    "ids, expected",
    [
        (["call:77#4"], ["Call transcript 77, turn 4"]),
        (["call:77#?"], ["Call transcript 77"]),
        (["note:55"], ["Agent note 55"]),
        (["contact:9"], ["Contact record 9"]),
        (["case:C1"], ["Case record C1"]),
        (["income:salary_credit_history"], ["Income data: salary credit history"]),
        (["deposit:acct_1"], ["Deposit data: acct 1"]),
        (["mystery:1"], ["mystery:1"]),
        ([], []),
        (None, []),
    ],
)
def test_evidence_ids_become_readable(ids, expected):
    assert rd.describe_evidence(ids) == expected


def test_evidence_accepts_numpy_and_pandas_lists():
    import numpy as np

    assert rd.describe_evidence(np.array(["note:1", "note:2"])) == ["Agent note 1", "Agent note 2"]
    assert rd.describe_evidence(5) == []  # not a list at all


def test_money_side_in_plain_english():
    lines = rd.describe_money({"payroll_change_pct": -0.62, "payroll_missed": True, "ei_deposit": True, "income_level": "clear"})
    assert lines[0] == "Last month's payroll was 62% lower than the three months before."
    assert "more than 14 days late" in " ".join(lines) and "Employment Insurance" in " ".join(lines)
    assert lines[-1].endswith("hardship: clear.")


def test_money_side_steady_and_higher_and_fallback():
    assert rd.describe_money({"payroll_change_pct": 0.01, "income_level": "none"})[0].startswith("Payroll is steady")
    assert "higher" in rd.describe_money({"payroll_change_pct": 0.2})[0]
    assert "lower" in rd.describe_money({"payroll_change_pct": None, "deposit_payroll_change_pct": -0.5})[0]  # falls back to deposits
    assert rd.describe_money({"income_level": "none"})[-1] == "Overall, the income data does not point to hardship."


def test_money_side_survives_missing_values():
    nan = float("nan")
    assert rd.describe_money({"payroll_change_pct": nan, "payroll_missed": nan, "ei_deposit": None, "income_level": None}) == []


def test_said_side_has_no_free_text():
    line = rd.describe_said({"text_level": "clear", "hardship_reason": "job_loss"})[0]
    assert line == "Hardship is clear in what they said (reason on file: job loss)."
    assert rd.describe_said({"text_level": "none"}) == ["Nothing they said recently points to hardship."]
    assert rd.describe_said({"text_level": "possible", "hardship_reason": None}) == ["Hardship is possible in what they said."]
    assert rd.describe_said({}) == []


# ---- summary -----------------------------------------------------------------
def test_summary_counts(db):
    s = rd.conflict_summary(rd.load_hardship_cases(db))
    assert s["conflicts"] == 2 and s["undecided_conflicts"] == 2
    assert s["by_type"] == {"text_hardship_income_stable": 1, "income_drop_not_disclosed": 1}
    assert s["hardship"] == {"possible": 2, "clear": 2}


def test_summary_of_nothing():
    for empty in (None, pd.DataFrame()):
        assert rd.conflict_summary(empty) == {"conflicts": 0, "by_type": {}, "hardship": {}, "undecided_conflicts": 0}


# ---- stay in step with Layer 3 -----------------------------------------------
def test_every_conflict_type_the_detector_can_write_has_an_explanation():
    source = (REPO_ROOT / "features" / "hardship_radar.py").read_text(encoding="utf-8")
    block = source.split("END                                                                       AS conflict_type")[0]
    written = set(re.findall(r"THEN '([a-z_]+)'", block.rsplit("CASE", 1)[1]))
    assert written, "could not find the conflict types in features/hardship_radar.py"
    assert written <= set(rd.CONFLICT_TEXT), f"no explanation for {written - set(rd.CONFLICT_TEXT)}"


def test_scoped_hardship_loading_matches_scope_rows(db):
    from app.masking import scope_rows

    everything = rd.load_hardship_cases(db)
    for role, user in [("agent", {"agent_id": "AG-1"}), ("team_lead", {"team_id": "T-A"}), ("team_lead", {"team_id": "T-B"}),
                       ("agent", {}), ("auditor", None)]:
        loaded = set(rd.load_hardship_cases(db, role=role, user=user)["case_id"])
        assert loaded == set(scope_rows(everything, role, user)["case_id"]), (role, user)


def test_every_contradiction_type_has_a_short_name_for_tables():
    assert set(rd.CONFLICT_SHORT) == set(rd.CONFLICT_TEXT)
    assert rd.conflict_label("income_drop_not_disclosed") == "Income dropped, not disclosed"
    assert rd.conflict_label("some_new_type") == "Some new type" and rd.conflict_label(None) == ""
