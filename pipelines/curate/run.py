"""L1-04 — curate every raw table into `curated.<table>` (same table and column names).

Layers 3-4 read `curated.<table>` in place of `raw.<table>` as soon as it exists
(features/db.py), so curated keeps every raw column name and only changes values:

- types from the data dictionary (schema/schema.json `physical_type`); dates parse ISO,
  compact (YYYYMMDD) and slash dates, where a slash date is read day-first or
  month-first only when one part is > 12 (ambiguous -> NULL, counted);
- exact duplicate rows (same ingest_record_hash) -> dropped to curated._quarantine;
- customers: superseded CRM versions and CDC deletes -> dropped to curated._quarantine;
- foreign keys that point nowhere are kept but flagged in `dq_flags` (and a case_id that
  matches no case is nulled), because dropping contacts would undercount the 7-day
  contact cap and dropping open cases would hide them from agents;
- known upstream changes are repaired in place and flagged (REL-0926: contact channel -> channel_v2);
- identity tables gain `std_*` columns built from the APPROVED config/field_mapping.yaml
  (L1-03), with the same SQL that was verified there, plus `std_fsa`.

Every value that was non-empty in raw but could not be cast is counted per column in
ops.curate_cast_failures; row counts per rule go to ops.curate_log.

Run: `make curate` (after `make ingest`).
"""

from __future__ import annotations

import json
import time
from collections import defaultdict

import duckdb
import yaml

from pipelines.curate.transforms import expressions
from pipelines.dq.profile import KEY_COLUMNS
from pipelines.ingest.run import DUCKDB_PATH, RELEASE_DIR, REPO_ROOT

SCHEMA_PATH = RELEASE_DIR / "schema" / "schema.json"
MAPPING_PATH = REPO_ROOT / "config" / "field_mapping.yaml"
LINEAGE = ["ingest_batch_id", "ingest_record_hash", "ingest_source_file", "ingest_load_ts"]

# Declared VARCHAR in the dictionary but delivered as dates in three formats (L1-02).
TYPE_OVERRIDES = {("account_monthly_snapshot", "month_end_date"): "DATE"}
# benchmark_questions has logical types only.
LOGICAL_TYPES = {"date": "DATE"}

# (table, column, parent table, parent column, flag, null the value when orphaned)
FOREIGN_KEYS = [
    ("contact_history", "case_id", "collections_cases", "case_id", "orphan_case_id", True),
    ("promises_to_pay", "case_id", "collections_cases", "case_id", "orphan_case_id", True),
    ("agent_notes", "case_id", "collections_cases", "case_id", "orphan_case_id", True),
    ("call_transcripts", "case_id", "collections_cases", "case_id", "orphan_case_id", True),
    ("case_assignment_history", "case_id", "collections_cases", "case_id", "orphan_case_id", True),
]
# Facts keyed by CRM ID: flag customers missing from, or deleted in, the CRM extract.
CUSTOMER_REFS = {
    "collections_cases": "coll_customer_ref",
    "contact_history": "crm_customer_id",
    "promises_to_pay": "crm_customer_id",
    "agent_notes": "crm_customer_id",
    "call_transcripts": "crm_customer_id",
    "model_scores": "crm_customer_id",
    "account_monthly_snapshot": "crm_customer_id",
    "salary_credit_history": "crm_customer_id",
}
CRM_DELETED = "(cdc_operation = 'D' OR lower(is_deleted) = 'true')"
# Known upstream changes repaired in place: (table, column) -> (value SQL, flag, condition SQL).
# REL-0926 renamed contact_history.channel to channel_v2 on 26 Sep; the newest contacts would
# otherwise have no channel and the 7-day contact cap would undercount calls.
REPAIRS = {
    ("contact_history", "channel"): (
        "coalesce(nullif(trim(r.channel), ''), nullif(trim(r.channel_v2), ''))",
        "channel_from_channel_v2",
        "(nullif(trim(r.channel), '') IS NULL AND nullif(trim(r.channel_v2), '') IS NOT NULL)",
    ),
}


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


# ---------------------------------------------------------------------------
# Typing
# ---------------------------------------------------------------------------

def declared_types(schema: dict) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for table, meta in schema.items():
        out[table] = {
            c["name"]: TYPE_OVERRIDES.get((table, c["name"]))
            or c.get("physical_type")
            or LOGICAL_TYPES.get(c.get("type", ""), "VARCHAR")
            for c in meta["columns"]
        }
    return out


def date_from_text(v: str) -> str:
    """Text -> DATE: ISO, YYYYMMDD, ISO timestamp, or a slash date that only one reading fits."""
    a = f"try_cast(split_part({v}, '/', 1) AS INTEGER)"
    b = f"try_cast(split_part({v}, '/', 2) AS INTEGER)"
    slash = (
        f"CASE WHEN regexp_full_match({v}, '[0-9]{{1,2}}/[0-9]{{1,2}}/[0-9]{{4}}') THEN "
        f"CASE WHEN {a} > 12 THEN try_strptime({v}, '%d/%m/%Y') "
        f"WHEN {b} > 12 THEN try_strptime({v}, '%m/%d/%Y') END END"
    )
    return (
        f"coalesce(try_strptime({v}, '%Y-%m-%d'), try_strptime({v}, '%Y%m%d'), "
        f"try_cast({v} AS TIMESTAMP), {slash})::DATE"
    )


def _target(types: dict[str, str] | None, col: str, raw_type: str) -> str:
    """Dictionary type; columns the dictionary doesn't list (e.g. the Parquet `year` partition) keep their raw type."""
    return (types or {}).get(col, raw_type)


def typed_expr(col: str, raw_type: str, target: str) -> str:
    c = f"r.{_q(col)}"
    if raw_type != "VARCHAR":
        return c if raw_type == target else f"try_cast({c} AS {target})"
    v = f"nullif(trim({c}), '')"
    if target == "VARCHAR":
        return v
    if target == "DATE":
        return date_from_text(v)
    return f"try_cast({v} AS {target})"


# ---------------------------------------------------------------------------
# Identity standardisation from the approved field mapping
# ---------------------------------------------------------------------------

def load_approved_mapping(path=MAPPING_PATH) -> dict[str, list[dict]]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if doc["meta"].get("status") != "approved":
        raise SystemExit(f"{path.name} is not approved (status={doc['meta'].get('status')}) — L1-03 sign-off first.")
    by_table: dict[str, list[dict]] = defaultdict(list)
    for m in doc["mappings"]:
        if m.get("review") != "rejected":
            by_table[m["source_table"]].append(m)
    return by_table


def std_columns(lines: list[dict]) -> dict[str, str]:
    """{std_<field>: SQL}; a field fed by several columns (CRM alt phones) becomes a list."""
    per_field: dict[str, list[str]] = defaultdict(list)
    for m in lines:
        for field, expr in expressions(m["source_column"], m["standard_field"], m["transform"], m.get("params")).items():
            per_field[field].append(expr.replace('"' + m["source_column"] + '"', 'r."' + m["source_column"] + '"'))
    cols = {}
    for field, exprs in per_field.items():
        cols[f"std_{field}"] = exprs[0] if len(exprs) == 1 else f"list_filter([{', '.join(exprs)}], x -> x IS NOT NULL)"
    if "std_postal_code" in cols:
        cols["std_fsa"] = f"left({cols['std_postal_code']}, 3)"
    return cols


# ---------------------------------------------------------------------------
# One table
# ---------------------------------------------------------------------------

def curate_table(
    con: duckdb.DuckDBPyConnection,
    table: str,
    types: dict[str, str] | None,
    mapping_lines: list[dict],
) -> dict:
    raw_cols = [(n, t) for n, t, *_ in con.execute(f"DESCRIBE raw.{_q(table)}").fetchall()]
    raw_type = dict(raw_cols)
    data_cols = [n for n, _ in raw_cols if n not in LINEAGE]
    key = KEY_COLUMNS.get(table)
    key_sql = "concat_ws('|', " + ", ".join(f"r.{_q(k)}" for k in key) + ")" if key else "NULL"

    joins, flags, nulled = [], [], {}
    for i, (t, col, parent, pcol, flag, null_it) in enumerate(fk for fk in FOREIGN_KEYS if fk[0] == table):
        joins.append(f"LEFT JOIN (SELECT DISTINCT {_q(pcol)} AS k FROM raw.{_q(parent)}) p{i} ON p{i}.k = r.{_q(col)}")
        orphan = f"(r.{_q(col)} IS NOT NULL AND p{i}.k IS NULL)"
        flags.append((flag, orphan))
        if null_it:
            nulled[col] = (flag, orphan)
    if table in CUSTOMER_REFS:
        col = _q(CUSTOMER_REFS[table])
        joins.append(f"LEFT JOIN _crm_ids crm ON crm.crm_customer_id = r.{col}")
        flags.append(("customer_not_in_crm", f"(r.{col} IS NOT NULL AND crm.crm_customer_id IS NULL)"))
        flags.append(("customer_deleted_in_crm", "coalesce(crm.deleted, false)"))

    for (t, col), (_, flag, cond) in REPAIRS.items():
        if t == table and col in raw_type:
            flags.append((flag, cond))

    drops = [("exact_duplicate", "_dup_rank > 1")]
    if table == "customers":
        drops.append(("superseded_crm_version", "_version_rank > 1"))
        drops.append(("cdc_deleted", f"coalesce(r.cdc_operation = 'D' OR lower(r.is_deleted::VARCHAR) = 'true', false)"))

    version_rank = (
        ", row_number() OVER (PARTITION BY crm_customer_id ORDER BY effective_from_ts DESC NULLS LAST, "
        "last_profile_update_ts DESC NULLS LAST, ingest_record_hash) AS _version_rank"
        if table == "customers" else ""
    )
    ranked = (
        "SELECT *, row_number() OVER (PARTITION BY ingest_record_hash ORDER BY ingest_load_ts) AS _dup_rank"
        f"{version_rank} FROM raw.{_q(table)}"
    )
    select = []
    for col in data_cols:
        target = _target(types, col, raw_type[col])
        expr = typed_expr(col, raw_type[col], target)
        if col in nulled:
            expr = f"CASE WHEN {nulled[col][1]} THEN NULL ELSE {expr} END"
        if (table, col) in REPAIRS and col in raw_type:
            expr = REPAIRS[(table, col)][0]
        select.append(f"{expr} AS {_q(col)}")
    std = std_columns(mapping_lines)
    select += [f"{e} AS {_q(c)}" for c, e in std.items()]
    if flags:
        flag_list = ", ".join(f"CASE WHEN {cond} THEN '{name}' END" for name, cond in flags)
        select.append(f"list_filter([{flag_list}], x -> x IS NOT NULL) AS dq_flags")
    select += [f"r.{c}" for c in LINEAGE]

    keep = " AND ".join(f"NOT ({cond})" for _, cond in drops)
    from_sql = f"({ranked}) r " + " ".join(joins)

    con.execute(f"CREATE OR REPLACE TABLE curated.{_q(table)} AS SELECT {', '.join(select)} FROM {from_sql} WHERE {keep}")

    stats = {"table": table, "rows_in": con.execute(f"SELECT count(*) FROM raw.{_q(table)}").fetchone()[0]}
    stats["rows_out"] = con.execute(f"SELECT count(*) FROM curated.{_q(table)}").fetchone()[0]

    # Quarantine: dropped rows in full; nulled values with the original value. Count every rule in
    # one scan first and only re-scan for the rules that matched (most match nothing).
    # A row matching several drop rules is quarantined once, under the first.
    drop_conds = [(reason, " AND ".join([f"({c})"] + [f"NOT ({p})" for _, p in drops[:i]]))
                  for i, (reason, c) in enumerate(drops)]
    null_conds = [(col, flag, f"({c}) AND {keep}") for col, (flag, c) in nulled.items()]
    counts = con.execute(
        "SELECT " + ", ".join(f"count_if({c})" for c in [d for _, d in drop_conds] + [n for *_, n in null_conds])
        + f" FROM {from_sql}"
    ).fetchone()
    for (reason, cond), n in zip(drop_conds, counts):
        stats[f"dropped_{reason}"] = n
        if n:
            con.execute(
                f"""INSERT INTO curated._quarantine
                    SELECT '{table}', {key_sql}, '{reason}', 'dropped', NULL, r.ingest_record_hash, to_json(r), now()
                    FROM {from_sql} WHERE {cond}"""
            )
    dropped = sum(v for k, v in stats.items() if k.startswith("dropped_"))
    if dropped != stats["rows_in"] - stats["rows_out"]:
        raise RuntimeError(f"curated.{table}: {stats['rows_in'] - stats['rows_out']} rows removed but {dropped} quarantined")
    for (col, flag, cond), n in zip(null_conds, counts[len(drop_conds):]):
        stats[f"nulled_{flag}"] = n
        if n:
            con.execute(
                f"""INSERT INTO curated._quarantine
                    SELECT '{table}', {key_sql}, '{flag}', 'value_nulled', '{col}=' || r.{_q(col)},
                           r.ingest_record_hash, NULL, now()
                    FROM {from_sql} WHERE {cond}"""
            )
    if flags:
        for name, n in con.execute(
            f"SELECT f, count(*) FROM (SELECT unnest(dq_flags) f FROM curated.{_q(table)}) GROUP BY 1"
        ).fetchall():
            stats[f"flag_{name}"] = n

    # Cast failures: non-empty in raw, NULL after typing (text columns only can fail).
    checks = []
    for col in data_cols:
        target = _target(types, col, raw_type[col])
        if raw_type[col] == "VARCHAR" and target != "VARCHAR":
            expr = typed_expr(col, "VARCHAR", target)
            checks.append((col, target, f"count_if(nullif(trim(r.{_q(col)}), '') IS NOT NULL AND {expr} IS NULL)"))
    if checks:
        res = con.execute(f"SELECT {', '.join(c for *_, c in checks)} FROM raw.{_q(table)} r").fetchone()
        for (col, target, _), failed in zip(checks, res):
            if failed:
                con.execute(
                    "INSERT INTO ops.curate_cast_failures VALUES (?, ?, ?, ?, now())", [table, col, target, failed]
                )
        stats["cast_failures"] = sum(res)
    stats["std_columns"] = len(std)
    return stats


def prepare(con: duckdb.DuckDBPyConnection) -> None:
    """Fresh quarantine + cast-failure tables, and the CRM ID lookup used to flag customer refs."""
    con.execute("CREATE SCHEMA IF NOT EXISTS curated")
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute(
        """CREATE OR REPLACE TABLE curated._quarantine (
               table_name VARCHAR, row_key VARCHAR, reason VARCHAR, action VARCHAR,
               detail VARCHAR, ingest_record_hash VARCHAR, raw_row JSON, quarantined_at TIMESTAMP)"""
    )
    con.execute(
        """CREATE OR REPLACE TABLE ops.curate_cast_failures (
               table_name VARCHAR, column_name VARCHAR, target_type VARCHAR, failed_values BIGINT, run_ts TIMESTAMP)"""
    )
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE _crm_ids AS
            SELECT crm_customer_id, bool_and({CRM_DELETED}) AS deleted FROM raw.customers GROUP BY 1"""
    )


def main() -> None:
    if not DUCKDB_PATH.exists():
        raise SystemExit(f"{DUCKDB_PATH} not found — run `make ingest` first.")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    types = declared_types(schema)
    mapping = load_approved_mapping()

    con = duckdb.connect(str(DUCKDB_PATH))
    # Default is 80% of RAM, which got the process OOM-killed on a 15 GB laptop; spill to disk instead.
    tmp = REPO_ROOT / "data" / "duckdb_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    con.execute("SET memory_limit = '4GB'")
    con.execute(f"SET temp_directory = '{tmp.as_posix()}'")
    con.execute("SET preserve_insertion_order = false")
    tables = [r[0] for r in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'raw' ORDER BY 1").fetchall()]
    if not tables:
        raise SystemExit("No tables in schema raw — run `make ingest` first.")

    prepare(con)

    started = time.time()
    log = []
    for table in tables:
        t0 = time.time()
        stats = curate_table(con, table, types.get(table), mapping.get(table, []))
        log.append(stats)
        extras = {k: v for k, v in stats.items() if k not in ("table", "rows_in", "rows_out", "std_columns") and v}
        print(f"  curated.{table:<26} {stats['rows_in']:>12,} -> {stats['rows_out']:>12,}  "
              f"{'+' + str(stats['std_columns']) + ' std  ' if stats['std_columns'] else ''}"
              f"{extras if extras else ''}  ({time.time() - t0:.0f}s)")

    run_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    rows = [{"table_name": s["table"], "rows_in": s["rows_in"], "rows_out": s["rows_out"],
             "details": json.dumps({k: v for k, v in s.items() if k not in ("table", "rows_in", "rows_out")}),
             "run_ts": run_ts} for s in log]
    con.execute("CREATE OR REPLACE TABLE ops.curate_log (table_name VARCHAR, rows_in BIGINT, rows_out BIGINT, details JSON, run_ts TIMESTAMP)")
    con.executemany("INSERT INTO ops.curate_log VALUES (?, ?, ?, ?, ?)",
                    [[r["table_name"], r["rows_in"], r["rows_out"], r["details"], r["run_ts"]] for r in rows])
    q = con.execute("SELECT reason, action, count(*) FROM curated._quarantine GROUP BY 1, 2 ORDER BY 3 DESC").fetchall()
    f = con.execute("SELECT count(*), sum(failed_values) FROM ops.curate_cast_failures").fetchone()
    con.close()
    print(f"\n{len(tables)} tables curated in {time.time() - started:.0f}s · quarantine: {q} · "
          f"cast failures: {f[1] or 0:,} values in {f[0]} columns (ops.curate_cast_failures)")


if __name__ == "__main__":
    main()
