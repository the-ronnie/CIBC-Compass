"""Layer 4 -> Layer 2 loop: gold tables in compass.duckdb are queryable through the guard (L2-12)."""
import duckdb
import pytest

from insight import guard, store


@pytest.fixture()
def fake_compass(tmp_path, monkeypatch):
    path = tmp_path / "compass.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA gold")
    con.execute("CREATE TABLE gold.nba_recommendations AS SELECT 'CS-1' AS case_id, 'A1' AS action, 12.5 AS value UNION ALL SELECT 'CS-2', 'A4', 40.0")
    con.close()
    monkeypatch.setattr(store, "COMPASS_PATH", path)
    return path


def test_guard_accepts_compass_gold_reference():
    assert guard.check("SELECT action, count(*) FROM compass.gold.nba_recommendations GROUP BY 1", "analyst").ok


def test_gold_tables_are_blocked_for_nobody_with_gold_schema_but_ops_is_blocked_for_analyst():
    assert guard.check("SELECT * FROM compass.ops.audit_log", "analyst").ok is False


def test_attach_and_query(fake_compass):
    con = duckdb.connect(":memory:")
    assert store.attach_compass(con)
    sql = "SELECT action, sum(value) AS v FROM compass.gold.nba_recommendations GROUP BY 1 ORDER BY 1"
    df, res = guard.run(con, sql, "analyst")
    assert list(df["action"]) == ["A1", "A4"] and res.ok


def test_attach_is_false_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "COMPASS_PATH", tmp_path / "nope.duckdb")
    assert store.attach_compass(duckdb.connect(":memory:")) is False
