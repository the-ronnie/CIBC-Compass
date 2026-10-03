"""L1-03 — LLM-drafted, human-approved raw -> standard identity field mapping.

    python3 -m pipelines.curate.field_mapping draft            # LLM drafts, then verify; writes the YAML
    python3 -m pipelines.curate.field_mapping verify           # re-verify after a human edits the YAML
    python3 -m pipelines.curate.field_mapping approve --by "Name"   # human sign-off, then commit

The LLM sees metadata only (column names, data-dictionary descriptions, null %, value *shapes*),
never values. Every proposed line is then checked deterministically against the full data:
how many values the transform parses, and — through the account -> CRM bridge in
account_monthly_snapshot / salary_credit_history — how often the result agrees with the CRM
record of the same customer. The commit that flips `status: approved` is the approval record.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import duckdb
import yaml

from pipelines.curate.transforms import NAME_PATTERNS, STANDARD_FIELDS, TRANSFORMS, expressions
from pipelines.ingest.run import DUCKDB_PATH, RELEASE_DIR, REPO_ROOT

MAPPING_PATH = REPO_ROOT / "config" / "field_mapping.yaml"
PROMPT_NAME, PROMPT_VERSION = "field_mapping", "1"
PROMPT_PATH = REPO_ROOT / "llm" / "prompts" / f"{PROMPT_NAME}_v{PROMPT_VERSION}.md"

IDENTITY_COLUMNS: dict[str, list[str]] = {
    "customers": [
        "crm_customer_id", "duplicate_of_crm_id", "first_name", "middle_name", "last_name",
        "preferred_name", "full_name_raw", "name_suffix", "date_of_birth", "dob_raw",
        "primary_phone_raw", "primary_phone_e164", "secondary_phone_raw", "work_phone_raw", "email",
        "address_line1", "address_line2", "city", "province_code", "postal_code", "postal_code_raw",
        "fsa", "national_id_hash",
    ],
    "card_accounts": [
        "src_customer_ref", "cardholder_name_raw", "cardholder_dob_raw", "cardholder_phone_raw",
        "cardholder_postal_raw",
    ],
    "loan_accounts": [
        "src_customer_ref", "borrower_name_raw", "borrower_dob_raw", "borrower_phone_raw",
        "borrower_postal_raw", "co_borrower_ref",
    ],
    "deposit_accounts": [
        "src_customer_ref", "holder_name_raw", "holder_dob_raw", "holder_phone_raw",
        "holder_postal_raw", "joint_holder_ref",
    ],
    "external": ["bank_subject_ref", "subject_name_reported", "subject_dob_reported", "subject_address_reported"],
    "bureau_history": ["bank_subject_ref"],
    "collections_cases": ["coll_customer_ref"],
}
NAME_COLUMN = re.compile(r"name")

# Row key + (row_key, crm_customer_id) pairs for checking a mapping against CRM.
BRIDGES = {
    "card_accounts": "SELECT card_account_id AS row_key, crm_customer_id FROM raw.card_accounts "
                     "JOIN acct_crm ON account_id = card_account_id",
    "loan_accounts": "SELECT loan_id AS row_key, crm_customer_id FROM raw.loan_accounts "
                     "JOIN acct_crm ON account_id = loan_id",
    "deposit_accounts": "SELECT deposit_account_id AS row_key, crm_customer_id FROM raw.deposit_accounts "
                        "JOIN acct_crm ON account_id = deposit_account_id",
    "external": "SELECT e.bureau_request_id AS row_key, ac.crm_customer_id FROM raw.external e "
                "JOIN raw.deposit_accounts d ON lpad(d.src_customer_ref, 10, '0') = e.bank_subject_ref "
                "JOIN acct_crm ac ON ac.account_id = d.deposit_account_id",
}
ROW_KEY = {"card_accounts": "card_account_id", "loan_accounts": "loan_id",
           "deposit_accounts": "deposit_account_id", "external": "bureau_request_id"}
CRM_AGREEMENT = {
    "date_of_birth": "v.val = c.dob",
    "given_name": "v.val = c.given",
    "family_name": "v.val = c.family",
    "given_initial": "v.val = c.initial",
    "phone_e164": "v.val = c.phone",
    "phone_pattern": "c.phone LIKE v.val",
    "postal_code": "v.val = c.postal",
}
MIN_PARSED_PCT, MIN_AGREE_PCT = 95.0, 80.0


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _llm_shape(value_shape: str) -> str:
    # D/L/l rather than 9/A/a: shapes like '999-999-9999' would trip the gateway's PII regexes.
    return value_shape.replace("9", "D").replace("A", "L")


def _name_token_class(tok: str) -> str:
    def cls(part: str) -> str:
        core = part.rstrip(",")
        c = "I" if re.fullmatch(r"[A-Za-z]\.?", core) else "U" if core.isupper() else "T" if core[:1].isupper() else "l"
        return c + ("," if part.endswith(",") else "")

    # Keep '/' visible: cards store some names as FAMILY/GIVEN with no space.
    return "/".join(cls(p) for p in tok.split("/"))


# ---------------------------------------------------------------------------
# Catalogue (metadata only) -> LLM draft
# ---------------------------------------------------------------------------

def build_catalogue(con: duckdb.DuckDBPyConnection) -> list[dict]:
    schema = json.loads((RELEASE_DIR / "schema" / "schema.json").read_text(encoding="utf-8"))
    shape = (
        "regexp_replace(regexp_replace(regexp_replace({c}, '[0-9]', '9', 'g'), '[A-Z]', 'A', 'g'), '[a-z]', 'a', 'g')"
    )
    catalogue = []
    for table, cols in IDENTITY_COLUMNS.items():
        meta = {c["name"]: c for c in schema[table]["columns"]}
        for col in cols:
            c = _q(col)
            rows, empty, distinct = con.execute(
                f"SELECT count(*), count_if({c} IS NULL OR trim({c}::VARCHAR) = ''), approx_count_distinct({c}) "
                f"FROM raw.{table}"
            ).fetchone()
            shapes = con.execute(
                f"SELECT {shape.format(c=c + '::VARCHAR')} s, count(*) n FROM "
                f"(SELECT {c} FROM raw.{table} WHERE {c} IS NOT NULL AND trim({c}::VARCHAR) <> '' USING SAMPLE 200000 ROWS) "
                f"GROUP BY 1 ORDER BY 2 DESC"
            ).fetchall()
            total = sum(n for _, n in shapes) or 1
            entry = {
                "table": table,
                "column": col,
                "description": meta[col].get("description"),
                "sensitivity": meta[col].get("sensitivity"),
                "null_pct": round(100.0 * empty / rows, 2) if rows else None,
                "distinct_approx": distinct,
                "format_shapes": [
                    {"shape": _llm_shape(s), "pct": round(100.0 * n / total, 1)} for s, n in shapes[:5]
                ],
            }
            if NAME_COLUMN.search(col) and col not in ("name_suffix",):
                vals = [v[0] for v in con.execute(
                    f"SELECT {c} FROM raw.{table} WHERE {c} IS NOT NULL USING SAMPLE 20000 ROWS").fetchall()]
                counts = Counter(" ".join(_name_token_class(t) for t in str(v).split()) for v in vals)
                entry["name_token_shapes"] = [
                    {"shape": s, "pct": round(100.0 * n / len(vals), 1)} for s, n in counts.most_common(5)
                ]
                entry["format_shapes"] = []  # character shapes of names are noise; token shapes say more
            catalogue.append(entry)
    return catalogue


def _parse_llm_json(text: str) -> list[dict]:
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < 0:
        raise ValueError(f"LLM reply has no JSON array: {text[:300]!r}")
    return json.loads(text[start : end + 1])


def draft(catalogue: list[dict]) -> tuple[list[dict], dict]:
    from llm import gateway

    result = gateway.call(
        purpose="field_mapping",
        prompt_name=PROMPT_NAME,
        version=PROMPT_VERSION,
        inputs={
            "columns": catalogue,
            "standard_fields": STANDARD_FIELDS,
            "transforms": TRANSFORMS,
            "name_patterns": NAME_PATTERNS,
        },
        model_tier="frontier",
        system=PROMPT_PATH.read_text(encoding="utf-8"),
        max_tokens=32768,
    )
    lines = _parse_llm_json(result["text"])
    meta = {
        "model": result["model"],
        "prompt": f"{PROMPT_NAME}_v{PROMPT_VERSION}",
        "drafted_at": datetime.now().isoformat(timespec="seconds"),
        "tokens_in": result["tokens_in"],
        "tokens_out": result["tokens_out"],
        "cost_usd": round(result["cost_usd"], 4),
    }
    return lines, meta


# ---------------------------------------------------------------------------
# Deterministic verification
# ---------------------------------------------------------------------------

def _prepare_bridges(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE acct_crm AS
        SELECT DISTINCT account_id, crm_customer_id FROM raw.account_monthly_snapshot
        UNION
        SELECT DISTINCT deposit_account_id, crm_customer_id FROM raw.salary_credit_history
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE crm_ref AS
        SELECT crm_customer_id,
               try_cast(date_of_birth AS DATE)                          AS dob,
               upper(strip_accents(trim(first_name)))                  AS given,
               upper(strip_accents(trim(last_name)))                   AS family,
               left(upper(strip_accents(trim(first_name))), 1)         AS initial,
               primary_phone_e164                                      AS phone,
               postal_code                                             AS postal
        FROM raw.customers
        """
    )
    for table, sql in BRIDGES.items():
        con.execute(f"CREATE OR REPLACE TEMP TABLE bridge_{table} AS {sql}")


def verify_line(con: duckdb.DuckDBPyConnection, line: dict) -> tuple[dict, list[str]]:
    table, col = line.get("source_table"), line.get("source_column")
    field, transform = line.get("standard_field"), line.get("transform")
    issues: list[str] = []

    if field not in STANDARD_FIELDS:
        issues.append(f"unknown standard_field {field!r}")
    if transform not in TRANSFORMS:
        issues.append(f"unknown transform {transform!r}")
    if issues:
        return {}, issues
    try:
        exprs = expressions(col, field, transform, line.get("params"))
    except ValueError as e:
        return {}, [str(e)]
    if not exprs:
        return {"used": False}, []

    c = _q(col)
    non_empty = con.execute(
        f"SELECT count_if({c} IS NOT NULL AND trim({c}::VARCHAR) <> '') FROM raw.{table}"
    ).fetchone()[0]
    evidence: dict = {"non_empty_in": non_empty, "outputs": {}}

    for out_field, expr in exprs.items():
        out = {}
        n_out = con.execute(f"SELECT count({expr}) FROM raw.{table}").fetchone()[0]
        out["non_null_out"] = n_out
        out["parsed_pct"] = round(100.0 * n_out / non_empty, 2) if non_empty else None
        if out_field == "date_of_birth":
            out["plausible_pct"] = con.execute(
                f"SELECT round(100.0 * count_if(v BETWEEN DATE '1900-01-01' AND DATE '2010-12-31') / nullif(count(v), 0), 2) "
                f"FROM (SELECT {expr} AS v FROM raw.{table})"
            ).fetchone()[0]
        if table in BRIDGES and out_field in CRM_AGREEMENT:
            checked, agree = con.execute(
                f"""
                WITH v AS (SELECT {_q(ROW_KEY[table])} AS row_key, {expr} AS val FROM raw.{table}),
                     j AS (SELECT v.row_key, bool_or({CRM_AGREEMENT[out_field]}) AS ok
                           FROM v JOIN bridge_{table} b USING (row_key) JOIN crm_ref c USING (crm_customer_id)
                           WHERE v.val IS NOT NULL GROUP BY 1)
                SELECT count(*), count_if(ok) FROM j
                """
            ).fetchone()
            out["crm_rows_checked"] = checked
            out["agree_with_crm_pct"] = round(100.0 * agree / checked, 2) if checked else None
        evidence["outputs"][out_field] = out

        # Name sources legitimately lack middle names, and some carry initials only, so only the
        # family name of a parsed name has to be (nearly) always present.
        partial_by_design = transform == "name_parse" and out_field != "family_name"
        if out["parsed_pct"] is not None and out["parsed_pct"] < MIN_PARSED_PCT and not partial_by_design:
            issues.append(f"{out_field}: only {out['parsed_pct']}% of non-empty values produce a value")
        if out.get("agree_with_crm_pct") is not None and out["agree_with_crm_pct"] < MIN_AGREE_PCT:
            issues.append(f"{out_field}: agrees with CRM on only {out['agree_with_crm_pct']}% of bridged rows")

    if field in ("source_customer_key", "linked_customer_key"):
        key = next(iter(exprs.values()))
        lengths = con.execute(
            f"SELECT length(k), count(*) FROM (SELECT {key} AS k FROM raw.{table}) "
            f"WHERE regexp_full_match(k, '[0-9]+') GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall()
        if len(lengths) > 1:
            evidence["digit_key_lengths"] = {int(n): c for n, c in lengths}
            issues.append(f"all-digit keys come in {len(lengths)} lengths {sorted(n for n, _ in lengths)} "
                          "— leading zeros lost? consider lpad")

    if table == "deposit_accounts" and field == "source_customer_key":
        key = next(iter(exprs.values()))
        evidence["distinct_keys_found_in_bureau"] = con.execute(
            f"SELECT count(DISTINCT k) FROM (SELECT {key} AS k FROM raw.deposit_accounts) "
            f"JOIN raw.external ON k = bank_subject_ref"
        ).fetchone()[0]
    return evidence, issues


def verify(mappings: list[dict]) -> list[dict]:
    con = duckdb.connect(str(DUCKDB_PATH))
    try:
        _prepare_bridges(con)
        expected = {(t, c) for t, cols in IDENTITY_COLUMNS.items() for c in cols}
        seen = set()
        for line in mappings:
            key = (line.get("source_table"), line.get("source_column"))
            evidence, issues = verify_line(con, line) if key in expected else ({}, ["column not in identity scope"])
            if key in seen:
                issues.append("duplicate mapping line for this column")
            seen.add(key)
            line["evidence"] = evidence
            line["issues"] = issues
            line.setdefault("review", "pending")
            print(f"  {key[0]}.{key[1]:<26} -> {line.get('standard_field'):<20} {line.get('transform'):<24} "
                  f"{'; '.join(issues) if issues else 'ok'}")
        for t, c in sorted(expected - seen):
            mappings.append({"source_table": t, "source_column": c, "standard_field": None,
                             "issues": ["LLM returned no mapping for this column"], "review": "pending"})
            print(f"  {t}.{c:<26} -> MISSING from draft")
    finally:
        con.close()
    return mappings


# ---------------------------------------------------------------------------
# YAML
# ---------------------------------------------------------------------------

HEADER = """\
# L1-03 field mapping: raw identity columns of the 5 source systems -> standard fields.
# Drafted by an LLM from metadata only (no values sent), then verified on the full data:
#   parsed_pct          share of non-empty raw values the transform turns into a value
#   agree_with_crm_pct  share of rows whose value equals the CRM record of the same customer,
#                       via the account -> CRM bridge (account_monthly_snapshot, salary_credit_history;
#                       bureau rows via zero-padded CIF -> deposit account). <100% is expected:
#                       a bridge can point at a duplicate CRM record of the same person.
# A human reviews every line (`review: ok | changed | rejected`), then runs
#   python3 -m pipelines.curate.field_mapping approve --by "<name>"
# and commits. That commit is the approval record. L1-04 (curate) reads only approved mappings.
"""


def write_yaml(meta: dict, mappings: list[dict]) -> None:
    order = ["source_table", "source_column", "standard_field", "transform", "params", "confidence",
             "rationale", "evidence", "issues", "review", "review_note"]
    lines = [{k: m[k] for k in order if k in m} for m in mappings]
    lines.sort(key=lambda m: (list(IDENTITY_COLUMNS).index(m["source_table"]) if m["source_table"] in IDENTITY_COLUMNS else 99,
                              m["source_column"]))
    body = yaml.safe_dump({"meta": meta, "mappings": lines}, sort_keys=False, allow_unicode=True, width=110)
    MAPPING_PATH.write_text(HEADER + "\n" + body, encoding="utf-8")


def read_yaml() -> tuple[dict, list[dict]]:
    doc = yaml.safe_load(MAPPING_PATH.read_text(encoding="utf-8"))
    return doc["meta"], doc["mappings"]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("draft")
    sub.add_parser("verify")
    ap_approve = sub.add_parser("approve")
    ap_approve.add_argument("--by", required=True)
    ap_approve.add_argument("--accept-pending", action="store_true",
                            help="the approver has read every `review: pending` line and accepts it as is")
    args = ap.parse_args(argv)

    if args.cmd == "draft":
        con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
        catalogue = build_catalogue(con)
        con.close()
        print(f"catalogue: {len(catalogue)} identity columns (metadata only) -> LLM")
        lines, drafted = draft(catalogue)
        print(f"LLM returned {len(lines)} lines ({drafted['model']}, ${drafted['cost_usd']}); verifying on full data\n")
        meta = {"status": "draft", "approved_by": None, "approved_at": None, "drafted": drafted}
        mappings = verify(lines)
    elif args.cmd == "verify":
        meta, mappings = read_yaml()
        mappings = verify([{k: v for k, v in m.items() if k not in ("evidence", "issues")} for m in mappings])
        if meta.get("status") == "approved":
            meta.update(status="draft", approved_by=None, approved_at=None)
            print("\nmapping changed since approval -> status reset to draft")
    else:
        meta, mappings = read_yaml()
        pending = [m for m in mappings if m.get("review") == "pending"]
        if pending and not args.accept_pending:
            sys.exit(f"{len(pending)} lines still `review: pending` — review them, or pass --accept-pending "
                     "if you have read them all and accept them as drafted")
        for m in pending:
            m["review"] = "ok"
        unresolved = [f"{m['source_table']}.{m['source_column']}" for m in mappings
                      if m.get("issues") and m.get("review") != "rejected"]
        if unresolved:
            sys.exit(f"lines with verification issues must be fixed or set to `review: rejected`: {unresolved}")
        meta.update(status="approved", approved_by=args.by, approved_at=datetime.now().isoformat(timespec="seconds"))

    meta["verified_at"] = datetime.now().isoformat(timespec="seconds") if args.cmd != "approve" else meta.get("verified_at")
    write_yaml(meta, mappings)
    flagged = sum(1 for m in mappings if m.get("issues"))
    print(f"\nwrote {MAPPING_PATH.relative_to(REPO_ROOT)}: {len(mappings)} lines, {flagged} flagged, status={meta['status']}")


if __name__ == "__main__":
    main()
