"""Shared DuckDB connection + source resolution for Layers 3-4.

Feature SQL and the decisioning code never name a physical table directly.
They read from the `src` schema, a set of views that point at the best layer
available on this machine, in this order:

    curated.<table>  (L1-04, once Rohan's curate stage has run)
    raw.<table>      (L1-01 ingest)
    the released file itself (CSV read as all-VARCHAR, Parquet by year)

So Layers 3-4 can run before Layer 1 lands, and switch to curated data with no
code change: rerun `python -m features.materialise` after `make curate`.
Because a source may be all-VARCHAR, feature SQL always uses TRY_CAST.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import duckdb
import yaml
from dotenv import load_dotenv

load_dotenv()

# Windows consoles default to cp1252: a stray non-ASCII character in a print
# must never crash a pipeline step (the data work is already done by then).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

REPO_ROOT = Path(__file__).resolve().parents[1]


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


DUCKDB_PATH = _resolve(os.environ.get("DUCKDB_PATH", "data/compass.duckdb"))
DATA_DIR = _resolve(os.environ.get("MAPLE_DATA_DIR", "data/maple_data")) / "maple_collections_release"

# Tables Layers 3-4 read. Parquet tables are folders partitioned by year.
CSV_TABLES = [
    "customers",
    "collections_cases",
    "promises_to_pay",
    "contact_history",
    "agent_notes",
    "call_transcripts",
    "model_scores",
    "hardship_programs",
    "channel_capacity",
    "agent_shifts",
    "agents",
    "deposit_accounts",
    "code_lookups",
]
PARQUET_TABLES = [
    "salary_credit_history",
    "account_monthly_snapshot",
    "bureau_history",
    "card_statements",
    "loan_instalments",
]


def load_settings() -> dict:
    with open(REPO_ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def snapshot_date() -> str:
    return str(load_settings().get("snapshot_date") or "2026-09-28")


def _table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    ).fetchone()
    return bool(row and row[0])


def _file_source(table: str) -> str | None:
    if table in PARQUET_TABLES:
        folder = DATA_DIR / "data" / table
        if folder.is_dir():
            return f"read_parquet('{folder.as_posix()}/*/*.parquet', hive_partitioning = true, union_by_name = true)"
        return None
    path = DATA_DIR / "data" / f"{table}.csv"
    if path.is_file():
        # all_varchar: never fail on a bad value; feature SQL TRY_CASTs instead.
        return f"read_csv('{path.as_posix()}', header = true, all_varchar = true)"
    return None


def connect(read_only: bool = False, memory_limit: str = "3GB") -> duckdb.DuckDBPyConnection:
    """Open the shared DuckDB file and (re)point the `src` views."""
    DUCKDB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DUCKDB_PATH), read_only=read_only)
    con.execute(f"SET memory_limit = '{memory_limit}'")
    tmp = REPO_ROOT / "data" / "duckdb_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory = '{tmp.as_posix()}'")
    con.execute("SET preserve_insertion_order = false")
    con.execute("SET enable_progress_bar = false")
    if not read_only:
        register_sources(con)
        for schema in ("features", "gold", "ops"):
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    return con


def register_sources(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Create `src.<table>` views; returns {table: layer used} for logging."""
    con.execute("CREATE SCHEMA IF NOT EXISTS src")
    used: dict[str, str] = {}
    for table in CSV_TABLES + PARQUET_TABLES:
        if _table_exists(con, "curated", table):
            body, layer = f"SELECT * FROM curated.{table}", "curated"
        elif _table_exists(con, "raw", table):
            body, layer = f"SELECT * FROM raw.{table}", "raw"
        else:
            src = _file_source(table)
            if src is None:
                continue
            body, layer = f"SELECT * FROM {src}", "file"
        con.execute(f"CREATE OR REPLACE VIEW src.{table} AS {body}")
        used[table] = layer
    return used
