"""L1-11 — contract gate: a new gold.c360_customer build is published only if it passes the contract.

Runs quality rules Q1-Q9 from governance/data_contract_c360.yaml against the staging build:
    sql                   the rule's query on {table}; passes when failing <= max_failing / max_failing_pct
    no_protected_columns  no column of config/protected_columns.yaml `protected_attributes`
    schema_match          names and types equal the contract (no missing, undeclared or retyped column)
Any critical failure -> not published; the previous gold.c360_customer stays live. Schema drift ->
blocked with a plain-English explanation (LLM via the gateway, column names and types only; a
template if the LLM is unavailable) for a person to approve. Approval is only possible when drift
is the sole critical failure. Every run is logged to ops.contract_runs (run_ts first: the Trust page
sorts on it) with per-rule results.

    python3 -m pipelines.gold.gate approve --run-id <id> --by "<name>"
    python3 -m pipelines.gold.gate demo --break duplicate_golden_id | protected_column | schema_drift | missing_safety_flag
"""

from __future__ import annotations

import argparse
import json
import time
import uuid

import duckdb
import yaml

from pipelines.gold import run as gold
from pipelines.ingest.run import DUCKDB_PATH, REPO_ROOT

PROTECTED_PATH = REPO_ROOT / "config" / "protected_columns.yaml"
PREVIOUS = "gold._c360_customer_previous"
PROMPT_NAME, PROMPT_VERSION = "schema_drift_explanation", "1"
FALLBACK_MODELS = ["gemini-flash-lite-latest"]

RUNS_DDL = """CREATE TABLE IF NOT EXISTS ops.contract_runs (
    run_ts TIMESTAMP, run_id VARCHAR, contract_id VARCHAR, contract_version VARCHAR, table_checked VARCHAR,
    decision VARCHAR, critical_failures INTEGER, warnings INTEGER, rows_checked BIGINT,
    failed_rules VARCHAR[], rule_results JSON, explanation VARCHAR, explanation_source VARCHAR,
    approved_by VARCHAR, approved_at TIMESTAMP, note VARCHAR)"""


def _protected_columns() -> set[str]:
    cfg = yaml.safe_load(PROTECTED_PATH.read_text(encoding="utf-8"))
    return {c["column"] for c in cfg.get("protected_attributes", [])}


def evaluate(con: duckdb.DuckDBPyConnection, contract: dict, table: str = gold.STAGING) -> list[dict]:
    results = []
    columns = {r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()}
    for rule in contract["quality_rules"]:
        res = {"id": rule["id"], "name": rule["name"], "severity": rule["severity"], "type": rule["type"]}
        try:
            if rule["type"] == "sql":
                failing, checked = con.execute(rule["sql"].replace("{table}", table)).fetchone()
                failing, checked = float(failing or 0), float(checked or 0)
                if "max_failing" in rule:
                    res["threshold"] = f"failing <= {rule['max_failing']}"
                    res["passed"] = failing <= rule["max_failing"]
                else:
                    pct = 100.0 * failing / checked if checked else 0.0
                    res["threshold"] = f"failing <= {rule['max_failing_pct']}%"
                    res["passed"] = pct <= rule["max_failing_pct"]
                res.update(failing=failing, checked=checked)
            elif rule["type"] == "no_protected_columns":
                found = sorted(columns & _protected_columns())
                res.update(passed=not found, failing=len(found), detail={"protected_columns_present": found})
            elif rule["type"] == "schema_match":
                diff = gold.schema_diff(con, contract, table)
                res.update(passed=not diff, failing=sum(len(v) for v in diff.values()), detail=diff)
            else:
                res.update(passed=False, detail={"error": f"unknown rule type {rule['type']!r}"})
        except duckdb.Error as e:  # a rule that cannot run is a failed rule, never a silent pass
            res.update(passed=False, detail={"error": str(e).splitlines()[0]})
        results.append(res)
    return results


def _template_explanation(diff: dict) -> str:
    parts = []
    for kind, cols in diff.items():
        parts.append(f"{kind}: {', '.join(cols)}")
    return ("The new Customer 360 build does not match the data contract (" + "; ".join(parts) + "). "
            "Pages, features and guardrails that read these columns may break or misread them. Check with the "
            "Layer 2-4 owners before approving; approving means the contract version must be bumped.")


def explain_drift(diff: dict, contract: dict) -> tuple[str, str]:
    """(explanation, source). LLM first (names and types only); a template if it is unavailable."""
    affected = {c.split(":")[0] for v in diff.values() for c in v}
    described = {c["name"]: c.get("description") or c.get("survivorship") or "" for c in contract["schema"]
                 if c["name"] in affected}
    from llm import gateway

    system = (REPO_ROOT / "llm" / "prompts" / f"{PROMPT_NAME}_v{PROMPT_VERSION}.md").read_text(encoding="utf-8")
    inputs = {"diff": diff, "contract_columns": described,
              "consumers": contract.get("contacts", {}).get("consumers", [])}
    last_error = None
    # Free-tier quotas are per model (20/day on gemini-flash-latest), so fall back like Layer 2 does.
    for model in dict.fromkeys([gateway.LLM_MODEL_LIGHT] + FALLBACK_MODELS):
        saved = gateway.LLM_MODEL_LIGHT
        try:
            gateway.LLM_MODEL_LIGHT = model
            result = gateway.call(purpose="schema_drift_explanation", prompt_name=PROMPT_NAME, version=PROMPT_VERSION,
                                  inputs=inputs, model_tier="light", system=system, max_tokens=4096)
            text = (result.get("text") or "").strip()
            if text:
                return text, f"llm:{result.get('model')}"
        except Exception as e:  # quota, network, no key: try the next model, then the template
            last_error = e
        finally:
            gateway.LLM_MODEL_LIGHT = saved
    if last_error is not None:
        return _template_explanation(diff) + f" (LLM unavailable: {type(last_error).__name__})", "template"
    return _template_explanation(diff), "template"


def decide(con: duckdb.DuckDBPyConnection, contract: dict, table: str = gold.STAGING, note: str | None = None,
           publish: bool = True, explain: bool = True) -> dict:
    """Run the gate on `table`; publish it over gold.c360_customer only if no critical rule failed."""
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute(RUNS_DDL)
    results = evaluate(con, contract, table)
    critical = [r["id"] for r in results if r["severity"] == "critical" and not r["passed"]]
    warnings = [r["id"] for r in results if r["severity"] != "critical" and not r["passed"]]
    rows = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    drift = next((r for r in results if r["type"] == "schema_match" and not r["passed"]), None)

    explanation = source = None
    if not critical:
        decision = "published"
        if publish:
            if gold._exists(con, "gold", "c360_customer"):
                con.execute(f"CREATE OR REPLACE TABLE {PREVIOUS} AS SELECT * FROM {gold.PUBLISHED}")
            con.execute(f"CREATE OR REPLACE TABLE {gold.PUBLISHED} AS SELECT * FROM {table}")
    elif drift and critical == [drift["id"]]:
        decision = "blocked_pending_approval"
        if explain:
            explanation, source = explain_drift(drift["detail"], contract)
    else:
        decision = "blocked"
        if drift and explain:
            explanation, source = explain_drift(drift["detail"], contract)

    run = {
        "run_ts": time.strftime("%Y-%m-%d %H:%M:%S"), "run_id": uuid.uuid4().hex[:12],
        "contract_id": contract["id"], "contract_version": contract["version"], "table_checked": table,
        "decision": decision, "critical_failures": len(critical), "warnings": len(warnings), "rows_checked": rows,
        "failed_rules": critical + warnings, "rule_results": results, "explanation": explanation,
        "explanation_source": source, "note": note,
    }
    con.execute(
        "INSERT INTO ops.contract_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)",
        [run["run_ts"], run["run_id"], run["contract_id"], run["contract_version"], table, decision, len(critical),
         len(warnings), rows, run["failed_rules"], json.dumps(results, default=str), explanation, source, note],
    )
    return run


def approve(con: duckdb.DuckDBPyConnection, run_id: str, approved_by: str) -> dict:
    """A person approves a run blocked only by schema drift: its staging build is published."""
    row = con.execute("SELECT decision, table_checked FROM ops.contract_runs WHERE run_id = ?", [run_id]).fetchone()
    if row is None:
        raise SystemExit(f"no contract run {run_id!r}")
    decision, table = row
    if decision != "blocked_pending_approval":
        raise SystemExit(f"run {run_id} is {decision!r}; only a run blocked by schema drift alone can be approved")
    if not gold._exists(con, *table.split(".")):
        raise SystemExit(f"{table} no longer exists — rebuild with `make gold` and review the new run")
    if gold._exists(con, "gold", "c360_customer"):
        con.execute(f"CREATE OR REPLACE TABLE {PREVIOUS} AS SELECT * FROM {gold.PUBLISHED}")
    con.execute(f"CREATE OR REPLACE TABLE {gold.PUBLISHED} AS SELECT * FROM {table}")
    con.execute("UPDATE ops.contract_runs SET decision = 'published_after_approval', approved_by = ?, approved_at = now() "
                "WHERE run_id = ?", [approved_by, run_id])
    return {"run_id": run_id, "decision": "published_after_approval", "approved_by": approved_by,
            "reminder": "bump the contract version in governance/data_contract_c360.yaml to match the new schema"}


DEFECTS = {
    "duplicate_golden_id": ("Q1", f"INSERT INTO {gold.STAGING} SELECT * FROM {gold.STAGING} LIMIT 25"),
    "protected_column": ("Q3/Q4", f"ALTER TABLE {gold.STAGING} ADD COLUMN gender_code VARCHAR"),
    # Pure schema drift: a column no data rule reads is renamed, so only Q4 fails -> held for a person to approve.
    "schema_drift": ("Q4", f"ALTER TABLE {gold.STAGING} RENAME COLUMN preferred_language TO language_pref"),
    "missing_safety_flag": ("Q7", f"UPDATE {gold.STAGING} SET do_not_contact = NULL WHERE golden_id IN "
                                  f"(SELECT golden_id FROM {gold.STAGING} LIMIT 100)"),
}


def demo(con: duckdb.DuckDBPyConnection, defect: str, contract: dict) -> dict:
    """Build a fresh staging table, break it on purpose, and show the gate block it."""
    before = con.execute(f"SELECT count(*), max(built_at) FROM {gold.PUBLISHED}").fetchone() \
        if gold._exists(con, "gold", "c360_customer") else None
    gold.build_staging(con, contract)
    rule, sql = DEFECTS[defect]
    con.execute(sql)
    run = decide(con, contract, note=f"demo: deliberately broken build ({defect}, expected to fail {rule})")
    after = con.execute(f"SELECT count(*), max(built_at) FROM {gold.PUBLISHED}").fetchone() \
        if gold._exists(con, "gold", "c360_customer") else None
    con.execute(f"DROP TABLE IF EXISTS {gold.STAGING}")
    run["published_table_unchanged"] = before == after
    return run


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("approve")
    a.add_argument("--run-id", required=True)
    a.add_argument("--by", required=True)
    d = sub.add_parser("demo")
    d.add_argument("--break", dest="defect", choices=sorted(DEFECTS), default="protected_column")
    args = ap.parse_args()
    con = duckdb.connect(str(DUCKDB_PATH))
    con.execute("SET memory_limit = '4GB'")
    if args.cmd == "approve":
        out = approve(con, args.run_id, args.by)
    else:
        out = demo(con, args.defect, gold.load_contract())
        out = {k: out[k] for k in ("run_id", "decision", "failed_rules", "explanation", "explanation_source",
                                   "published_table_unchanged", "note")}
    con.close()
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
