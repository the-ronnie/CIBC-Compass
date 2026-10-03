"""Load a Layer 3-4 export (Parquet) into this laptop's data/compass.duckdb.

    python -m decisioning.import_exports exports/layer4

Every `<schema>.<table>.parquet` in the folder becomes `<schema>.<table>`
(replacing any older copy). Files without a schema prefix (the two copies kept
for insight/import_gold.py) are skipped. Waits for the DuckDB writer lock, so
it can run while the app is open in another process.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb

from features.db import DUCKDB_PATH


def _open(retries: int = 60) -> duckdb.DuckDBPyConnection:
    for attempt in range(retries):
        try:
            return duckdb.connect(str(DUCKDB_PATH))
        except duckdb.IOException as e:
            if "lock" not in str(e).lower() and "being used" not in str(e).lower():
                raise
            time.sleep(1)
    raise SystemExit("data/compass.duckdb stayed locked for a minute — close the process using it and retry")


def import_folder(folder: Path) -> dict[str, int]:
    folder = Path(folder)
    files = sorted(p for p in folder.glob("*.*.parquet"))
    if not files:
        raise SystemExit(f"no <schema>.<table>.parquet files in {folder}")
    DUCKDB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = _open()
    counts = {}
    try:
        for f in files:
            schema, table = f.name[: -len(".parquet")].split(".", 1)
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
            con.execute(f"CREATE OR REPLACE TABLE {schema}.{table} AS SELECT * FROM read_parquet('{f.as_posix()}')")
            counts[f"{schema}.{table}"] = con.execute(f"SELECT count(*) FROM {schema}.{table}").fetchone()[0]
    finally:
        con.close()
    return counts


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for name, n in import_folder(Path(sys.argv[1])).items():
        print(f"{name:40s} {n:>9,} rows")
    print(f"-> {DUCKDB_PATH}")
