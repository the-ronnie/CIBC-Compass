"""L1-04 curate rules on tiny synthetic raw tables (no real dataset needed)."""
import datetime

import duckdb
import pytest

from pipelines.curate.run import curate_table, date_from_text, prepare, std_columns
from pipelines.ingest.run import ingest_csv


@pytest.mark.parametrize("raw,expected", [
    ("2026-06-30", datetime.date(2026, 6, 30)),
    ("20260630", datetime.date(2026, 6, 30)),
    ("06/30/2026", datetime.date(2026, 6, 30)),   # month-first, unambiguous (30 > 12)
    ("30/06/2026", datetime.date(2026, 6, 30)),   # day-first, unambiguous
    ("05/06/2026", None),                         # ambiguous -> NULL, never guessed
    ("not a date", None),
])
def test_date_from_text(raw, expected):
    expr = date_from_text("v")
    assert duckdb.connect().execute(f"SELECT {expr} FROM (SELECT ?::VARCHAR v)", [raw]).fetchone()[0] == expected


@pytest.fixture
def con(tmp_path):
    (tmp_path / "customers.csv").write_text(
        "crm_customer_id,last_name,cdc_operation,is_deleted,effective_from_ts,last_profile_update_ts,date_of_birth\n"
        "AAA-0001,Côté,U,false,2024-01-01 00:00:00,2024-01-01 00:00:00,1980-05-06\n"
        "AAA-0001,Côté,U,false,2024-01-01 00:00:00,2024-01-01 00:00:00,1980-05-06\n"   # exact duplicate
        "AAA-0002,Smith,D,true,2024-01-01 00:00:00,2024-01-01 00:00:00,not-a-date\n",  # CDC delete
        encoding="utf-8",  # Windows defaults to cp1252, which DuckDB rejects as invalid UTF-8
    )
    (tmp_path / "collections_cases.csv").write_text(
        "case_id,coll_customer_ref\nCS-1,AAA-0001\nCS-2,ZZZ-9999\n", encoding="utf-8"
    )
    (tmp_path / "contact_history.csv").write_text(
        "contact_id,case_id,crm_customer_id\n"
        "CT-1,CS-1,AAA-0001\n"
        "CT-2,CS-1X,AAA-0001\n"   # orphan case id -> nulled + flagged, row kept
        "CT-3,CS-2,AAA-0002\n",    # customer deleted in CRM -> flagged
        encoding="utf-8",
    )
    c = duckdb.connect()
    c.execute("CREATE SCHEMA raw")
    for t in ("customers", "collections_cases", "contact_history"):
        ingest_csv(c, t, data_dir=tmp_path, batch_id="ING_TEST")
    prepare(c)
    return c


def test_customers_drop_duplicates_and_cdc_deletes_to_quarantine(con):
    stats = curate_table(con, "customers", {"date_of_birth": "DATE"}, [])

    assert (stats["rows_in"], stats["rows_out"]) == (3, 1)
    reasons = con.execute("SELECT reason, action, raw_row IS NOT NULL FROM curated._quarantine ORDER BY 1").fetchall()
    assert reasons == [("cdc_deleted", "dropped", True), ("exact_duplicate", "dropped", True)]
    dropped = con.execute("SELECT count(*) FROM curated._quarantine WHERE action = 'dropped'").fetchone()[0]
    assert dropped == stats["rows_in"] - stats["rows_out"]
    assert con.execute("SELECT date_of_birth FROM curated.customers").fetchone()[0] == datetime.date(1980, 5, 6)


def test_cast_failures_are_counted_not_raised(con):
    curate_table(con, "customers", {"date_of_birth": "DATE"}, [])
    # 'not-a-date' is on the dropped CDC row but the count covers every raw value.
    assert con.execute("SELECT column_name, failed_values FROM ops.curate_cast_failures").fetchall() == [
        ("date_of_birth", 1)
    ]


def test_orphan_case_id_is_nulled_and_flagged_but_row_kept(con):
    stats = curate_table(con, "contact_history", {}, [])

    assert stats["rows_out"] == 3
    rows = dict(con.execute("SELECT contact_id, case_id FROM curated.contact_history").fetchall())
    assert rows == {"CT-1": "CS-1", "CT-2": None, "CT-3": "CS-2"}
    flags = dict(con.execute("SELECT contact_id, dq_flags FROM curated.contact_history").fetchall())
    assert flags["CT-1"] == []
    assert flags["CT-2"] == ["orphan_case_id"]
    assert flags["CT-3"] == ["customer_deleted_in_crm"]
    assert con.execute(
        "SELECT reason, action, detail FROM curated._quarantine WHERE table_name = 'contact_history'"
    ).fetchall() == [("orphan_case_id", "value_nulled", "case_id=CS-1X")]


def test_case_on_customer_missing_from_crm_is_kept_and_flagged(con):
    curate_table(con, "collections_cases", {}, [])

    assert dict(con.execute("SELECT case_id, dq_flags FROM curated.collections_cases").fetchall()) == {
        "CS-1": [], "CS-2": ["customer_not_in_crm"]
    }


def test_std_columns_come_from_the_mapping(con):
    lines = [{"source_column": "last_name", "standard_field": "family_name", "transform": "name_upper", "params": {}}]
    curate_table(con, "customers", {}, lines)

    assert con.execute("SELECT std_family_name FROM curated.customers").fetchone()[0] == "COTE"


def test_two_sources_for_one_field_become_a_list():
    lines = [
        {"source_column": "secondary_phone_raw", "standard_field": "alt_phone_e164", "transform": "phone_to_e164"},
        {"source_column": "work_phone_raw", "standard_field": "alt_phone_e164", "transform": "phone_to_e164"},
    ]
    cols = std_columns(lines)
    assert list(cols) == ["std_alt_phone_e164"]
    assert cols["std_alt_phone_e164"].startswith("list_filter([")


def test_channel_renamed_upstream_is_repaired_and_flagged(tmp_path):
    (tmp_path / "contact_history.csv").write_text(
        "contact_id,case_id,crm_customer_id,channel,channel_v2\n"
        "CT-1,,,call,\n"
        "CT-2,,,,call\n",   # after REL-0926 the value arrives in channel_v2 only
        encoding="utf-8",
    )
    (tmp_path / "customers.csv").write_text("crm_customer_id,cdc_operation,is_deleted\n", encoding="utf-8")
    (tmp_path / "collections_cases.csv").write_text("case_id,coll_customer_ref\n", encoding="utf-8")
    c = duckdb.connect()
    c.execute("CREATE SCHEMA raw")
    for t in ("customers", "collections_cases", "contact_history"):
        ingest_csv(c, t, data_dir=tmp_path, batch_id="ING_TEST")
    prepare(c)
    curate_table(c, "contact_history", {}, [])
    rows = dict(c.execute("SELECT contact_id, channel FROM curated.contact_history").fetchall())
    assert rows == {"CT-1": "call", "CT-2": "call"}
    flags = dict(c.execute("SELECT contact_id, dq_flags FROM curated.contact_history").fetchall())
    assert flags["CT-2"] == ["channel_from_channel_v2"] and flags["CT-1"] == []
