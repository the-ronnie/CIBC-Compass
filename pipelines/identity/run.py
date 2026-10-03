"""Identity resolution (Layer 1). Pass 1 (L1-06): exact keys -> gold.identity_links v0.

Run: `make match` (after `make curate`).
"""

from __future__ import annotations

import json

import duckdb

from pipelines.identity import exact
from pipelines.ingest.run import DUCKDB_PATH, REPO_ROOT


def main() -> None:
    con = duckdb.connect(str(DUCKDB_PATH))
    tmp = REPO_ROOT / "data" / "duckdb_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    con.execute("SET memory_limit = '4GB'")
    con.execute(f"SET temp_directory = '{tmp.as_posix()}'")
    con.execute("SET preserve_insertion_order = false")
    if not con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'curated' AND table_name = 'customers'"
    ).fetchone()[0]:
        raise SystemExit("curated.customers not found — run `make curate` first.")
    metrics = exact.run(con)
    con.close()
    print(json.dumps(metrics, indent=1))
    print("\ngold.identity_links v0 published (join facts via gold.crm_golden_id or "
          "identity_links(source_system, source_key)).")


if __name__ == "__main__":
    main()
