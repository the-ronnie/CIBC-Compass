"""Layer 2 query store — typed, fast tables for the Ask page and the benchmark.

The released CSVs are slow to query directly (~15 s for `contact_history`), so
`build()` caches each CSV table once as a typed DuckDB table in
`data/insight.duckdb`; the yearly Parquet tables stay as views over the files
(columnar, already fast). Types come from DuckDB auto-detection over every row
(`sample_size=-1`), the same way the organiser's `schema/load_duckdb.sql`
loads them, so the reference SQL in the released benchmark runs unchanged.

Everything Layer 2 runs goes through `connect()`:
    - read-only connection to `data/insight.duckdb` (the guard also enforces SELECT-only);
    - `compass.duckdb` attached read-only as catalog `compass` when it exists,
      so Layer 4 outputs (`gold.nba_recommendations`, `gold.compass_model_scores`)
      are queryable as `compass.gold.<table>`.

Once Layer 1 publishes `curated.*` / `gold.*`, point `TABLE_SOURCE` at them; the
semantic layer and the guard only know table *names*, not where they live.

Run: `python -m insight.store` (or `make l2store`) — a few minutes, one time.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import duckdb
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[1]


def _resolve(env_var: str, default: str) -> Path:
    p = Path(os.environ.get(env_var, default))
    return p if p.is_absolute() else REPO_ROOT / p


RELEASE_DIR = _resolve("MAPLE_DATA_DIR", "data/maple_data") / "maple_collections_release"
DATA_DIR = RELEASE_DIR / "data"
STORE_PATH = _resolve("INSIGHT_DUCKDB_PATH", "data/insight.duckdb")
COMPASS_PATH = _resolve("DUCKDB_PATH", "data/compass.duckdb")

# CSV tables cached as typed tables. `external` stays a view (630 MB, only used for
# identity matching, never by a benchmark question).
CACHED_CSV = [
    "customers",
    "card_accounts",
    "loan_accounts",
    "deposit_accounts",
    "collections_cases",
    "contact_history",
    "promises_to_pay",
    "agent_notes",
    "call_transcripts",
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
VIEW_CSV = ["external", "voice_samples"]
PARQUET_VIEWS = [
    "loan_instalments",
    "transactions",
    "card_statements",
    "account_monthly_snapshot",
    "bureau_history",
    "salary_credit_history",
]


def build(only: list[str] | None = None) -> None:
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(STORE_PATH))
    con.execute("SET memory_limit='6GB'")
    con.execute(f"SET temp_directory='{STORE_PATH.parent}/.duckdb_tmp'")

    def want(t: str) -> bool:
        return only is None or t in only

    for t in CACHED_CSV:
        if not want(t):
            continue
        started = time.time()
        con.execute(f"DROP VIEW IF EXISTS {t}")
        con.execute(
            f"CREATE OR REPLACE TABLE {t} AS "
            f"SELECT * FROM read_csv('{DATA_DIR}/{t}.csv', header=true, sample_size=-1)"
        )
        n = con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        print(f"{t:28s} {n:>10,} rows  {time.time() - started:6.1f}s", flush=True)

    for t in VIEW_CSV:
        if want(t):
            con.execute(
                f"CREATE OR REPLACE VIEW {t} AS "
                f"SELECT * FROM read_csv('{DATA_DIR}/{t}.csv', header=true, sample_size=-1)"
            )
    for t in PARQUET_VIEWS:
        if want(t):
            con.execute(
                f"CREATE OR REPLACE VIEW {t} AS SELECT * EXCLUDE (year) "
                f"FROM read_parquet('{DATA_DIR}/{t}/*/*.parquet', hive_partitioning=true, union_by_name=true)"
            )
    con.close()


def connect(read_only: bool = True, attach_compass: bool = False) -> duckdb.DuckDBPyConnection:
    """Connection Layer 2 runs questions on. `attach_compass=True` adds the `compass` catalog read-only
    (Layer 4 outputs); it is off by default because an attached file holds a lock that blocks other
    processes' writers (LLM-call log, audit log) for as long as the connection lives."""
    con = duckdb.connect(str(STORE_PATH), read_only=read_only)
    con.execute("SET memory_limit='4GB'")
    if attach_compass and COMPASS_PATH.exists():
        try:
            con.execute(f"ATTACH '{COMPASS_PATH}' AS compass (READ_ONLY)")
        except Exception:  # file locked by a writer / being rebuilt: base tables still work
            pass
    return con


def is_lock_error(e: BaseException) -> bool:
    """Another process holds the DuckDB file (Linux: 'lock'; Windows: 'File is already open' / 'used by another process')."""
    msg = str(e).lower()
    return any(k in msg for k in ("lock", "already open", "used by another process"))


def attach_compass(con: duckdb.DuckDBPyConnection) -> bool:
    """Attach compass.duckdb read-only as catalog `compass` (so `compass.gold.nba_recommendations` resolves).
    Returns False when the file is absent or locked by a writer; callers then answer without Layer 4 tables."""
    if not COMPASS_PATH.exists():
        return False
    if con.execute("SELECT count(*) FROM duckdb_databases() WHERE database_name = 'compass'").fetchone()[0]:
        return True
    for attempt in range(20):
        try:
            con.execute(f"ATTACH '{COMPASS_PATH}' AS compass (READ_ONLY)")
            return True
        except duckdb.IOException as e:
            if not is_lock_error(e):
                return False
            time.sleep(0.25 + 0.05 * attempt)
    return False


if __name__ == "__main__":
    import sys

    build(sys.argv[1:] or None)
