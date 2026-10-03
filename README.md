# Layer 3-4 data export (data, not code)

Built by Aman (Layers 3-4) on curated data with golden IDs. **Deepraj, Divyansh and Rohan: load this into your
own `data/compass.duckdb`** — full instructions (who needs what, when to re-import, troubleshooting) are on `main`
in `docs/notes_for_team.md`, section "For everyone — load Aman's Layer 3-4 tables". Short version, from the root
of your CIBC-Compass folder on `main`:

    git pull --rebase origin main
    git fetch origin data-exports
    git restore --source origin/data-exports --worktree -- exports/layer4
    python3 -m decisioning.import_exports exports/layer4     # Windows: python -m ...

14 tables: gold.nba_recommendations, gold.compass_model_scores, features.hardship_radar,
features.hardship_radar_customer, features.case_context, features.feature_catalogue_trust, features.drift_psi,
features.uplift_by_segment, features.best_call_slot, features.ptp_break_scores, ops.monitoring, ops.evaluation,
ops.fairness_results, ops.model_runs. Synthetic data only. This branch is never merged into main.

Exported Sun 04 Oct 2026 05:12 IST.
