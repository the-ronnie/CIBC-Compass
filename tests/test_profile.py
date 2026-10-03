"""L1-02 tests — profiler on a tiny synthetic raw table (no real dataset needed)."""
import json

import duckdb

from pipelines.dq.profile import profile_table, wants_shapes
from pipelines.ingest.run import ingest_csv


def _raw_people(tmp_path):
    (tmp_path / "people.csv").write_text(
        "person_id,date_of_birth,city\n"
        "0012345678,1990-01-05,Toronto\n"
        "12345678,05/01/1990,\n"          # leading zeros lost; different date format
        "0012345678,1990-01-05,Toronto\n"  # exact duplicate of row 1
        "0099999999,,Ottawa\n", encoding="utf-8")
    con = duckdb.connect()
    con.execute("CREATE SCHEMA raw")
    ingest_csv(con, "people", data_dir=tmp_path, batch_id="ING_TEST")
    return con


def test_table_level_counts_and_exact_duplicates(tmp_path):
    con = _raw_people(tmp_path)

    table_row, _ = profile_table(con, "people")

    assert table_row["row_count"] == 4
    assert table_row["column_count"] == 3  # lineage columns excluded
    assert table_row["exact_duplicate_rows"] == 1
    assert table_row["ingest_batch_id"] == "ING_TEST"


def test_column_nulls_blanks_and_format_shapes(tmp_path):
    con = _raw_people(tmp_path)

    _, cols = profile_table(con, "people")
    by_name = {c["column_name"]: c for c in cols}

    dob = by_name["date_of_birth"]
    assert dob["null_count"] + dob["blank_count"] == 1
    assert dob["null_pct"] == 25.0
    assert dob["n_shapes"] == 2
    shapes = {s["shape"]: s["count"] for s in json.loads(dob["top_shapes"])}
    assert shapes == {"9999-99-99": 2, "99/99/9999": 1}

    pid = by_name["person_id"]
    assert {s["shape"] for s in json.loads(pid["top_shapes"])} == {"9999999999", "99999999"}

    # Free-text-ish columns (city) don't get shape profiling.
    assert by_name["city"]["top_shapes"] is None


def test_duplicate_and_null_keys(tmp_path, monkeypatch):
    import pipelines.dq.profile as prof

    monkeypatch.setitem(prof.KEY_COLUMNS, "people", ["person_id"])
    con = _raw_people(tmp_path)

    table_row, _ = profile_table(con, "people")

    assert table_row["key_columns"] == "person_id"
    assert table_row["duplicate_keys"] == 1
    assert table_row["null_keys"] == 0


def test_shape_column_selection():
    assert wants_shapes("date_of_birth", "VARCHAR")
    assert wants_shapes("primary_phone_raw", "VARCHAR")
    assert wants_shapes("src_customer_ref", "VARCHAR")
    assert wants_shapes("contact_ts_utc", "VARCHAR")
    assert not wants_shapes("national_id_hash", "VARCHAR")
    assert not wants_shapes("first_name", "VARCHAR")
    assert not wants_shapes("month_end_balance_m01", "VARCHAR")
    assert wants_shapes("month_end_date", "VARCHAR")
    assert not wants_shapes("call_start_ts", "TIMESTAMP")
