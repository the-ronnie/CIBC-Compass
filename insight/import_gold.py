"""Load Layer 4 outputs exported as Parquet into this laptop's compass.duckdb — L2-12 helper.

Not every laptop can rebuild Layer 4 (it needs the full raw ingest, ~10 GB). The owner exports the two gold
tables as small Parquet files; this loads them so Ask can query `compass.gold.nba_recommendations` and
`compass.gold.compass_model_scores`:

    python -m insight.import_gold <folder with nba_recommendations.parquet and compass_model_scores.parquet>

Exporting (on the machine that built them):

    python -c "import duckdb; c=duckdb.connect('data/compass.duckdb', read_only=True); \\
      [c.execute(f\\"COPY gold.{t} TO '{t}.parquet' (FORMAT parquet)\\") for t in ('nba_recommendations','compass_model_scores')]"
"""

from __future__ import annotations

import sys
from pathlib import Path

from insight import store
from insight.audit import _open

TABLES = ("nba_recommendations", "compass_model_scores")


def import_gold(folder: Path) -> dict[str, int]:
    folder = Path(folder)
    missing = [t for t in TABLES if not (folder / f"{t}.parquet").exists()]
    if missing:
        raise FileNotFoundError(f"missing in {folder}: {', '.join(t + '.parquet' for t in missing)}")
    con = _open()  # waits for the single-writer lock like the audit log does
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS gold")
        counts = {}
        for t in TABLES:
            con.execute(f"CREATE OR REPLACE TABLE gold.{t} AS SELECT * FROM read_parquet('{(folder / f'{t}.parquet').as_posix()}')")
            counts[t] = con.execute(f"SELECT count(*) FROM gold.{t}").fetchone()[0]
        return counts
    finally:
        con.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for table, n in import_gold(Path(sys.argv[1])).items():
        print(f"gold.{table}: {n:,} rows -> {store.COMPASS_PATH}")
