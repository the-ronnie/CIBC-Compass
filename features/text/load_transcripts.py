"""Flatten call-transcript JSON files to one row per turn → features.transcript_turns.

Uses raw.call_transcript_turns if Layer 1 ingest (L1-01) already built it;
otherwise reads files/transcripts/YYYY/MM/<id>.json directly with DuckDB.

Run: python -m features.text.load_transcripts
"""

from __future__ import annotations

import time

from features.db import DATA_DIR, _table_exists, connect


def load_turns(con) -> int:
    if _table_exists(con, "raw", "call_transcript_turns"):
        con.execute("CREATE OR REPLACE TABLE features.transcript_turns AS SELECT * FROM raw.call_transcript_turns")
    else:
        pattern = (DATA_DIR / "files" / "transcripts" / "*" / "*" / "*.json").as_posix()
        con.execute(
            f"""
            CREATE OR REPLACE TABLE features.transcript_turns AS
            WITH f AS (
                SELECT transcript_id::VARCHAR AS transcript_id, contact_id, case_id, crm_customer_id,
                       TRY_CAST(call_start_ts AS TIMESTAMP) AS call_start_ts,
                       TRY_CAST(call_end_ts AS TIMESTAMP)   AS call_end_ts,
                       language, unnest(turns) AS t
                FROM read_json('{pattern}', format = 'auto', union_by_name = true,
                               maximum_object_size = 16777216)
            )
            SELECT transcript_id, contact_id, case_id, crm_customer_id, call_start_ts, call_end_ts, language,
                   t.turn_index::INTEGER AS turn_index, t.speaker AS speaker,
                   t.start_sec::DOUBLE AS start_sec, t.end_sec::DOUBLE AS end_sec,
                   t.text AS text, t.sentiment_score::DOUBLE AS sentiment_score
            FROM f
            """
        )
    return con.execute("SELECT count(*), count(DISTINCT transcript_id) FROM features.transcript_turns").fetchone()


def main() -> None:
    t0 = time.time()
    con = connect()
    turns, calls = load_turns(con)
    print(f"features.transcript_turns: {turns:,} turns from {calls:,} calls ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
