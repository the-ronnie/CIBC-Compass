"""Layer 3-4 Parquet export round trip into a throwaway database."""
import duckdb

from decisioning import import_exports


def test_import_folder_creates_schema_tables(tmp_path, monkeypatch):
    db = tmp_path / "compass.duckdb"
    monkeypatch.setattr(import_exports, "DUCKDB_PATH", db)
    src = duckdb.connect()
    src.execute(f"COPY (SELECT 'CS-1' AS case_id, 'A4' AS action) TO '{(tmp_path / 'gold.nba_recommendations.parquet').as_posix()}' (FORMAT parquet)")
    src.execute(f"COPY (SELECT 'f1' AS feature) TO '{(tmp_path / 'features.drift_psi.parquet').as_posix()}' (FORMAT parquet)")
    src.execute(f"COPY (SELECT 1 AS x) TO '{(tmp_path / 'nba_recommendations.parquet').as_posix()}' (FORMAT parquet)")  # skipped
    counts = import_exports.import_folder(tmp_path)
    assert counts == {"features.drift_psi": 1, "gold.nba_recommendations": 1}
    con = duckdb.connect(str(db), read_only=True)
    assert con.execute("SELECT action FROM gold.nba_recommendations").fetchone()[0] == "A4"
