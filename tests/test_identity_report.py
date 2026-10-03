"""L1-12 report helpers (no dataset)."""
import json

from pipelines.identity import report


def test_splink_parameters_snapshot_reads_levels_and_weights(tmp_path, monkeypatch):
    model = {"probability_two_random_records_match": 1e-6, "comparisons": [{
        "output_column_name": "dob", "comparison_levels": [
            {"is_null_level": True, "label_for_charts": "null"},
            {"label_for_charts": "exact", "m_probability": 0.9, "u_probability": 0.0009},
            {"label_for_charts": "else", "m_probability": 0.1, "u_probability": 0.9991}]}]}
    path = tmp_path / "model.json"
    path.write_text(json.dumps(model), encoding="utf-8")
    monkeypatch.setattr(report, "MODEL_PATH", path)
    prior, rows = report.splink_parameters()
    assert prior == 1e-6
    assert [r[1] for r in rows] == ["exact", "else"]          # null level skipped
    assert round(rows[0][4], 2) == round(__import__("math").log2(0.9 / 0.0009), 2)


def test_missing_model_gives_no_parameter_section(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "MODEL_PATH", tmp_path / "nope.json")
    assert report.splink_parameters() == (None, [])
