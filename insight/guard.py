"""SQL guard — L2-06. Every SQL string Layer 2 runs passes through `check()` first.

Rules (all enforced on the parsed tree, never by regex on the text):
    1. exactly one statement, and it is a SELECT (CTEs and set operations are fine);
    2. no DDL / DML / PRAGMA / COPY / ATTACH / file-reading table functions;
    3. every table is on the role's allow-list (from `config/roles.yaml` schemas);
    4. no protected-attribute column anywhere in the query, for every role, in Ask
       (the auditor sees protected groups only via the fairness check, never here);
    5. no direct-PII column for roles whose `sees_direct_pii` is false;
    6. a LIMIT is always present and never above `MAX_ROWS` (added when missing);
    7. `run()` executes on a read-only connection with a wall-clock timeout.

`check()` returns a `GuardResult`; callers show `reason` to the user when blocked.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp

REPO_ROOT = Path(__file__).resolve().parents[1]
MAX_ROWS = 1000
TIMEOUT_SECONDS = 60

# Tables Layer 2 may read. Reference/policy tables are fine for every role; case-level
# tables are filtered per role below. Schema prefixes (compass.gold.*) are matched on
# the last two parts.
_BASE_TABLES = {
    "collections_cases", "contact_history", "promises_to_pay", "card_accounts", "loan_accounts",
    "deposit_accounts", "account_monthly_snapshot", "agents", "case_assignment_history",
    "agent_shifts", "channel_capacity", "ops_events", "geo_reference", "code_lookups",
    "metric_definitions", "hardship_programs", "reference_documents", "qa_checklist",
    "offers", "model_scores", "loan_instalments", "card_statements", "bureau_history",
    "salary_credit_history", "transactions", "customers", "agent_notes", "call_transcripts",
    "benchmark_questions",
}
_GOLD_TABLES = {"gold.nba_recommendations", "gold.compass_model_scores", "gold.c360_customer"}
_OPS_TABLES = {"ops.audit_log", "ops.decision_log", "ops.llm_calls", "ops.dq_results"}

_FORBIDDEN_NODES = tuple(
    getattr(exp, n)
    for n in (
        "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable", "Command", "Copy",
        "Attach", "Pragma", "Merge", "Set", "Use", "Transaction", "Commit", "Rollback",
    )
    if hasattr(exp, n)
)
_FORBIDDEN_FUNCS = {
    "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto", "glob",
    "read_text", "read_blob", "sniff_csv", "parquet_scan", "csv_scan",
}


@dataclass
class GuardResult:
    ok: bool
    sql: str = ""            # the (possibly LIMIT-patched) SQL to execute
    reason: str = ""         # why it was blocked
    tables: list[str] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    kind: str = "policy"     # "syntax" = the SQL itself is broken (the writer may retry); "policy" = a rule blocked it


@lru_cache(maxsize=1)
def _policy() -> dict:
    cols = yaml.safe_load((REPO_ROOT / "config" / "protected_columns.yaml").read_text())
    roles = yaml.safe_load((REPO_ROOT / "config" / "roles.yaml").read_text())["roles"]
    return {
        "protected": {e["column"] for e in cols.get("protected_attributes", [])},
        "pii": {e["column"] for e in cols.get("direct_pii", [])},
        "roles": roles,
    }


def allowed_tables(role: str) -> set[str]:
    roles = _policy()["roles"]
    if role not in roles:
        raise ValueError(f"unknown role {role!r}")
    schemas = set(roles[role].get("allowed_schemas", []))
    tables = set(_BASE_TABLES)
    tables |= {t for t in _GOLD_TABLES if t.split(".")[0] in schemas}
    tables |= {t for t in _OPS_TABLES if t.split(".")[0] in schemas}
    return tables


def _table_key(t: exp.Table) -> str:
    parts = [p for p in (t.args.get("catalog"), t.args.get("db"), t.this) if p]
    names = [p.name if hasattr(p, "name") else str(p) for p in parts]
    if names and names[0] == "compass":
        names = names[1:]
    return ".".join(names).lower()


def check(sql: str, role: str) -> GuardResult:
    pol = _policy()
    if role not in pol["roles"]:
        return GuardResult(False, reason=f"Unknown role '{role}'.")
    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.ParseError as e:
        return GuardResult(False, reason=f"SQL could not be parsed: {str(e)[:120]}", kind="syntax")
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return GuardResult(False, reason="Exactly one SQL statement is allowed.")
    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery, exp.With)) and not tree.find(exp.Select):
        return GuardResult(False, reason="Only SELECT queries are allowed.")
    if isinstance(tree, _FORBIDDEN_NODES) or any(tree.find(n) for n in _FORBIDDEN_NODES):
        return GuardResult(False, reason="Only read-only SELECT queries are allowed.")

    for fn in tree.find_all(exp.Anonymous):
        if fn.name.lower() in _FORBIDDEN_FUNCS:
            return GuardResult(False, reason=f"Function {fn.name}() is not allowed.")
    file_nodes = tuple(getattr(exp, n) for n in ("ReadCSV", "ReadParquet") if hasattr(exp, n))
    if file_nodes and tree.find(*file_nodes):
        return GuardResult(False, reason="Reading files directly is not allowed.")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    allow = allowed_tables(role)
    tables: list[str] = []
    for t in tree.find_all(exp.Table):
        key = _table_key(t)
        if not key or key in cte_names:
            continue
        tables.append(key)
        if key not in allow and key.split(".")[-1] not in {a.split(".")[-1] for a in allow if "." not in a}:
            return GuardResult(False, reason=f"Table '{key}' is not available to the {role} role.")
        if "." in key and key not in allow:
            return GuardResult(False, reason=f"Table '{key}' is not available to the {role} role.")

    columns = sorted({c.name.lower() for c in tree.find_all(exp.Column)})
    # `SELECT *` over a table that has protected / PII columns would expose them.
    projected_star = any(
        isinstance(e, exp.Star) or (isinstance(e, exp.Column) and isinstance(e.this, exp.Star))
        for sel in tree.find_all(exp.Select)
        for e in sel.expressions
    )
    if projected_star:
        wide = {"customers", "agent_notes", "call_transcripts", "deposit_accounts"}
        if wide & set(tables):
            return GuardResult(False, reason="SELECT * is not allowed on customer-level tables; name the columns you need.")

    blocked = sorted(set(columns) & pol["protected"])
    if blocked:
        return GuardResult(
            False,
            reason=f"Protected attribute(s) {', '.join(blocked)} cannot be used. "
                   "Maple Bank decisions and analysis must not rely on protected grounds (POL-COLL-004 §4.6).",
        )
    if not pol["roles"][role].get("sees_direct_pii"):
        pii = sorted(set(columns) & pol["pii"])
        if pii:
            return GuardResult(False, reason=f"Personal identifiers ({', '.join(pii)}) are not visible to the {role} role.")

    return GuardResult(True, sql=_with_limit(tree), tables=sorted(set(tables)), columns=columns)


def _with_limit(tree: exp.Expression) -> str:
    limit = tree.args.get("limit")
    if limit is not None:
        try:
            n = int(limit.expression.name)
        except (ValueError, AttributeError):
            n = MAX_ROWS + 1
        if n > MAX_ROWS:
            tree = tree.limit(MAX_ROWS)
    else:
        tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect="duckdb")


def run(con, sql: str, role: str, timeout: int = TIMEOUT_SECONDS):
    """check() then execute on `con` (callers pass a read-only connection) with a timeout."""
    res = check(sql, role)
    if not res.ok:
        if res.kind == "syntax":
            raise ValueError(res.reason)  # retryable: the SQL writer gets the error and tries again
        raise PermissionError(res.reason)
    timer = threading.Timer(timeout, con.interrupt)
    timer.start()
    try:
        df = con.execute(res.sql).fetchdf()
    except Exception as e:
        if "INTERRUPT" in str(e).upper():
            raise TimeoutError(f"Query exceeded {timeout}s and was cancelled.") from e
        raise
    finally:
        timer.cancel()
    return df, res
