"""L1-05 — data-quality checks as code -> ops.dq_results (one row per check, every check has a count).

Each check is one SQL query returning (records_affected, records_checked) plus the plain-English
rule and what the pipeline does about it, so the DQ report (GOV-02) and the Trust page read
straight from this table. Checks cover the plan's minimum set — duplicates, missing critical
fields, bad/mixed dates, invalid phones/postcodes, orphan foreign keys, ID mismatches across
systems, schema drift, negative/implausible amounts — plus every data incident the organisers
list in ops_events. Several are things we found ourselves; the README says not all issues are listed.

Run: `make dq` (after `make match`; identity checks read gold.identity_edges_pass1).
"""

from __future__ import annotations

import glob
import json
import time

import duckdb

from pipelines.dq.profile import KEY_COLUMNS
from pipelines.ingest.run import DATA_DIR, DUCKDB_PATH, PARQUET_TABLES

SNAPSHOT = "DATE '2026-09-28'"
BUCKET_OF_DPD = """CASE WHEN current_dpd <= 0 THEN 'current' WHEN current_dpd <= 30 THEN '1-30'
    WHEN current_dpd <= 60 THEN '31-60' WHEN current_dpd <= 90 THEN '61-90' WHEN current_dpd <= 120 THEN '91-120'
    WHEN current_dpd <= 150 THEN '121-150' WHEN current_dpd <= 180 THEN '151-180' ELSE '180+' END"""

# (check_id, category, severity, table, rule, SQL -> (affected, checked), action)
CHECKS: list[tuple[str, str, str, str, str, str, str]] = [
    # --- Missing critical fields ---
    ("MISS-01", "missing_critical", "medium", "customers", "CRM record has no date of birth",
     "SELECT count_if(std_date_of_birth IS NULL), count(*) FROM curated.customers",
     "kept; matching falls back to name + phone/postal rules"),
    ("MISS-02", "missing_critical", "medium", "customers", "CRM record has neither a usable phone nor an email",
     "SELECT count_if(std_phone_e164 IS NULL AND std_email IS NULL), count(*) FROM curated.customers",
     "kept; contactability shown as unknown"),
    ("MISS-03", "missing_critical", "medium", "card_accounts", "Card record has no date of birth",
     "SELECT count_if(std_date_of_birth IS NULL), count(*) FROM curated.card_accounts",
     "kept; identity link needs a full given-name match instead"),
    ("MISS-04", "missing_critical", "medium", "loan_accounts", "Loan record has no date of birth",
     "SELECT count_if(std_date_of_birth IS NULL), count(*) FROM curated.loan_accounts",
     "kept; identity link needs a full given-name match instead"),
    ("MISS-05", "missing_critical", "medium", "deposit_accounts", "Deposit record has no date of birth",
     "SELECT count_if(std_date_of_birth IS NULL), count(*) FROM curated.deposit_accounts",
     "kept; initials-only names without a DOB are not linked (too weak)"),
    ("MISS-06", "missing_critical", "medium", "external", "Bureau record has no subject name or date of birth",
     "SELECT count_if(subject_name_reported IS NULL OR std_date_of_birth IS NULL), count(*) FROM curated.external",
     "kept; linked by CIF only"),
    ("MISS-07", "missing_critical", "high", "collections_cases",
     "Case missing open date, DPD, overdue amount or customer reference",
     "SELECT count_if(case_open_date IS NULL OR current_dpd IS NULL OR total_overdue IS NULL OR coll_customer_ref IS NULL), "
     "count(*) FROM curated.collections_cases",
     "none needed"),
    # --- Dates ---
    ("DATE-01", "bad_mixed_dates", "high", "account_monthly_snapshot",
     "month_end_date delivered in 3 text formats (ISO, YYYYMMDD, slash) although it is one field",
     "SELECT count_if(NOT regexp_full_match(month_end_date, '[0-9]{4}-[0-9]{2}-[0-9]{2}')), count(*) FROM raw.account_monthly_snapshot",
     "standardised to DATE in curate (all parsed)"),
    ("DATE-02", "bad_mixed_dates", "high", "account_monthly_snapshot",
     "Day-first slash dates (31/12/2025) mixed with month-first ones (03/31/2024) in the same column",
     "SELECT count_if(month_end_date LIKE '%/%' AND try_cast(split_part(month_end_date, '/', 1) AS INT) > 12), "
     "count_if(month_end_date LIKE '%/%') "
     "FROM raw.account_monthly_snapshot",
     "read day-first only when the first part > 12 (month-end days always are); never guessed"),
    ("DATE-03", "bad_mixed_dates", "low", "customers", "CRM dob_raw keyed in 3 formats (ISO, slash, 'Mon DD YYYY')",
     "SELECT count_if(NOT regexp_full_match(dob_raw, '[0-9]{4}-[0-9]{2}-[0-9]{2}')), count(dob_raw) FROM raw.customers",
     "not used: the clean date_of_birth column is used instead"),
    ("DATE-04", "bad_mixed_dates", "low", "customers", "CRM dob_raw slash dates where day and month are both <= 12 (ambiguous)",
     "SELECT count_if(regexp_full_match(dob_raw, '[0-9]{2}/[0-9]{2}/[0-9]{4}') AND try_cast(split_part(dob_raw, '/', 1) AS INT) <= 12 "
     "AND try_cast(split_part(dob_raw, '/', 2) AS INT) <= 12), count(dob_raw) FROM raw.customers",
     "not used: the clean date_of_birth column is used instead"),
    ("DATE-05", "bad_mixed_dates", "high", "*", "Non-empty raw values that could not be typed in curate (any table)",
     "SELECT coalesce(sum(failed_values), 0), NULL FROM ops.curate_cast_failures",
     "would be NULLed and counted per column in ops.curate_cast_failures"),
    ("DATE-06", "bad_mixed_dates", "high", "*", "Dates in the future of the 2026-09-28 snapshot (case open date, DOB)",
     f"SELECT (SELECT count_if(case_open_date > {SNAPSHOT}) FROM curated.collections_cases) "
     f"+ (SELECT count_if(std_date_of_birth > {SNAPSHOT}) FROM curated.customers), NULL",
     "none needed"),
    # --- Phones / postcodes ---
    ("PHONE-01", "invalid_phone_postal", "low", "customers", "CRM primary phone keyed in non-E.164 formats (10 formats seen)",
     "SELECT count_if(primary_phone_raw IS NOT NULL AND NOT regexp_full_match(primary_phone_raw, '\\+1[0-9]{10}')), "
     "count(primary_phone_raw) FROM raw.customers",
     "not used: normalised primary_phone_e164 is used"),
    ("PHONE-02", "invalid_phone_postal", "medium", "card_accounts", "Card phone masked (digits 7-8 hidden as 'xxx')",
     "SELECT count_if(cardholder_phone_raw LIKE '%x%'), count(cardholder_phone_raw) FROM raw.card_accounts",
     "standardised to a LIKE pattern (+1587440__35) for partial matching"),
    ("PHONE-03", "invalid_phone_postal", "medium", "*", "Phone present but not a valid North American number (any system)",
     "SELECT (SELECT count_if(secondary_phone_raw IS NOT NULL AND list_count(std_alt_phone_e164) = 0) FROM curated.customers) "
     "+ (SELECT count_if(borrower_phone_raw IS NOT NULL AND std_phone_e164 IS NULL) FROM curated.loan_accounts) "
     "+ (SELECT count_if(holder_phone_raw IS NOT NULL AND std_phone_e164 IS NULL) FROM curated.deposit_accounts) "
     "+ (SELECT count_if(cardholder_phone_raw IS NOT NULL AND std_phone_pattern IS NULL) FROM curated.card_accounts), NULL",
     "NULLed in std_* columns"),
    ("POSTAL-01", "invalid_phone_postal", "low", "customers", "CRM postal code keyed lower-case or without the space",
     "SELECT count_if(postal_code_raw IS NOT NULL AND NOT regexp_full_match(postal_code_raw, '[A-Z][0-9][A-Z] [0-9][A-Z][0-9]')), "
     "count(postal_code_raw) FROM raw.customers",
     "not used: normalised postal_code is used"),
    ("POSTAL-02", "invalid_phone_postal", "medium", "*", "Postal code present but not a valid Canadian code (any system)",
     "SELECT (SELECT count_if(postal_code IS NOT NULL AND std_postal_code IS NULL) FROM curated.customers) "
     "+ (SELECT count_if(cardholder_postal_raw IS NOT NULL AND std_postal_code IS NULL) FROM curated.card_accounts) "
     "+ (SELECT count_if(borrower_postal_raw IS NOT NULL AND std_postal_code IS NULL) FROM curated.loan_accounts) "
     "+ (SELECT count_if(holder_postal_raw IS NOT NULL AND std_postal_code IS NULL) FROM curated.deposit_accounts), NULL",
     "NULLed in std_* columns"),
    # --- Orphan foreign keys ---
    ("FK-01", "orphan_fk", "high", "contact_history", "case_id matches no case (all end in 'X'; stripping it never gives the same customer's case)",
     "SELECT count_if(list_contains(dq_flags, 'orphan_case_id')), count(*) FROM curated.contact_history",
     "case_id NULLed and flagged; row kept so the 7-day contact cap still counts it"),
] + [
    (f"FK-{i:02d}", "orphan_fk", "high" if t == "collections_cases" else "medium", t,
     f"{col} is a well-formed CRM ID missing from the CRM extract",
     f"SELECT count_if(list_contains(dq_flags, 'customer_not_in_crm')), count(*) FROM curated.{t}",
     "kept and flagged; gets a golden_id of its own so every fact still joins")
    for i, (t, col) in enumerate([("collections_cases", "coll_customer_ref"), ("contact_history", "crm_customer_id"),
                                  ("promises_to_pay", "crm_customer_id"), ("agent_notes", "crm_customer_id"),
                                  ("account_monthly_snapshot", "crm_customer_id")], start=2)
] + [
    ("FK-07", "orphan_fk", "medium", "*", "Facts on customers whose CRM record was deleted (CDC 'D')",
     "SELECT (SELECT count_if(list_contains(dq_flags, 'customer_deleted_in_crm')) FROM curated.collections_cases) "
     "+ (SELECT count_if(list_contains(dq_flags, 'customer_deleted_in_crm')) FROM curated.contact_history) "
     "+ (SELECT count_if(list_contains(dq_flags, 'customer_deleted_in_crm')) FROM curated.promises_to_pay), NULL",
     "kept and flagged"),
    # --- Identity across systems ---
    ("ID-01", "id_mismatch", "high", "deposit_accounts", "CIF lost its leading zeros (bureau always has 10 digits)",
     "SELECT count_if(length(src_customer_ref) < 10), count(*) FROM raw.deposit_accounts",
     "zero-padded to 10 digits; lifts CIF matches to the bureau from 495,420 to 580,000"),
    ("ID-02", "id_mismatch", "high", "account_monthly_snapshot",
     "Account -> CRM bridge points at a different person (DOB and name disagree)",
     "SELECT count_if(NOT accepted AND via = 'account_bridge' AND rule NOT LIKE '%no_crm_record'), "
     "count_if(via = 'account_bridge') FROM gold.identity_edges_pass1",
     "link rejected; kept for audit in gold.identity_edges_pass1"),
    ("ID-03", "id_mismatch", "medium", "account_monthly_snapshot", "Account -> CRM bridge points at a CRM ID missing from the CRM extract",
     "SELECT count_if(via = 'account_bridge' AND rule LIKE '%no_crm_record'), count_if(via = 'account_bridge') "
     "FROM gold.identity_edges_pass1",
     "not linked (nothing to check the identity against)"),
    ("ID-04", "duplicates", "high", "customers", "Same person held as two CRM records (shared national-ID hash)",
     "SELECT count(national_id_hash) - count(DISTINCT national_id_hash), count(national_id_hash) FROM curated.customers",
     "merged under one golden_id after an identity check"),
    ("ID-05", "duplicates", "medium", "customers", "CRM record deleted upstream (CDC operation 'D')",
     "SELECT count(*), (SELECT count(*) FROM raw.customers) FROM curated._quarantine "
     "WHERE table_name = 'customers' AND reason = 'cdc_deleted'",
     "quarantined (full raw row kept in curated._quarantine)"),
    # --- Schema / value drift, known incidents ---
    ("DRIFT-02", "schema_drift", "high", "contact_history",
     "REL-0926: channel renamed to channel_v2 upstream on 26 Sep; newest contacts have no channel",
     "SELECT count_if(nullif(trim(channel), '') IS NULL AND nullif(trim(channel_v2), '') IS NOT NULL), count(*) FROM raw.contact_history",
     "repaired in curate: channel = coalesce(channel, channel_v2) (same vocabulary, never conflicting)"),
    ("INC-01", "known_incident", "low", "external",
     "DFI-0812: bureau file loaded with a shifted column; looked for out-of-range bureau values in the Aug 2026 file",
     "SELECT count_if(risk_score NOT BETWEEN 300 AND 900 OR revolving_utilisation NOT BETWEEN 0 AND 3 "
     "OR months_since_oldest_trade NOT BETWEEN 0 AND 900), count(*) FROM curated.external "
     "WHERE src_file_name = 'bureau_refresh_202608.csv'",
     "none found in the delivered data; monitored"),
    # --- Amounts / internal consistency ---
    ("AMT-01", "implausible_amounts", "high", "collections_cases", "Negative overdue or exposure amount",
     "SELECT count_if(total_overdue < 0 OR total_exposure < 0), count(*) FROM curated.collections_cases", "none needed"),
    ("AMT-02", "implausible_amounts", "high", "collections_cases", "current_bucket disagrees with current_dpd",
     f"SELECT count_if(current_bucket <> {BUCKET_OF_DPD}), count(*) FROM curated.collections_cases",
     "kept; models use current_dpd, the bucket is display only"),
    ("AMT-03", "implausible_amounts", "medium", "promises_to_pay", "Promise for a zero or negative amount",
     "SELECT count_if(ptp_amount <= 0), count(*) FROM curated.promises_to_pay", "kept and counted"),
    ("AMT-04", "implausible_amounts", "low", "external", "More hard inquiries in the last 3 months than in the last 12",
     "SELECT count_if(inquiries_hard_3m > inquiries_hard_12m), count(*) FROM curated.external",
     "kept; same ~1% rate in every monthly bureau file, so not incident-related"),
    ("AMT-05", "implausible_amounts", "medium", "customers", "Negative or > $5M declared annual income",
     "SELECT count_if(declared_annual_income < 0 OR declared_annual_income > 5000000), count(declared_annual_income) "
     "FROM curated.customers", "none needed"),
]


def _generic_checks(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Duplicates / key integrity and Parquet schema drift across every table, one row each with per-table detail."""
    raw_tables = [r[0] for r in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'raw' ORDER BY 1").fetchall()]
    dup_rows, dup_keys, null_keys = {}, {}, {}
    for t in raw_tables:
        n, d = con.execute(f'SELECT count(*), count(DISTINCT ingest_record_hash) FROM raw."{t}"').fetchone()
        dup_rows[t] = n - d
        if t in KEY_COLUMNS:
            k = ", ".join(f'"{c}"' for c in KEY_COLUMNS[t])
            nn = " OR ".join(f'"{c}" IS NULL' for c in KEY_COLUMNS[t])
            dk, nk = con.execute(f'SELECT count(*) - count(DISTINCT ({k})), count_if({nn}) FROM raw."{t}"').fetchone()
            dup_keys[t], null_keys[t] = dk, nk

    drift = {}
    for t in PARQUET_TABLES:
        schemas = {}
        for f in sorted(glob.glob(str(DATA_DIR / t / "*" / "*.parquet"))):
            year = f.split("year=")[1].split("/")[0].split("\\")[0]
            schemas.setdefault(year, set()).update(
                (r[0], r[1]) for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{f}')").fetchall())
        names = set().union(*schemas.values()) if schemas else set()
        drift[t] = sum(1 for s in schemas.values() if s != names)

    total_rows = sum(con.execute(f'SELECT count(*) FROM raw."{t}"').fetchone()[0] for t in raw_tables)
    return [
        dict(check_id="DUP-01", category="duplicates", severity="high", table_name="*",
             rule="Exact duplicate rows (identical content) in any raw table",
             records_affected=sum(dup_rows.values()), records_checked=total_rows,
             action="dropped to curated._quarantine (none today)", detail={k: v for k, v in dup_rows.items() if v}),
        dict(check_id="KEY-01", category="duplicates", severity="high", table_name="*",
             rule="Duplicate entity keys (24 keyed tables, e.g. case_id, contact_id, crm_customer_id)",
             records_affected=sum(dup_keys.values()), records_checked=None,
             action="none needed", detail={k: v for k, v in dup_keys.items() if v}),
        dict(check_id="KEY-02", category="missing_critical", severity="high", table_name="*",
             rule="Null entity keys (24 keyed tables)", records_affected=sum(null_keys.values()), records_checked=None,
             action="none needed", detail={k: v for k, v in null_keys.items() if v}),
        dict(check_id="DRIFT-01", category="schema_drift", severity="medium", table_name="*",
             rule="Yearly Parquet files whose columns or types differ from the other years of the same table",
             records_affected=sum(drift.values()), records_checked=None,
             action="read with union_by_name, which absorbs drift if it appears; none found today",
             detail={k: v for k, v in drift.items() if v}),
    ]


def run(con: duckdb.DuckDBPyConnection) -> list[dict]:
    results = _generic_checks(con)
    for check_id, category, severity, table, rule, sql, action in CHECKS:
        try:
            affected, checked = con.execute(sql).fetchone()
            detail = {}
        except duckdb.Error as e:  # a missing upstream table must not hide the other checks
            affected, checked, detail = None, None, {"error": str(e).splitlines()[0]}
        results.append(dict(check_id=check_id, category=category, severity=severity, table_name=table, rule=rule,
                            records_affected=affected, records_checked=checked, action=action, detail=detail))
    run_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute(
        """CREATE OR REPLACE TABLE ops.dq_results (
               run_ts TIMESTAMP, check_id VARCHAR, category VARCHAR, severity VARCHAR, table_name VARCHAR, rule VARCHAR,
               records_affected BIGINT, records_checked BIGINT, pct_affected DOUBLE, action VARCHAR, detail JSON)"""
    )
    con.executemany(
        "INSERT INTO ops.dq_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [[run_ts, r["check_id"], r["category"], r["severity"], r["table_name"], r["rule"], r["records_affected"],
          r["records_checked"],
          round(100.0 * r["records_affected"] / r["records_checked"], 4)
          if r["records_affected"] is not None and r["records_checked"] else None,
          r["action"], json.dumps(r["detail"])] for r in results],
    )
    return results


def main() -> None:
    con = duckdb.connect(str(DUCKDB_PATH))
    started = time.time()
    results = run(con)
    con.close()
    for r in results:
        n = r["records_affected"]
        shown = "ERROR " + r["detail"]["error"] if n is None else f"{n:>10,}"
        print(f"  {r['check_id']:<9} {r['severity']:<6} {r['table_name']:<25} {shown}  {r['rule'][:70]}")
    errors = [r["check_id"] for r in results if r["records_affected"] is None]
    print(f"\n{len(results)} checks -> ops.dq_results in {time.time() - started:.0f}s"
          + (f"; {len(errors)} could not run: {errors}" if errors else ""))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
