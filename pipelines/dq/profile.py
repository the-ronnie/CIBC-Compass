"""L1-02 — profile every raw table into ops.profile_tables / ops.profile (+ a JSON copy).

Table level: rows, columns, exact-duplicate rows (same ingest_record_hash).
Column level: nulls, blanks, null %, approx distinct, min/max, string lengths, and for
date / ID / phone / postal-like columns the "format shapes" (digits -> 9, upper -> A,
lower -> a), e.g. `9999-99-99` vs `99/99/9999`, or a 10-digit CIF vs a 9-digit one that
lost its leading zero. This is the raw material for L1-03 (field mapping), L1-04
(curate rules) and the DQ report (GOV-02).

Run: `make profile` (after `make ingest`).
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import duckdb
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
_db_path = Path(os.environ.get("DUCKDB_PATH", "data/compass.duckdb"))
DUCKDB_PATH = _db_path if _db_path.is_absolute() else REPO_ROOT / _db_path
JSON_OUT = REPO_ROOT / "artifacts" / "profile" / "raw_profile.json"

LINEAGE_PREFIX = "ingest_"
TOP_SHAPES = 10
SHAPE_COLUMN = re.compile(r"(date|_ts$|_ts_|dob|phone|postal|fsa|_id$|_id_|_ref$|_ref_|cif|_number|transit)")
SHAPE_EXCLUDE = re.compile(r"(_hash|_masked)$")

# Entity keys per table (no keys are declared in the released DDL; these follow the
# data dictionary's "... key" / "... ID" descriptions). Checked for duplicates and nulls.
KEY_COLUMNS: dict[str, list[str]] = {
    "customers": ["crm_customer_id"],
    "card_accounts": ["card_account_id"],
    "loan_accounts": ["loan_id"],
    "deposit_accounts": ["deposit_account_id"],
    "collections_cases": ["case_id"],
    "contact_history": ["contact_id"],
    "promises_to_pay": ["ptp_id"],
    "agent_notes": ["note_id"],
    "call_transcripts": ["transcript_id"],
    "call_transcript_turns": ["transcript_id", "turn_index"],
    "voice_samples": ["voice_sample_id"],
    "external": ["bureau_request_id"],
    "transactions": ["txn_id"],
    "model_scores": ["score_id"],
    "offers": ["offer_id"],
    "agents": ["agent_id"],
    "case_assignment_history": ["assignment_id"],
    "agent_shifts": ["shift_id"],
    "hardship_programs": ["program_id", "version"],
    "metric_definitions": ["metric_id"],
    "benchmark_questions": ["question_id"],
    "reference_documents": ["doc_id"],
    "ops_events": ["event_id"],
    "geo_reference": ["fsa"],
}


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _shape_expr(col: str) -> str:
    return (
        f"regexp_replace(regexp_replace(regexp_replace({_q(col)}, '[0-9]', '9', 'g'),"
        f" '[A-Z]', 'A', 'g'), '[a-z]', 'a', 'g')"
    )


def wants_shapes(column: str, data_type: str) -> bool:
    return data_type == "VARCHAR" and bool(SHAPE_COLUMN.search(column)) and not SHAPE_EXCLUDE.search(column)


def profile_table(con: duckdb.DuckDBPyConnection, table: str) -> tuple[dict, list[dict]]:
    cols = [
        (name, dtype)
        for name, dtype, *_ in con.execute(f"DESCRIBE raw.{_q(table)}").fetchall()
        if not name.startswith(LINEAGE_PREFIX)
    ]

    aggs = ["count(*)", f"count(DISTINCT {LINEAGE_PREFIX}record_hash)", f"any_value({LINEAGE_PREFIX}batch_id)"]
    for name, dtype in cols:
        c = _q(name)
        aggs += [
            f"count(*) - count({c})",
            f"count_if(trim({c}) = '')" if dtype == "VARCHAR" else "0",
            f"approx_count_distinct({c})",
            f"min({c})::VARCHAR",
            f"max({c})::VARCHAR",
            f"min(length({c}))" if dtype == "VARCHAR" else "NULL",
            f"max(length({c}))" if dtype == "VARCHAR" else "NULL",
        ]
    res = con.execute(f"SELECT {', '.join(aggs)} FROM raw.{_q(table)}").fetchone()

    rows, distinct_hashes, batch_id = res[0], res[1], res[2]
    table_row = {
        "table_name": table,
        "row_count": rows,
        "column_count": len(cols),
        "exact_duplicate_rows": rows - distinct_hashes,
        "key_columns": None,
        "duplicate_keys": None,
        "null_keys": None,
        "ingest_batch_id": batch_id,
    }

    key = KEY_COLUMNS.get(table)
    if key:
        kk = ", ".join(_q(c) for c in key)
        null_pred = " OR ".join(f"{_q(c)} IS NULL" for c in key)
        distinct_keys, null_keys = con.execute(
            f"SELECT count(DISTINCT ({kk})), count_if({null_pred}) FROM raw.{_q(table)}"
        ).fetchone()
        table_row.update(
            key_columns=",".join(key), duplicate_keys=rows - distinct_keys, null_keys=null_keys
        )

    col_rows = []
    for i, (name, dtype) in enumerate(cols):
        nulls, blanks, distinct, vmin, vmax, lmin, lmax = res[3 + 7 * i : 3 + 7 * (i + 1)]
        row = {
            "table_name": table,
            "column_name": name,
            "ordinal": i + 1,
            "data_type": dtype,
            "row_count": rows,
            "null_count": nulls,
            "blank_count": blanks,
            "null_pct": round(100.0 * (nulls + blanks) / rows, 4) if rows else None,
            "distinct_approx": distinct,
            "min_value": vmin,
            "max_value": vmax,
            "min_length": lmin,
            "max_length": lmax,
            "n_shapes": None,
            "dominant_shape_pct": None,
            "top_shapes": None,
        }
        if wants_shapes(name, dtype) and rows > nulls + blanks:
            shapes = con.execute(
                f"""
                SELECT {_shape_expr(name)} AS shape, count(*) AS n, any_value({_q(name)}) AS example
                FROM raw.{_q(table)}
                WHERE {_q(name)} IS NOT NULL AND trim({_q(name)}) <> ''
                GROUP BY 1 ORDER BY 2 DESC
                """
            ).fetchall()
            non_empty = sum(n for _, n, _ in shapes)
            row["n_shapes"] = len(shapes)
            row["dominant_shape_pct"] = round(100.0 * shapes[0][1] / non_empty, 4)
            row["top_shapes"] = json.dumps(
                [{"shape": s, "count": n, "example": ex} for s, n, ex in shapes[:TOP_SHAPES]]
            )
        col_rows.append(row)

    return table_row, col_rows


def main() -> None:
    if not DUCKDB_PATH.exists():
        raise SystemExit(f"{DUCKDB_PATH} not found — run `make ingest` first.")

    con = duckdb.connect(str(DUCKDB_PATH))
    tables = [
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'raw' ORDER BY 1"
        ).fetchall()
    ]
    if not tables:
        raise SystemExit("No tables in schema raw — run `make ingest` first.")

    started = time.time()
    profiled_at = pd.Timestamp.now()
    table_rows, col_rows = [], []
    for table in tables:
        t0 = time.time()
        t_row, c_rows = profile_table(con, table)
        table_rows.append(t_row)
        col_rows.extend(c_rows)
        mixed = sum(1 for c in c_rows if (c["n_shapes"] or 0) > 1)
        print(
            f"  {table:<28} {t_row['row_count']:>12,} rows  {t_row['column_count']:>4} cols  "
            f"{t_row['exact_duplicate_rows']:>8,} exact dupes  "
            f"{'-' if t_row['duplicate_keys'] is None else format(t_row['duplicate_keys'], ','):>6} dup keys  "
            f"{mixed:>3} multi-format cols  "
            f"({time.time() - t0:.1f}s)"
        )

    tables_df = pd.DataFrame(table_rows).assign(profiled_at=profiled_at)
    cols_df = pd.DataFrame(col_rows).assign(profiled_at=profiled_at)

    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute("CREATE OR REPLACE TABLE ops.profile_tables AS SELECT * FROM tables_df")
    con.execute("CREATE OR REPLACE TABLE ops.profile AS SELECT * FROM cols_df")
    con.close()

    JSON_OUT.parent.mkdir(parents=True, exist_ok=True)
    JSON_OUT.write_text(
        json.dumps(
            {
                "profiled_at": profiled_at.isoformat(),
                "tables": table_rows,
                "columns": [
                    {**c, "top_shapes": json.loads(c["top_shapes"]) if c["top_shapes"] else None}
                    for c in col_rows
                ],
            },
            indent=1,
            default=str,
        ), encoding="utf-8")

    print(
        f"\nops.profile_tables: {len(table_rows)} tables · ops.profile: {len(col_rows)} columns · "
        f"JSON: {JSON_OUT.relative_to(REPO_ROOT)} · {time.time() - started:.0f}s"
    )


if __name__ == "__main__":
    main()
