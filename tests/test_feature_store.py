"""Feature store tests — L3-02 registry refusal, L3-04 point-in-time, L3-08 parity.

The registry tests need no data. The point-in-time and parity tests run on a
tiny in-memory DuckDB with hand-made rows, so they work on a fresh clone too.
"""
from pathlib import Path

import duckdb
import pytest
import yaml

from features.registry import ProtectedFeatureError, load_registry

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write_registry(tmp_path: Path, sources: list[str], feature_name: str = "some_feature") -> Path:
    reg = {
        "version": 1,
        "groups": [
            {
                "name": "bad_group",
                "entity": "case",
                "sql": "features/sql/case_entry.sql",
                "owner": "test",
                "logic_version": 1,
                "freshness": "daily",
                "type": "structured",
                "sources": sources,
                "features": [{"name": feature_name, "dtype": "int", "description": "x", "reason": "x"}],
            }
        ],
    }
    path = tmp_path / "registry.yaml"
    path.write_text(yaml.safe_dump(reg), encoding="utf-8")
    return path


def test_real_registry_loads_and_has_no_blocked_sources():
    groups = load_registry()
    assert len(groups) >= 5
    names = [f.name for g in groups for f in g.features]
    assert len(names) == len(set(names)), "duplicate feature names across groups"


def test_every_registered_sql_file_exists():
    for g in load_registry():
        assert (REPO_ROOT / g.sql).is_file(), g.sql


@pytest.mark.parametrize(
    "source",
    [
        "customers.gender_code",          # protected attribute
        "deposit_accounts.ccb_deposit_flag",  # protected (child benefit)
        "customers.age",                  # proxy
        "customers.fsa",                  # proxy
        "customers.vulnerability_flag",   # routing-only: rules yes, models no
        "collections_cases.language_of_service",
    ],
)
def test_registry_refuses_blocked_source(tmp_path, source):
    with pytest.raises(ProtectedFeatureError):
        load_registry(_write_registry(tmp_path, ["collections_cases.case_id", source]))


def test_registry_refuses_feature_named_like_a_protected_column(tmp_path):
    with pytest.raises(ProtectedFeatureError):
        load_registry(_write_registry(tmp_path, ["collections_cases.case_id"], feature_name="marital_status"))


# --- point-in-time + parity on a toy database --------------------------------

@pytest.fixture()
def toy_con():
    con = duckdb.connect()
    con.execute("CREATE SCHEMA src; CREATE SCHEMA features")
    con.execute(
        """
        CREATE TABLE src.promises_to_pay AS SELECT * FROM (VALUES
            ('P1', 'C1', '2026-01-05 10:00:00', '2026-01-20 00:00:00', 'broken', '0.5'),
            ('P2', 'C1', '2026-02-10 10:00:00', '2026-03-01 00:00:00', 'kept',   '1.0'),
            ('P3', 'C1', '2026-04-01 10:00:00', '2026-04-20 00:00:00', 'broken', '0.8')
        ) t(ptp_id, crm_customer_id, ptp_created_ts, status_ts, ptp_status, ptp_to_overdue_ratio)
        """
    )
    con.execute(
        """
        CREATE TABLE features.spine AS SELECT * FROM (VALUES
            ('CASE-A', 'C1', DATE '2026-02-15'),
            ('CASE-B', 'C1', DATE '2026-05-01')
        ) t(case_id, crm_customer_id, as_of_date)
        """
    )
    return con


def _promise_features(con):
    sql = (REPO_ROOT / "features" / "sql" / "promise_history.sql").read_text(encoding="utf-8")
    return {
        r[0]: r
        for r in con.execute(
            "SELECT case_id, ptp_made_12m, ptp_kept_12m, ptp_broken_12m FROM ("
            + sql.replace("{spine_alias}", "features.spine").replace("{spine}", "features.spine")
            + ") ORDER BY case_id"
        ).fetchall()
    }


def test_point_in_time_uses_only_what_was_known(toy_con):
    rows = _promise_features(toy_con)
    # On 15 Feb: P1 broken (known 20 Jan), P2 made but its 'kept' status only on 1 Mar.
    assert rows["CASE-A"][1:] == (2, 0, 1)
    # On 1 May: all three made, P2 kept, P1 and P3 broken.
    assert rows["CASE-B"][1:] == (3, 1, 2)


def test_adding_later_data_does_not_change_past_features(toy_con):
    before = _promise_features(toy_con)["CASE-A"]
    toy_con.execute(
        "INSERT INTO src.promises_to_pay VALUES "
        "('P4', 'C1', '2026-06-01 09:00:00', '2026-06-10 00:00:00', 'broken', '0.2')"
    )
    after = _promise_features(toy_con)["CASE-A"]
    assert before == after  # leakage test: a past as_of_date is frozen


def test_alias_spine_counts_a_persons_other_crm_record(toy_con):
    """Two CRM records of one person (same golden_id): promises on either count once."""
    toy_con.execute(
        "INSERT INTO src.promises_to_pay VALUES "
        "('P9', 'C1-DUP', '2026-01-10 10:00:00', '2026-01-25 00:00:00', 'broken', '0.4')"
    )
    toy_con.execute(
        "CREATE TABLE features.spine_alias AS SELECT case_id, as_of_date, crm_customer_id FROM features.spine "
        "UNION ALL SELECT case_id, as_of_date, 'C1-DUP' FROM features.spine"
    )
    sql = (REPO_ROOT / "features" / "sql" / "promise_history.sql").read_text(encoding="utf-8")
    sql = sql.replace("{spine_alias}", "features.spine_alias").replace("{spine}", "features.spine")
    rows = dict(toy_con.execute(f"SELECT case_id, ptp_broken_12m FROM ({sql})").fetchall())
    assert rows["CASE-A"] == 2   # P1 (own record) + P9 (the duplicate record)
