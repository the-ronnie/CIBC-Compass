"""Import of exported Layer 4 Parquet files (L2-12 helper), on a throwaway database."""
import duckdb
import pytest

from insight import audit, import_gold, guard, store


def test_import_then_query_through_the_guard(tmp_path, monkeypatch):
    db = tmp_path / "compass.duckdb"
    for mod in (audit, store):
        monkeypatch.setattr(mod, "COMPASS_PATH", db)
    src = duckdb.connect(":memory:")
    src.execute(f"COPY (SELECT 'CS-1' AS case_id, 'A4' AS action, 40.0 AS value) TO '{tmp_path}/nba_recommendations.parquet' (FORMAT parquet)")
    src.execute(f"COPY (SELECT 'CS-1' AS case_id, 0.42 AS score) TO '{tmp_path}/compass_model_scores.parquet' (FORMAT parquet)")
    assert import_gold.import_gold(tmp_path) == {"nba_recommendations": 1, "compass_model_scores": 1}
    con = duckdb.connect(":memory:")
    assert store.attach_compass(con)
    df, _ = guard.run(con, "SELECT action FROM compass.gold.nba_recommendations", "analyst")
    assert list(df["action"]) == ["A4"]


def test_missing_files_are_reported(tmp_path):
    with pytest.raises(FileNotFoundError):
        import_gold.import_gold(tmp_path)
