"""Guards config/protected_columns.yaml against drifting from the released schema.

The YAML claims to be a direct extraction of schema.json's `sensitivity` tags
(P0-06). This test enforces that whenever the dataset is on disk, so a hand
edit that drops a column fails `make check` instead of silently weakening the
SQL guard / masking that read this file. Skipped on machines without the data.
"""
import json
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA = REPO_ROOT / "data" / "maple_data" / "maple_collections_release" / "schema" / "schema.json"

# Names are tagged "Direct PII" in schema.json but are ALSO listed as proxies
# on purpose (PROJECT_PLAN.md §9, P0-06: names are a proxy in their own right).
NAME_COLUMNS = {"first_name", "middle_name", "last_name", "preferred_name", "full_name_raw"}


@pytest.fixture(scope="module")
def tagged():
    if not SCHEMA.exists():
        pytest.skip("dataset not downloaded on this machine")
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    out: dict[str, set] = {}
    for table, tdef in schema.items():
        for col in tdef["columns"]:
            if col.get("sensitivity"):
                out.setdefault(col["sensitivity"], set()).add((table, col["name"]))
    return out


@pytest.fixture(scope="module")
def listed():
    cfg = yaml.safe_load((REPO_ROOT / "config" / "protected_columns.yaml").read_text(encoding="utf-8"))
    return {k: {(e["table"], e["column"]) for e in cfg[k]} for k in ("protected_attributes", "proxies", "direct_pii")}


def test_protected_attributes_match_schema_exactly(tagged, listed):
    assert listed["protected_attributes"] == tagged["Protected attribute"]


def test_every_direct_pii_column_in_the_schema_is_listed(tagged, listed):
    assert tagged["Direct PII"] - listed["direct_pii"] == set()


def test_every_quasi_identifier_is_listed_as_a_proxy(tagged, listed):
    assert tagged["Quasi-identifier"] - listed["proxies"] == set()


def test_no_unexplained_extras(tagged, listed):
    assert listed["direct_pii"] - tagged["Direct PII"] == set()
    extra_proxies = {col for _, col in listed["proxies"] - tagged["Quasi-identifier"]}
    assert extra_proxies <= NAME_COLUMNS, f"proxies not from schema and not names: {extra_proxies - NAME_COLUMNS}"
