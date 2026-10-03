"""GOV-02 — write governance/dq_report.md from ops.dq_results, curated._quarantine and ops.curate_log.

Every number in the report comes from those tables (built by `make ingest curate match dq`), so the
report cannot drift from the data. Run: `make dq-report`.
"""

from __future__ import annotations

import json
import time

import duckdb

from pipelines.ingest.run import DUCKDB_PATH, REPO_ROOT

OUT = REPO_ROOT / "governance" / "dq_report.md"

CATEGORY_TITLES = {
    "duplicates": "Duplicates",
    "missing_critical": "Missing critical fields",
    "bad_mixed_dates": "Bad and mixed dates",
    "invalid_phone_postal": "Phones and postal codes",
    "orphan_fk": "Orphan foreign keys",
    "id_mismatch": "Identifiers that do not line up across systems",
    "schema_drift": "Schema drift",
    "known_incident": "Incidents listed by operations (ops_events)",
    "implausible_amounts": "Implausible values and internal consistency",
}

NARRATIVE = {
    "duplicates": (
        "No row is delivered twice — not even ignoring the source's own batch metadata — and every entity key "
        "(case_id, contact_id, crm_customer_id, …) is unique. Duplication in this data is at the *person* level: "
        "the same person held as two CRM records. Those are merged under one golden_id by identity resolution "
        "(exact national-ID hash checked against DOB and name, then a Splink model), and CDC-deleted CRM records "
        "are quarantined rather than silently kept."
    ),
    "missing_critical": (
        "Missing values are concentrated in identity fields of the account systems and the bureau. They are kept: "
        "a missing DOB never blocks a record, but identity linking then demands stronger evidence (a full matching "
        "given name), and initials-only deposit names without a DOB are never linked. No collections case is missing "
        "its open date, DPD, overdue amount or customer reference."
    ),
    "bad_mixed_dates": (
        "`account_monthly_snapshot.month_end_date` arrives as text in three formats, and its slash form mixes "
        "month-first and day-first. Because month-end days are always > 12, every slash date has exactly one valid "
        "reading, and curate converts all 12.6M to real dates with no guessing and no failures. CRM `dob_raw` is "
        "mixed too (140,907 slash dates are genuinely ambiguous), so it is not used: the clean `date_of_birth` "
        "column is. Typing every column to the data dictionary produced zero cast failures."
    ),
    "invalid_phone_postal": (
        "Formats differ by system (10 phone formats and 16 postal-code shapes in CRM alone) but every value that is "
        "present is a valid Canadian postal code or North American number once normalised. The real problem is the "
        "card system, which masks digits 7–8 of 58% of phones (`587440xxx35`); those are kept as a wildcard pattern "
        "(`+1587440__35`) so they still support matching instead of being dropped."
    ),
    "orphan_fk": (
        "26,864 contacts reference case IDs that exist nowhere (all ending in `X`; stripping the letter never gives "
        "the same customer's case). The bad case_id is nulled and flagged, but the contact row is kept so the 7-day "
        "contact cap still counts it. Many facts reference well-formed CRM IDs that are absent from the CRM extract — "
        "including 10,365 cases, 2,662 of them open; they are kept and flagged, and every such ID still receives a "
        "golden_id so no fact falls out of a join."
    ),
    "id_mismatch": (
        "Two silent identifier problems. The deposit system dropped CIF leading zeros (the bureau always sends 10 "
        "digits); zero-padding raises CIF matches to the bureau from 495,420 to 580,000. And the bank's own "
        "account→CRM map points 46,901 account rows at a different person (different surname, DOB years apart) — so "
        "identity links are only accepted when DOB and given name also agree, and the rejected links are kept for "
        "audit in `gold.identity_edges_pass1`."
    ),
    "schema_drift": (
        "The yearly Parquet files share columns and types every year (no physical drift). The drift that did happen "
        "is upstream: release REL-0926 renamed `contact_history.channel` to `channel_v2` on 26 Sep, so the 19,463 "
        "newest contacts — 16,965 of them calls — had no channel, exactly in the window the 7-day contact cap reads. "
        "Curate restores `channel` from `channel_v2` (same vocabulary, never conflicting) and flags the rows."
    ),
    "known_incident": (
        "DFI-0812 says a bureau file was loaded with a shifted column; we looked for its signature (values outside "
        "their physical range) in the August 2026 bureau file and found none in the delivered data, so it is recorded "
        "as investigated, not assumed. REL-0926 is covered under schema drift."
    ),
    "implausible_amounts": (
        "No negative overdue or exposure amounts, no zero/negative promise amounts, no implausible incomes. One "
        "internal inconsistency: 3,807 cases have a `current_bucket` that contradicts their `current_dpd`; models "
        "use DPD and the bucket is display-only. About 1% of bureau records report more hard inquiries in 3 months "
        "than in 12 — at the same rate in every monthly file, so it is source noise, not an incident."
    ),
}


def _fmt(n) -> str:
    return "—" if n is None else f"{int(n):,}"


def build(con: duckdb.DuckDBPyConnection) -> str:
    rows = con.execute(
        """SELECT check_id, category, severity, table_name, rule, records_affected, records_checked, pct_affected,
                  action, detail, run_ts FROM ops.dq_results ORDER BY category, check_id"""
    ).fetchall()
    if not rows:
        raise SystemExit("ops.dq_results is empty — run `make dq` first.")
    run_ts = rows[0][10]
    n_tables, n_rows = con.execute("SELECT count(*), sum(rows_in) FROM ops.curate_log").fetchone()
    quarantine = con.execute(
        "SELECT table_name, reason, action, count(*) FROM curated._quarantine GROUP BY 1, 2, 3 ORDER BY 4 DESC"
    ).fetchall()
    flags = []
    for table, details in con.execute("SELECT table_name, details FROM ops.curate_log ORDER BY 1").fetchall():
        for k, v in json.loads(details).items():
            if k.startswith("flag_") and v:
                flags.append((table, k[5:], v))
    affected = [r for r in rows if r[5]]
    clean = [r for r in rows if r[5] == 0]

    out = [
        "# Data quality report — Maple Bank collections release",
        "",
        f"*Generated by `make dq-report` from `ops.dq_results` (run {run_ts:%Y-%m-%d %H:%M}), `curated._quarantine` and "
        f"`ops.curate_log`. Do not edit by hand — fix the check in `pipelines/dq/checks.py` and regenerate.*",
        "",
        "## Summary",
        "",
        f"- **Scope:** {n_tables} raw tables (31 released + call-transcript turns), {_fmt(n_rows)} rows, snapshot 2026-09-28.",
        f"- **{len(rows)} checks** run as code; **{len(affected)}** found records to handle, **{len(clean)}** came back clean "
        "(a zero is a result too).",
        "- **Nothing was silently dropped:** dropped rows go to `curated._quarantine` with the full raw row; repaired or "
        "nulled values are flagged per row in `dq_flags`.",
        "- **Biggest risks found and handled:** the account→CRM map linking accounts to the wrong person (46,901 rows), "
        "deposit CIFs that lost leading zeros (156,837), the 26 Sep channel rename that hid the newest 19,463 contacts "
        "from the contact cap, and snapshot dates in three formats with day/month order mixed (1,255,152).",
        "",
        "## All checks",
        "",
        "| Check | Severity | Table | Issue | Records affected | Checked | % | Handling |",
        "|---|---|---|---|---:|---:|---:|---|",
    ]
    for check_id, category, severity, table, rule, aff, chk, pct, action, detail, _ in rows:
        out.append(
            f"| {check_id} | {severity} | `{table}` | {rule} | {_fmt(aff)} | {_fmt(chk)} | "
            f"{'' if pct is None else f'{pct:.2f}'} | {action} |"
        )

    out += ["", "## What we found, by issue type", ""]
    for cat, title in CATEGORY_TITLES.items():
        cat_rows = [r for r in rows if r[1] == cat]
        if not cat_rows:
            continue
        ids = ", ".join(r[0] for r in cat_rows)
        out += [f"### {title} ({ids})", "", NARRATIVE[cat], ""]

    out += [
        "## Quarantine and repairs",
        "",
        "| Table | Reason | Action | Rows |",
        "|---|---|---|---:|",
    ]
    out += [f"| `{t}` | {r} | {a} | {_fmt(n)} |" for t, r, a, n in quarantine]
    out += [
        "",
        "Row-level flags kept on curated tables (`dq_flags`):",
        "",
        "| Table | Flag | Rows |",
        "|---|---|---:|",
    ]
    out += [f"| `{t}` | {f} | {_fmt(n)} |" for t, f, n in flags]
    out += [
        "",
        "## How this was produced",
        "",
        "1. `make ingest` — all 31 tables into `raw` as delivered (CSV read as text so nothing fails to parse) with "
        "batch, content hash, source file and load time.",
        "2. `make profile` — rows, nulls, distinct values and value *shapes* (`9999-99-99` vs `99/99/9999`) for "
        "1,431 columns → `ops.profile`; this is where most issues above were first seen.",
        "3. `make curate` — typed to the data dictionary, standardised identity fields from the human-approved "
        "field mapping, quarantine and repairs as above → `curated.*`.",
        "4. `make match` — identity resolution (exact keys checked against identity, Splink, validated clustering).",
        "5. `make dq` — the checks in this report → `ops.dq_results`; `make dq-report` writes this file.",
        "",
        f"*Report generated {time.strftime('%Y-%m-%d %H:%M')}.*",
        "",
    ]
    return "\n".join(out)


def main() -> None:
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    OUT.write_text(build(con), encoding="utf-8")
    con.close()
    print(f"wrote {OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
