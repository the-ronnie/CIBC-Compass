"""L1-03 drafting/approval plumbing — no LLM call, no real dataset."""
import pytest
import yaml

import pipelines.curate.field_mapping as fm


def test_llm_shapes_carry_no_digits_and_survive_the_pii_masker():
    from llm.gateway import mask_pii

    for raw_shape in ["999-999-9999", "A9A 9A9", "9999999999", "99/99/9999"]:
        shape = fm._llm_shape(raw_shape)
        assert not any(ch.isdigit() for ch in shape)
        assert mask_pii(shape) == shape


def test_name_token_class_keeps_slash_and_comma():
    assert fm._name_token_class("MCMAHON/SARAH") == "U/U"
    assert fm._name_token_class("RYAN,") == "U,"
    assert fm._name_token_class("P.") == "I"


def test_parse_llm_json_tolerates_code_fences():
    assert fm._parse_llm_json('```json\n[{"a": 1}]\n```') == [{"a": 1}]
    with pytest.raises(ValueError):
        fm._parse_llm_json("sorry, no")


@pytest.fixture
def mapping_file(tmp_path, monkeypatch):
    path = tmp_path / "field_mapping.yaml"
    monkeypatch.setattr(fm, "MAPPING_PATH", path)
    monkeypatch.setattr(fm, "REPO_ROOT", tmp_path)
    return path


def _write(path, mappings):
    path.write_text(yaml.safe_dump({"meta": {"status": "draft", "approved_by": None}, "mappings": mappings}), encoding="utf-8")


def test_approve_refuses_pending_lines_without_explicit_acceptance(mapping_file):
    _write(mapping_file, [{"source_table": "customers", "source_column": "email", "review": "pending", "issues": []}])
    with pytest.raises(SystemExit):
        fm.main(["approve", "--by", "Tester"])
    assert yaml.safe_load(mapping_file.read_text(encoding="utf-8"))["meta"]["status"] == "draft"


def test_approve_refuses_lines_with_open_issues(mapping_file):
    _write(mapping_file, [{"source_table": "customers", "source_column": "email", "review": "changed",
                           "issues": ["email: only 10% parsed"]}])
    with pytest.raises(SystemExit):
        fm.main(["approve", "--by", "Tester", "--accept-pending"])


def test_approve_records_approver(mapping_file):
    _write(mapping_file, [
        {"source_table": "customers", "source_column": "email", "review": "pending", "issues": []},
        {"source_table": "customers", "source_column": "fsa", "review": "changed", "issues": []},
    ])
    fm.main(["approve", "--by", "Tester", "--accept-pending"])
    doc = yaml.safe_load(mapping_file.read_text(encoding="utf-8"))
    assert doc["meta"]["status"] == "approved"
    assert doc["meta"]["approved_by"] == "Tester"
    assert {m["review"] for m in doc["mappings"]} == {"ok", "changed"}
