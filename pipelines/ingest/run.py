"""L1-01 — ingest all 31 released tables into the `raw` schema of the shared DuckDB file.

- CSV tables: read all-VARCHAR (sample_size=-1 scans every row, so no type-inference
  parse failures on mixed formats — curate() in pipelines/curate parses types later).
- Parquet tables: yearly-partitioned, read with union_by_name=true (absorbs schema
  drift between year files) and hive_partitioning=true (keeps the partition `year`
  column, since raw keeps data as delivered).
- call_transcripts JSON files (files/transcripts/YYYY/MM/<id>.json): the call-level
  CSV is ingested like any other CSV table; the per-call `turns` array is additionally
  flattened into raw.call_transcript_turns, one row per turn.

Every raw table gets four lineage columns: `ingest_batch_id` (one value per run of
this script), `ingest_record_hash` (md5 of the row's own columns, before the lineage
columns are added — used later to drop exact duplicates in curate),
`ingest_source_file` (path or glob the row came from, relative to the repo root so
it's identical across laptops) and `ingest_load_ts`.

They are prefixed because 14 source tables already ship their own `batch_id` and
`record_hash` columns; unprefixed, DuckDB silently renamed ours to `batch_id_1` /
`record_hash_1` on those tables only. Source columns are kept as delivered.

Run: `make ingest` (or `python -m pipelines.ingest.run`).
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import duckdb
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]


def _resolve(env_var: str, default: str) -> Path:
    p = Path(os.environ.get(env_var, default))
    return p if p.is_absolute() else REPO_ROOT / p


MAPLE_DATA_DIR = _resolve("MAPLE_DATA_DIR", "data/maple_data")
RELEASE_DIR = MAPLE_DATA_DIR / "maple_collections_release"
DATA_DIR = RELEASE_DIR / "data"
FILES_DIR = RELEASE_DIR / "files"
DUCKDB_PATH = _resolve("DUCKDB_PATH", "data/compass.duckdb")

BATCH_ID = time.strftime("ING_%Y%m%dT%H%M%S")

# Tables shipped as a single CSV file under data/<table>.csv.
CSV_TABLES = [
    "customers",
    "card_accounts",
    "loan_accounts",
    "deposit_accounts",
    "collections_cases",
    "contact_history",
    "promises_to_pay",
    "agent_notes",
    "call_transcripts",
    "voice_samples",
    "external",
    "model_scores",
    "offers",
    "metric_definitions",
    "benchmark_questions",
    "reference_documents",
    "hardship_programs",
    "qa_checklist",
    "agents",
    "case_assignment_history",
    "agent_shifts",
    "channel_capacity",
    "ops_events",
    "geo_reference",
    "code_lookups",
]

# Tables shipped as yearly-partitioned Parquet under data/<table>/year=YYYY/*.parquet.
PARQUET_TABLES = [
    "loan_instalments",
    "transactions",
    "card_statements",
    "account_monthly_snapshot",
    "bureau_history",
    "salary_credit_history",
]


LINEAGE_COLUMNS = ("ingest_batch_id", "ingest_record_hash", "ingest_source_file", "ingest_load_ts")


def _rel(path: Path) -> str:
    """Path relative to repo root, so source_file is identical on every laptop."""
    return str(path.relative_to(REPO_ROOT)) if path.is_relative_to(REPO_ROOT) else str(path)


def _finish(con: duckdb.DuckDBPyConnection, table: str) -> int:
    """Fail loudly if DuckDB renamed a lineage column (name collision with a source column)."""
    cols = {r[0] for r in con.execute(f"DESCRIBE raw.{table}").fetchall()}
    missing = [c for c in LINEAGE_COLUMNS if c not in cols]
    if missing:
        raise RuntimeError(f"raw.{table}: lineage columns {missing} missing — name collision with a source column?")
    return con.execute(f"SELECT count(*) FROM raw.{table}").fetchone()[0]


def ingest_csv(
    con: duckdb.DuckDBPyConnection, table: str, data_dir: Path = DATA_DIR, batch_id: str = BATCH_ID
) -> int:
    path = data_dir / f"{table}.csv"
    con.execute(
        f"""
        CREATE OR REPLACE TABLE raw.{table} AS
        WITH src AS (
            SELECT * FROM read_csv(?, header = true, all_varchar = true, sample_size = -1)
        )
        SELECT *,
               ? AS ingest_batch_id,
               md5(to_json(src)) AS ingest_record_hash,
               ? AS ingest_source_file,
               current_timestamp AS ingest_load_ts
        FROM src
        """,
        [str(path), batch_id, _rel(path)],
    )
    return _finish(con, table)


def ingest_parquet(
    con: duckdb.DuckDBPyConnection, table: str, data_dir: Path = DATA_DIR, batch_id: str = BATCH_ID
) -> int:
    glob = str(data_dir / table / "*" / "*.parquet")
    con.execute(
        f"""
        CREATE OR REPLACE TABLE raw.{table} AS
        WITH src AS (
            SELECT * FROM read_parquet(?, union_by_name = true, hive_partitioning = true)
        )
        SELECT *,
               ? AS ingest_batch_id,
               md5(to_json(src)) AS ingest_record_hash,
               ? AS ingest_source_file,
               current_timestamp AS ingest_load_ts
        FROM src
        """,
        [glob, batch_id, _rel(data_dir / table)],
    )
    return _finish(con, table)


def ingest_call_transcript_turns(
    con: duckdb.DuckDBPyConnection, files_dir: Path = FILES_DIR, batch_id: str = BATCH_ID
) -> int:
    """One row per turn, flattened from files/transcripts/YYYY/MM/<id>.json."""
    glob = str(files_dir / "transcripts" / "*" / "*" / "*.json")
    con.execute(
        """
        CREATE OR REPLACE TABLE raw.call_transcript_turns AS
        WITH src AS (
            SELECT * FROM read_json_auto(?, filename = true)
        ),
        exploded AS (
            SELECT transcript_id, contact_id, case_id, crm_customer_id, agent_id,
                   call_start_ts, call_end_ts, language, filename, unnest(turns) AS turn
            FROM src
        )
        SELECT transcript_id,
               contact_id,
               case_id,
               crm_customer_id,
               agent_id,
               call_start_ts,
               call_end_ts,
               language,
               turn.turn_index AS turn_index,
               turn.speaker AS speaker,
               turn.start_sec AS start_sec,
               turn.end_sec AS end_sec,
               turn.text AS text,
               turn.asr_confidence AS asr_confidence,
               turn.sentiment_score AS sentiment_score,
               turn.redacted_spans AS redacted_spans,
               ? AS ingest_batch_id,
               md5(to_json(turn)) AS ingest_record_hash,
               filename AS ingest_source_file,
               current_timestamp AS ingest_load_ts
        FROM exploded
        """,
        [glob, batch_id],
    )
    return _finish(con, "call_transcript_turns")


def main() -> None:
    if not DATA_DIR.is_dir():
        raise SystemExit(
            f"Dataset not found at {DATA_DIR}. Run P0-01 first "
            "(see PROJECT_PLAN.md section 9, or ask in chat for the download steps)."
        )

    DUCKDB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DUCKDB_PATH))
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")

    print(f"Ingesting into {DUCKDB_PATH} (batch_id={BATCH_ID})\n")
    counts: dict[str, int] = {}

    for table in CSV_TABLES:
        counts[table] = ingest_csv(con, table)
        print(f"  raw.{table:<28} {counts[table]:>12,} rows")

    for table in PARQUET_TABLES:
        counts[table] = ingest_parquet(con, table)
        print(f"  raw.{table:<28} {counts[table]:>12,} rows")

    counts["call_transcript_turns"] = ingest_call_transcript_turns(con)
    print(f"  raw.{'call_transcript_turns':<28} {counts['call_transcript_turns']:>12,} rows")

    con.close()

    print(f"\n{len(CSV_TABLES) + len(PARQUET_TABLES)} base tables + call_transcript_turns ingested.")
    print("Row counts logged above — cross-check against maple_collections_release/README.md "
          "'Contents' table and MANIFEST.csv row counts.")


if __name__ == "__main__":
    main()
