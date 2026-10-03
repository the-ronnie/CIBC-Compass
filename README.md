# Layer 3-4 data export (not code)

Parquet copies of the tables Layers 3-4 build (gold.nba_recommendations, gold.compass_model_scores,
features.hardship_radar, features.case_context, features.feature_catalogue_trust, features.drift_psi,
features.uplift_by_segment, features.best_call_slot, features.ptp_break_scores, ops.monitoring,
ops.evaluation, ops.fairness_results, ops.model_runs) for laptops that cannot rebuild them.
Synthetic data only. This branch is never merged into main.

Load them into your local data/compass.duckdb:

    git fetch origin data-exports
    git restore --source origin/data-exports --worktree -- exports/layer4
    python -m decisioning.import_exports exports/layer4

Exported Sun 04 Oct 2026 02:24 IST by `python -m decisioning.export_gold` + `python -m decisioning.publish_exports`.
