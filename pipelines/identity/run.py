"""Identity resolution (Layer 1): `make match` runs all three passes and publishes gold.identity_links.

    pass 1  exact keys, each checked against identity       (L1-06, pipelines/identity/exact.py)
    pass 2  Splink over every identity record               (L1-07, pipelines/identity/probabilistic.py)
    pass 3  clustering with pair-wise validation + size cap (L1-08, pipelines/identity/cluster.py)
    review  queue of pairs for a person + their decisions     (L1-09, pipelines/identity/review.py)

Run after `make curate`. ~2-3 minutes.
"""

from __future__ import annotations

import json

import duckdb

from pipelines.identity import cluster, exact, probabilistic, review
from pipelines.ingest.run import DUCKDB_PATH, REPO_ROOT


def _connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(DUCKDB_PATH))
    tmp = REPO_ROOT / "data" / "duckdb_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    con.execute("SET memory_limit = '4GB'")
    con.execute(f"SET temp_directory = '{tmp.as_posix()}'")
    con.execute("SET preserve_insertion_order = false")
    return con


def main() -> None:
    con = _connect()
    if not con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'curated' AND table_name = 'customers'"
    ).fetchone()[0]:
        raise SystemExit("curated.customers not found — run `make curate` first.")
    print("pass 1 (exact):", json.dumps({k: v for k, v in exact.run(con).items() if k in (
        "labelled_duplicates_merged_pct", "clusters_with_conflicting_crm_dob", "seconds")}))
    con.close()  # pass 2 attaches this file read-only from its own work database

    probabilistic.main()

    con = _connect()
    metrics = cluster.run(con)
    metrics["review_queue"] = review.build_queue(con)  # reuses pass 3's temp tables on this connection
    con.close()
    print("pass 3 (clustered):", json.dumps(metrics, indent=1))
    print("\ngold.identity_links v1 + gold.identity_relationships published "
          "(join facts via gold.crm_golden_id or identity_links(source_system, source_key)).")


if __name__ == "__main__":
    main()
