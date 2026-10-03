"""GOV-01 contract structure and GOV-02 report generation (no real dataset needed)."""
import datetime
import json
from pathlib import Path

import duckdb
import yaml

from pipelines.dq import report

REPO = Path(__file__).resolve().parents[1]
CONTRACT = yaml.safe_load((REPO / "governance" / "data_contract_c360.yaml").read_text(encoding="utf-8"))


def test_contract_has_the_dc_coll_001_sections_and_more():
    for key in ("owner", "refresh", "quality_rules", "allowed_uses", "not_allowed", "schema", "access_by_role",
                "change_management", "retention"):
        assert CONTRACT.get(key), key


def test_quality_rules_are_q1_to_q9_and_executable():
    rules = CONTRACT["quality_rules"]
    assert [r["id"] for r in rules] == [f"Q{i}" for i in range(1, 10)]
    for r in rules:
        assert r["severity"] in {"critical", "warning"}, r["id"]
        assert r["type"] in {"sql", "schema_match", "no_protected_columns"}, r["id"]
        if r["type"] == "sql":
            assert "failing" in r["sql"] and "checked" in r["sql"], r["id"]
            assert ("max_failing" in r) != ("max_failing_pct" in r), r["id"]


def test_schema_has_no_protected_attribute_columns():
    protected = yaml.safe_load((REPO / "config" / "protected_columns.yaml").read_text(encoding="utf-8"))
    names = {c.get("column") for c in protected.get("protected_attributes", [])}
    assert names, "protected_columns.yaml layout changed"
    assert not names & {c["name"] for c in CONTRACT["schema"]}


def test_roles_in_contract_match_app_roles():
    roles = yaml.safe_load((REPO / "config" / "roles.yaml").read_text(encoding="utf-8"))["roles"]
    assert set(CONTRACT["access_by_role"]) == set(roles)


def test_dq_report_builds_from_tables():
    con = duckdb.connect()
    con.execute("CREATE SCHEMA ops")
    con.execute("CREATE SCHEMA curated")
    con.execute("""CREATE TABLE ops.dq_results (run_ts TIMESTAMP, check_id VARCHAR, category VARCHAR, severity VARCHAR,
        table_name VARCHAR, rule VARCHAR, records_affected BIGINT, records_checked BIGINT, pct_affected DOUBLE,
        action VARCHAR, detail JSON)""")
    con.execute("INSERT INTO ops.dq_results VALUES (?, 'ID-01', 'id_mismatch', 'high', 'deposit_accounts', "
                "'CIF lost leading zeros', 156837, 780000, 20.1, 'zero-padded', '{}')", [datetime.datetime(2026, 10, 4)])
    con.execute("CREATE TABLE ops.curate_log (table_name VARCHAR, rows_in BIGINT, rows_out BIGINT, details JSON, run_ts TIMESTAMP)")
    con.execute("INSERT INTO ops.curate_log VALUES ('contact_history', 10, 10, ?, now())",
                [json.dumps({"flag_channel_from_channel_v2": 3})])
    con.execute("CREATE TABLE curated._quarantine (table_name VARCHAR, row_key VARCHAR, reason VARCHAR, action VARCHAR, "
                "detail VARCHAR, ingest_record_hash VARCHAR, raw_row JSON, quarantined_at TIMESTAMP)")
    md = report.build(con)
    assert "| ID-01 | high | `deposit_accounts` | CIF lost leading zeros | 156,837 |" in md
    assert "channel_from_channel_v2 | 3" in md
    assert "### Identifiers that do not line up across systems (ID-01)" in md
