"""L3-08 — materialise the feature store from ONE definition.

Every registered feature group is a SQL file run over a spine
(case_id, crm_customer_id, as_of_date). Point-in-time is inside the SQL: each
source row is only used if it was recorded before the row's as_of_date.

    offline  spine = every labelled decision snapshot  → features.offline_case
             (case at 0/7/14/30/45/60 days; labels in features.labels_decision)
    online   spine = every open case at snapshot + 1d → features.online_case
             (live scoring; latest values)

Both tables come out of `build_features(con, spine)` — the same function,
the same SQL — so training and scoring cannot drift apart. `parity_check()`
re-computes a sample of online rows through the offline path and asserts
they are identical.

Run: python -m features.materialise            (offline + online)
     python -m features.materialise --online   (online only, fast refresh)
"""

from __future__ import annotations

import argparse
import time

import duckdb

from features.db import _table_exists, connect, snapshot_date
from features.registry import FeatureGroup, load_registry

KEY = ["case_id", "as_of_date"]


def stage_contacts(con: duckdb.DuckDBPyConnection) -> int:
    """Type the columns contact features need, once (the CSV is 1.7 GB)."""
    con.execute(
        """
        CREATE OR REPLACE TABLE features._stg_contacts AS
        SELECT
            crm_customer_id,
            TRY_CAST(contact_ts_local AS TIMESTAMP)                         AS contact_ts,
            direction,
            coalesce(channel_v2, channel)                                   AS channel,
            TRY_CAST(contact_hour_local AS INTEGER)                         AS contact_hour,
            coalesce(TRY_CAST(rpc_flag AS BOOLEAN), false)                  AS rpc,
            coalesce(TRY_CAST(hardship_mentioned_flag AS BOOLEAN), false)   AS hardship_mentioned,
            coalesce(TRY_CAST(dispute_raised_flag AS BOOLEAN), false)       AS dispute_raised,
            coalesce(TRY_CAST(complaint_raised_flag AS BOOLEAN), false)     AS complaint_raised,
            coalesce(TRY_CAST(link_clicked_flag AS BOOLEAN), false)         AS link_clicked,
            coalesce(TRY_CAST(payment_taken_flag AS BOOLEAN), false)        AS payment_taken
        FROM src.contact_history
        WHERE coalesce(channel_v2, channel) IS DISTINCT FROM 'system'
        """
    )
    return con.execute("SELECT count(*) FROM features._stg_contacts").fetchone()[0]


def stage_maps(con: duckdb.DuckDBPyConnection) -> dict:
    """Key bridges the payment and bureau groups need until gold.identity_links
    (L1) replaces them: account -> CRM from the monthly snapshots, and core
    banking CIF -> CRM through the deposit accounts that receive salary credits."""
    if _table_exists(con, "gold", "crm_golden_id"):
        con.execute(
            """
            CREATE OR REPLACE TABLE features._crm_alias AS
            SELECT a.crm_customer_id, b.crm_customer_id AS alias_crm
            FROM gold.crm_golden_id a JOIN gold.crm_golden_id b USING (golden_id)
            """
        )
    else:
        con.execute(
            "CREATE OR REPLACE TABLE features._crm_alias AS "
            "SELECT DISTINCT coll_customer_ref AS crm_customer_id, coll_customer_ref AS alias_crm FROM src.collections_cases"
        )
    con.execute(
        "CREATE OR REPLACE TABLE features._acct_map AS "
        "SELECT DISTINCT account_id, crm_customer_id FROM src.account_monthly_snapshot"
    )
    via_identity = ""
    if _table_exists(con, "gold", "identity_links"):  # L1-06: CIF nodes (deposit + bureau) -> golden_id -> CRM
        via_identity = """
        UNION
        SELECT l.source_key AS cif, g.crm_customer_id
        FROM gold.identity_links l JOIN gold.crm_golden_id g USING (golden_id)
        WHERE l.source_system = 'core_banking'
        """
    con.execute(
        f"""
        CREATE OR REPLACE TABLE features._cif_map AS
        SELECT DISTINCT d.src_customer_ref AS cif, s.crm_customer_id
        FROM (SELECT DISTINCT deposit_account_id, crm_customer_id FROM src.salary_credit_history) s
        JOIN src.deposit_accounts d USING (deposit_account_id)
        WHERE d.src_customer_ref IS NOT NULL
        {via_identity}
        """
    )
    return {
        "crm_aliases": con.execute("SELECT count(*) - count(DISTINCT crm_customer_id) FROM features._crm_alias").fetchone()[0],
        "accounts": con.execute("SELECT count(*) FROM features._acct_map").fetchone()[0],
        "cifs": con.execute("SELECT count(*) FROM features._cif_map").fetchone()[0],
    }


def ensure_text_tables(con: duckdb.DuckDBPyConnection) -> None:
    """Text features read features.text_signals_calls (features/text/transcripts.py).
    On a machine where that hasn't run yet, create it empty so the text
    feature group yields NULLs instead of failing the whole build."""
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS features.text_signals_calls (
            transcript_id VARCHAR, crm_customer_id VARCHAR, case_id VARCHAR, recorded_at TIMESTAMP,
            extractor VARCHAR, hardship_level VARCHAR, hardship_reason VARCHAR, dispute_flag BOOLEAN,
            ptp_intent_strength DOUBLE, sentiment VARCHAR, is_final BOOLEAN
        )
        """
    )


def ensure_note_table(con: duckdb.DuckDBPyConnection) -> None:
    """features.note_signals comes from features/text/notes.py (L3-06); empty until it has run."""
    con.execute(
        "CREATE TABLE IF NOT EXISTS features.note_signals (note_id VARCHAR, case_id VARCHAR, crm_customer_id VARCHAR,"
        " recorded_at TIMESTAMP, hardship_level VARCHAR, p_possible DOUBLE, p_clear DOUBLE, model_version VARCHAR)"
    )


def online_as_of() -> str:
    """Scoring 'today' = the day after the snapshot, so the snapshot day's
    events count (as_of_date is exclusive in every feature SQL)."""
    return str(duckdb.sql(f"SELECT (DATE '{snapshot_date()}' + INTERVAL 1 DAY)::DATE").fetchone()[0])


def build_offline_spine(con: duckdb.DuckDBPyConnection) -> str:
    """Training rows: every labelled decision snapshot (features.labels_decision,
    the case at ages 0/7/14/30/45/60 days while still delinquent)."""
    con.execute(
        """
        CREATE OR REPLACE TABLE features.spine_offline AS
        SELECT case_id, crm_customer_id, as_of_date
        FROM features.labels_decision
        WHERE split IN ('train', 'holdout')
        """
    )
    return "features.spine_offline"


def build_online_spine(con: duckdb.DuckDBPyConnection, as_of: str | None = None) -> str:
    as_of = as_of or online_as_of()
    con.execute(
        f"""
        CREATE OR REPLACE TABLE features.spine_online AS
        SELECT case_id, coll_customer_ref AS crm_customer_id, DATE '{as_of}' AS as_of_date
        FROM src.collections_cases
        WHERE outcome IS NULL
        """
    )
    return "features.spine_online"


def build_features(
    con: duckdb.DuckDBPyConnection, spine: str, target: str, groups: list[FeatureGroup] | None = None
) -> int:
    """Run every registered group over `spine` and write one wide table."""
    groups = groups or load_registry()
    # Customer history follows the person, not one CRM record: the alias spine
    # has one row per case per CRM ID sharing its golden_id (just itself until
    # L1-06 has been built on this laptop).
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _spine_alias AS
        SELECT s.case_id, s.as_of_date, coalesce(a.alias_crm, s.crm_customer_id) AS crm_customer_id
        FROM {spine} s LEFT JOIN features._crm_alias a ON a.crm_customer_id = s.crm_customer_id
        """
    )
    parts = []
    for g in groups:
        sql = g.sql_text().replace("{spine_alias}", "_spine_alias").replace("{spine}", spine)
        con.execute(f"CREATE OR REPLACE TEMP TABLE _grp_{g.name} AS {sql}")
        parts.append((g, f"_grp_{g.name}"))
    select_cols = ["s.case_id", "s.crm_customer_id", "s.as_of_date"]
    joins = []
    for g, t in parts:
        alias = f"g_{g.name}"
        select_cols += [f"{alias}.{f.name}" for f in g.features]
        joins.append(f"LEFT JOIN {t} {alias} ON {alias}.case_id = s.case_id AND {alias}.as_of_date = s.as_of_date")
    con.execute(
        f"CREATE OR REPLACE TABLE {target} AS SELECT {', '.join(select_cols)} FROM {spine} s " + " ".join(joins)
    )
    for _, t in parts:
        con.execute(f"DROP TABLE IF EXISTS {t}")
    return con.execute(f"SELECT count(*) FROM {target}").fetchone()[0]


def write_metadata(con: duckdb.DuckDBPyConnection, groups: list[FeatureGroup]) -> None:
    rows = [
        (f.name, g.name, g.entity, g.type, g.sql, g.logic_version, g.freshness, g.owner, f.dtype, f.description)
        for g in groups
        for f in g.features
    ]
    con.execute(
        """
        CREATE OR REPLACE TABLE features.feature_catalogue (
            feature VARCHAR, feature_group VARCHAR, entity VARCHAR, type VARCHAR, sql_file VARCHAR,
            logic_version INTEGER, freshness VARCHAR, owner VARCHAR, dtype VARCHAR, description VARCHAR,
            materialised_at TIMESTAMP DEFAULT current_timestamp
        )
        """
    )
    con.executemany(
        "INSERT INTO features.feature_catalogue (feature, feature_group, entity, type, sql_file, logic_version,"
        " freshness, owner, dtype, description) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )


def parity_check(con: duckdb.DuckDBPyConnection, sample: int = 500, groups: list[FeatureGroup] | None = None) -> dict:
    """Recompute a sample of online rows through build_features on a fresh
    spine and compare with features.online_case value by value."""
    groups = groups or load_registry()
    con.execute(
        f"CREATE OR REPLACE TABLE features._parity_spine AS "
        f"SELECT case_id, crm_customer_id, as_of_date FROM features.online_case USING SAMPLE {sample} ROWS"
    )
    build_features(con, "features._parity_spine", "features._parity_check", groups)
    # Doubles are compared to 1e-6 (relative): DuckDB may sum in a different
    # order between runs, which moves the 15th significant digit.
    diffs = []
    for f in (f for g in groups for f in g.features):
        c = f.name
        if f.dtype == "double":
            diffs.append(
                f"((a.{c} IS NULL) <> (b.{c} IS NULL) OR abs(a.{c} - b.{c}) > 1e-6 * greatest(1, abs(b.{c})))"
            )
        else:
            diffs.append(f"(a.{c} IS DISTINCT FROM b.{c})")
    diff_expr = " OR ".join(diffs)
    mismatches = con.execute(
        f"""
        SELECT count(*) FROM features._parity_check a
        JOIN features.online_case b USING (case_id, as_of_date)
        WHERE {diff_expr}
        """
    ).fetchone()[0]
    checked = con.execute("SELECT count(*) FROM features._parity_check").fetchone()[0]
    con.execute("DROP TABLE IF EXISTS features._parity_spine")
    con.execute("DROP TABLE IF EXISTS features._parity_check")
    return {"checked": checked, "mismatches": mismatches, "ok": mismatches == 0}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true", help="refresh the online table only")
    args = ap.parse_args()

    t0 = time.time()
    con = connect()
    groups = load_registry()  # refuses protected columns before anything runs
    print(f"registry OK: {sum(len(g.features) for g in groups)} features in {len(groups)} groups")
    ensure_text_tables(con)
    ensure_note_table(con)
    print(f"key bridges: {stage_maps(con)}")
    n = stage_contacts(con)
    print(f"staged {n:,} contacts ({time.time() - t0:.0f}s)")

    if not args.online:
        n = build_features(con, build_offline_spine(con), "features.offline_case", groups)
        print(f"features.offline_case: {n:,} rows ({time.time() - t0:.0f}s)")
    n = build_features(con, build_online_spine(con), "features.online_case", groups)
    print(f"features.online_case: {n:,} rows, as_of {online_as_of()} ({time.time() - t0:.0f}s)")
    write_metadata(con, groups)
    parity = parity_check(con, groups=groups)
    print(f"parity: {parity['checked']} rows re-computed, {parity['mismatches']} mismatches -> "
          f"{'OK' if parity['ok'] else 'FAILED'}")
    print(f"done in {time.time() - t0:.0f}s")
    if not parity["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
