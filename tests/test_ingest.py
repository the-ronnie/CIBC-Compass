"""L1-01 tests — exercise the ingest SQL against tiny synthetic fixtures, not the
real ~9 GB dataset, so `make check` stays fast and doesn't require P0-01 to have
run on this machine.
"""
import json

import duckdb
import pytest

from pipelines.ingest.run import (
    CSV_TABLES,
    PARQUET_TABLES,
    ingest_call_transcript_turns,
    ingest_csv,
    ingest_parquet,
)


def test_table_lists_cover_31_tables_no_overlap():
    assert len(CSV_TABLES) + len(PARQUET_TABLES) == 31
    assert set(CSV_TABLES).isdisjoint(PARQUET_TABLES)
    assert len(set(CSV_TABLES)) == len(CSV_TABLES)
    assert len(set(PARQUET_TABLES)) == len(PARQUET_TABLES)


def test_ingest_csv_adds_lineage_columns_and_content_hash(tmp_path):
    (tmp_path / "widgets.csv").write_text("id,amount\n1,10.50\n2,20.00\n1,10.50\n", encoding="utf-8")
    con = duckdb.connect()
    con.execute("CREATE SCHEMA raw")

    n = ingest_csv(con, "widgets", data_dir=tmp_path, batch_id="ING_TEST")

    assert n == 3
    rows = con.execute(
        "SELECT id, amount, ingest_batch_id, ingest_record_hash, ingest_source_file, ingest_load_ts "
        "FROM raw.widgets ORDER BY id"
    ).fetchall()
    assert all(r[2] == "ING_TEST" for r in rows)
    assert all(str(tmp_path) in r[4] for r in rows)
    assert all(r[5] is not None for r in rows)
    # Row 1 and row 3 are identical content -> identical record_hash (used later to
    # drop exact duplicates in curate). Sorted by id, the two id=1 rows land at [0]
    # and [1]; the id=2 row (different content) lands at [2].
    assert rows[0][3] == rows[1][3]
    assert rows[0][3] != rows[2][3]
    # All columns are read as VARCHAR, even numeric-looking ones -- no parse failures.
    assert isinstance(rows[0][1], str)


def test_ingest_csv_all_varchar_survives_mixed_formats(tmp_path):
    # Mixed date formats / an impossible date must not raise at ingest time --
    # that's curate's job (L1-04), not ingest's.
    (tmp_path / "events.csv").write_text("id,event_date\n1,2026-01-05\n2,01/05/2026\n3,not-a-date\n", encoding="utf-8")
    con = duckdb.connect()
    con.execute("CREATE SCHEMA raw")

    n = ingest_csv(con, "events", data_dir=tmp_path, batch_id="ING_TEST")

    assert n == 3


def test_ingest_parquet_union_by_name_absorbs_schema_drift(tmp_path):
    con = duckdb.connect()
    con.execute("CREATE SCHEMA raw")

    year_2024 = tmp_path / "balances" / "year=2024"
    year_2025 = tmp_path / "balances" / "year=2025"
    year_2024.mkdir(parents=True)
    year_2025.mkdir(parents=True)
    con.execute(f"COPY (SELECT 1 AS account_id, 100.0 AS balance) TO '{year_2024 / 'part-000.parquet'}'")
    # 2025 file has an extra column -- union_by_name must absorb this, not error.
    con.execute(
        f"COPY (SELECT 2 AS account_id, 200.0 AS balance, 'CAD' AS currency) "
        f"TO '{year_2025 / 'part-000.parquet'}'"
    )

    n = ingest_parquet(con, "balances", data_dir=tmp_path, batch_id="ING_TEST")

    assert n == 2
    cols = {c[0] for c in con.execute("DESCRIBE raw.balances").fetchall()}
    assert {"account_id", "balance", "currency", "year", "ingest_batch_id", "ingest_record_hash"} <= cols


def test_source_batch_id_and_record_hash_kept_alongside_lineage(tmp_path):
    # 14 released tables ship their own batch_id/record_hash; both must survive
    # untouched next to ours, with no silent `_1` renaming.
    (tmp_path / "accounts.csv").write_text("id,batch_id,record_hash\n1,SRC_B1,abc\n", encoding="utf-8")
    con = duckdb.connect()
    con.execute("CREATE SCHEMA raw")

    ingest_csv(con, "accounts", data_dir=tmp_path, batch_id="ING_TEST")

    row = con.execute(
        "SELECT batch_id, record_hash, ingest_batch_id FROM raw.accounts"
    ).fetchone()
    assert row[:2] == ("SRC_B1", "abc")
    assert row[2] == "ING_TEST"
    cols = [c[0] for c in con.execute("DESCRIBE raw.accounts").fetchall()]
    assert not any(c.endswith("_1") for c in cols)


def test_ingest_call_transcript_turns_one_row_per_turn(tmp_path):
    transcripts_dir = tmp_path / "transcripts" / "2026" / "01"
    transcripts_dir.mkdir(parents=True)
    payload = {
        "transcript_id": "T-1",
        "contact_id": "CT-1",
        "case_id": "CS-1",
        "crm_customer_id": "CUST-1",
        "agent_id": "AG-1",
        "call_start_ts": "2026-01-02 10:00:00",
        "call_end_ts": "2026-01-02 10:01:00",
        "language": "en-CA",
        "turns": [
            {"turn_index": 1, "speaker": "agent", "start_sec": 0.0, "end_sec": 2.0,
             "text": "Hello", "asr_confidence": 0.9, "sentiment_score": 0.1, "redacted_spans": []},
            {"turn_index": 2, "speaker": "customer", "start_sec": 2.5, "end_sec": 4.0,
             "text": "Hi", "asr_confidence": 0.95, "sentiment_score": 0.2, "redacted_spans": []},
        ],
    }
    (transcripts_dir / "t1.json").write_text(json.dumps(payload), encoding="utf-8")

    con = duckdb.connect()
    con.execute("CREATE SCHEMA raw")

    n = ingest_call_transcript_turns(con, files_dir=tmp_path, batch_id="ING_TEST")

    assert n == 2
    turns = con.execute(
        "SELECT transcript_id, turn_index, speaker, text FROM raw.call_transcript_turns ORDER BY turn_index"
    ).fetchall()
    assert turns == [("T-1", 1, "agent", "Hello"), ("T-1", 2, "customer", "Hi")]
    # Call-level context is repeated on every turn (features/text/transcripts.py reads it).
    ctx = con.execute(
        "SELECT DISTINCT contact_id, case_id, crm_customer_id, call_end_ts::VARCHAR, language "
        "FROM raw.call_transcript_turns"
    ).fetchall()
    assert ctx == [("CT-1", "CS-1", "CUST-1", "2026-01-02 10:01:00", "en-CA")]
