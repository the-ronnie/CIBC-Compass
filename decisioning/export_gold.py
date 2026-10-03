"""Export Layer 3-4 outputs as Parquet for laptops that can't rebuild them.

Writes data/exports/layer4/<schema>.<table>.parquet (zstd) plus the two files
named the way insight/import_gold.py expects (nba_recommendations.parquet,
compass_model_scores.parquet). Re-run after any re-score, then share the folder.

    python -m decisioning.export_gold
    # on the other laptop:  python -m insight.import_gold <folder>
"""

from __future__ import annotations

from features.db import REPO_ROOT, _table_exists, connect

OUT = REPO_ROOT / "data" / "exports" / "layer4"
TABLES = [
    "gold.nba_recommendations",
    "gold.compass_model_scores",
    "features.hardship_radar",
    "features.hardship_radar_customer",
    "features.case_context",
    "features.feature_catalogue_trust",
    "features.drift_psi",
    "features.uplift_by_segment",
    "features.best_call_slot",
    "features.ptp_break_scores",
    "ops.monitoring",
    "ops.evaluation",
    "ops.fairness_results",
    "ops.model_runs",
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = connect(read_only=True)
    total = 0
    for full in TABLES:
        schema, table = full.split(".")
        if not _table_exists(con, schema, table):
            print(f"skip {full} (not built)")
            continue
        path = OUT / f"{full}.parquet"
        con.execute(f"COPY {full} TO '{path.as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
        if schema == "gold":
            con.execute(f"COPY {full} TO '{(OUT / f'{table}.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
        size = path.stat().st_size
        total += size
        print(f"{full:40s} {con.execute(f'SELECT count(*) FROM {full}').fetchone()[0]:>9,} rows  {size / 1e6:6.1f} MB")
    print(f"-> {OUT} ({total / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
