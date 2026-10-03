"""L3-07 — hardship radar + contradiction detector (Rohan + Aman).

For every open case, combine what the customer SAID with what their MONEY shows:

text side (with evidence ids an agent can open)
    call:<transcript_id>#<turn>   hardship stated on a call (L3-05), last 90 days
    note:<note_id>                hardship in an agent note (L3-06, when features.note_signals exists)
    contact:<contact_id>          agent-coded hardship mention on a contact, last 90 days
    case:<case_id>                hardship recorded on the case (agent-coded or customer form)
income side
    salary_credit_history  payroll last month vs the 3 before, payroll gaps, new benefit income
    deposit_accounts       latest snapshot: missed payroll (delay > 14 days), payroll change, EI deposits

Levels (the ones hardship_programs uses):
    clear     the customer stated a specific hardship (text clear), or hinted at it
              (text possible) AND income confirms it
    possible  text possible, or income alone shows a drop — the customer hasn't said it yet
    none      neither

Contradiction detector (signal_conflict = true → human review, both sides shown):
    text_hardship_income_stable   customer reports an income loss (job loss, reduced
                                  pay, waiting for EI) but payroll is steady
    income_drop_not_disclosed     payroll stopped / fell by half but a recent call
                                  recorded no hardship

Writes features.hardship_radar (one row per open case) and
features.hardship_radar_customer (one row per golden_id, contract survivorship:
highest level, union of evidence, any conflict) for L1-10 gold_enrich to copy
into gold.c360_customer.
Run: python -m features.hardship_radar
"""

from __future__ import annotations

import time

from features.db import _table_exists, connect

NOTE_CTE = """
note_side AS (
    SELECT s.case_id,
           max(CASE n.hardship_level WHEN 'clear' THEN 2 WHEN 'possible' THEN 1 ELSE 0 END) AS note_rank,
           list('note:' || n.note_id ORDER BY n.recorded_at DESC) FILTER (WHERE n.hardship_level IN ('clear', 'possible')) AS note_ev
    FROM spine s
    JOIN features._crm_alias a ON a.crm_customer_id = s.crm_customer_id   -- the person's other CRM records too
    JOIN features.note_signals n
      ON n.crm_customer_id = a.alias_crm
     AND n.recorded_at < s.as_of_date
     AND n.recorded_at >= s.as_of_date - INTERVAL 90 DAY
    GROUP BY s.case_id
),
"""
NO_NOTE_CTE = "note_side AS (SELECT NULL::VARCHAR AS case_id, NULL::INTEGER AS note_rank, NULL::VARCHAR[] AS note_ev WHERE false),"


def build_radar(con) -> int:
    notes = NOTE_CTE if _table_exists(con, "features", "note_signals") else NO_NOTE_CTE
    if not _table_exists(con, "features", "_crm_alias"):  # built by features.materialise; self-alias until then
        con.execute(
            "CREATE TABLE features._crm_alias AS SELECT DISTINCT crm_customer_id, crm_customer_id AS alias_crm "
            "FROM features.spine_online"
        )
    con.execute(
        f"""
        CREATE OR REPLACE TABLE features.hardship_radar AS
        WITH spine AS (SELECT case_id, crm_customer_id, as_of_date FROM features.spine_online),
        call_side AS (
            SELECT s.case_id,
                   max(CASE c.hardship_level WHEN 'clear' THEN 2 WHEN 'possible' THEN 1 ELSE 0 END) AS call_rank,
                   arg_max(c.hardship_reason, c.recorded_at) FILTER (WHERE c.hardship_level = 'clear') AS call_reason,
                   list('call:' || c.transcript_id || '#' || coalesce(json_extract_string(c.hardship_evidence, '$[0]'), '?')
                        ORDER BY c.recorded_at DESC) FILTER (WHERE c.hardship_level IN ('clear', 'possible')) AS call_ev,
                   count(*) FILTER (WHERE c.hardship_level = 'none') AS calls_without_hardship
            FROM spine s
            JOIN features.text_signals_calls c
              ON c.is_final AND c.crm_customer_id = s.crm_customer_id
             AND c.recorded_at < s.as_of_date AND c.recorded_at >= s.as_of_date - INTERVAL 90 DAY
            GROUP BY s.case_id
        ),
        {notes}
        contact_side AS (
            SELECT s.case_id,
                   list('contact:' || h.contact_id ORDER BY h.contact_ts_local DESC) AS contact_ev
            FROM spine s
            JOIN src.contact_history h
              ON h.crm_customer_id = s.crm_customer_id
             AND TRY_CAST(h.hardship_mentioned_flag AS BOOLEAN)
             AND TRY_CAST(h.contact_ts_local AS TIMESTAMP) < s.as_of_date
             AND TRY_CAST(h.contact_ts_local AS TIMESTAMP) >= s.as_of_date - INTERVAL 90 DAY
            GROUP BY s.case_id
        ),
        case_side AS (
            SELECT case_id,
                   TRY_CAST(hardship_flag AS BOOLEAN) AND hardship_source IN ('agent_coded', 'customer_form') AS recorded,
                   hardship_reason AS recorded_reason
            FROM src.collections_cases WHERE outcome IS NULL
        ),
        bridge AS (SELECT DISTINCT deposit_account_id, crm_customer_id FROM src.salary_credit_history),
        deposit_side AS (
            SELECT s.case_id,
                   bool_or(TRY_CAST(d.payroll_deposit_flag AS BOOLEAN)
                           AND TRY_CAST(d.payroll_delay_days AS INTEGER) > 14)          AS payroll_missed,
                   min(TRY_CAST(d.payroll_amount_change_pct AS DOUBLE))                  AS dep_payroll_change,
                   bool_or(TRY_CAST(d.ei_deposit_flag AS BOOLEAN))                       AS ei_deposit,
                   list(DISTINCT 'deposit:' || d.deposit_account_id)                     AS deposit_ev
            FROM spine s
            JOIN bridge b ON b.crm_customer_id = s.crm_customer_id
            JOIN src.deposit_accounts d ON d.deposit_account_id = b.deposit_account_id
            GROUP BY s.case_id
        ),
        income AS (
            SELECT s.case_id,
                   (f.has_salary_history = 1 OR d.case_id IS NOT NULL)                   AS has_income_data,
                   f.payroll_change_pct, f.payroll_gap_months_3m, f.new_benefit_income_flag,
                   d.payroll_missed, d.dep_payroll_change, d.ei_deposit, d.deposit_ev,
                   CASE
                       WHEN coalesce(d.payroll_missed, false) AND coalesce(d.ei_deposit, false) THEN 'clear'
                       WHEN f.payroll_change_pct <= -0.5 OR d.dep_payroll_change <= -0.5
                            OR coalesce(f.payroll_gap_months_3m, 0) > 0 THEN 'clear'
                       WHEN f.payroll_change_pct <= -0.3 OR d.dep_payroll_change <= -0.3
                            OR coalesce(d.payroll_missed, false) OR coalesce(d.ei_deposit, false)
                            OR coalesce(f.new_benefit_income_flag, 0) = 1 THEN 'possible'
                       WHEN f.has_salary_history = 1 OR d.case_id IS NOT NULL THEN 'none'
                       ELSE 'unknown'
                   END AS income_level
            FROM spine s
            LEFT JOIN features.online_case f USING (case_id)
            LEFT JOIN deposit_side d USING (case_id)
        ),
        combined AS (
            SELECT s.case_id, s.crm_customer_id, s.as_of_date,
                   greatest(coalesce(cs.call_rank, 0), coalesce(ns.note_rank, 0),
                            CASE WHEN cr.recorded THEN 2 ELSE 0 END,
                            CASE WHEN ct.contact_ev IS NOT NULL THEN 1 ELSE 0 END)    AS text_rank,
                   coalesce(cs.call_reason, cr.recorded_reason)                      AS hardship_reason,
                   i.income_level, i.has_income_data, i.payroll_change_pct, i.dep_payroll_change,
                   i.payroll_missed, i.ei_deposit,
                   coalesce(cs.calls_without_hardship, 0)                            AS calls_without_hardship,
                   list_concat(list_concat(coalesce(cs.call_ev, []::VARCHAR[]), coalesce(ns.note_ev, []::VARCHAR[])),
                               list_concat(CASE WHEN cr.recorded THEN ['case:' || s.case_id] ELSE []::VARCHAR[] END,
                                           coalesce(ct.contact_ev[1:3], []::VARCHAR[])))      AS text_evidence,
                   CASE WHEN i.income_level IN ('clear', 'possible')
                        THEN list_concat(['income:salary_credit_history'], coalesce(i.deposit_ev, []::VARCHAR[]))
                        ELSE []::VARCHAR[] END                                                   AS income_evidence
            FROM spine s
            LEFT JOIN call_side cs USING (case_id)
            LEFT JOIN note_side ns USING (case_id)
            LEFT JOIN contact_side ct USING (case_id)
            LEFT JOIN case_side cr USING (case_id)
            LEFT JOIN income i USING (case_id)
        )
        SELECT
            case_id, crm_customer_id, as_of_date,
            CASE text_rank WHEN 2 THEN 'clear' WHEN 1 THEN 'possible' ELSE 'none' END AS text_level,
            income_level,
            CASE
                WHEN text_rank = 2 THEN 'clear'
                WHEN text_rank = 1 AND income_level IN ('clear', 'possible') THEN 'clear'
                WHEN text_rank = 1 OR income_level IN ('clear', 'possible') THEN 'possible'
                ELSE 'none'
            END                                                                       AS hardship_level,
            hardship_reason,
            CASE
                WHEN text_rank >= 1 AND income_level = 'none'
                     AND coalesce(hardship_reason, 'unstated') IN ('job_loss', 'reduced_income', 'ei_waiting', 'unstated')
                     AND coalesce(payroll_change_pct, dep_payroll_change) > -0.1   -- payroll seen and steady
                     AND NOT coalesce(payroll_missed, false) THEN 'text_hardship_income_stable'
                WHEN text_rank = 0 AND income_level = 'clear' AND calls_without_hardship > 0
                     THEN 'income_drop_not_disclosed'
            END                                                                       AS conflict_type,
            list_concat(text_evidence, income_evidence)                               AS evidence_ids,
            payroll_change_pct, dep_payroll_change AS deposit_payroll_change_pct,
            payroll_missed, ei_deposit
        FROM combined
        """
    )
    con.execute(
        "ALTER TABLE features.hardship_radar ADD COLUMN signal_conflict BOOLEAN"
    )
    con.execute("ALTER TABLE features.hardship_radar ADD COLUMN golden_id VARCHAR")
    if _table_exists(con, "gold", "crm_golden_id"):  # L1-06; L1-10 writes the radar into the C360 by golden_id
        con.execute(
            "UPDATE features.hardship_radar h SET golden_id = g.golden_id "
            "FROM gold.crm_golden_id g WHERE g.crm_customer_id = h.crm_customer_id"
        )
    con.execute("UPDATE features.hardship_radar SET signal_conflict = conflict_type IS NOT NULL")
    build_customer_rollup(con)
    return con.execute("SELECT count(*) FROM features.hardship_radar").fetchone()[0]


def build_customer_rollup(con) -> int:
    """One row per person for the golden C360 (L1-10 gold_enrich), following the
    data contract's survivorship: highest level across the person's open cases,
    the reason from that case, union of evidence ids, any contradiction."""
    con.execute(
        """
        CREATE OR REPLACE TABLE features.hardship_radar_customer AS
        SELECT
            coalesce(golden_id, 'CRM:' || crm_customer_id)                          AS golden_id,
            CASE max(CASE hardship_level WHEN 'clear' THEN 2 WHEN 'possible' THEN 1 ELSE 0 END)
                 WHEN 2 THEN 'clear' WHEN 1 THEN 'possible' ELSE 'none' END        AS hardship_level,
            arg_max(hardship_reason,
                    CASE hardship_level WHEN 'clear' THEN 2 WHEN 'possible' THEN 1 ELSE 0 END) AS hardship_reason,
            list_distinct(flatten(list(evidence_ids)))                              AS hardship_evidence_ids,
            bool_or(signal_conflict)                                                AS hardship_signal_conflict,
            list(DISTINCT case_id)                                                  AS open_case_ids,
            max(as_of_date)                                                         AS as_of_date
        FROM features.hardship_radar
        GROUP BY 1
        """
    )
    return con.execute("SELECT count(*) FROM features.hardship_radar_customer").fetchone()[0]


def summary(con) -> list[tuple]:
    return con.execute(
        """
        SELECT hardship_level, text_level, income_level, count(*) AS cases,
               count(*) FILTER (WHERE signal_conflict) AS conflicts
        FROM features.hardship_radar GROUP BY ALL ORDER BY 1, 2, 3
        """
    ).fetchall()


def main() -> None:
    t0 = time.time()
    con = connect()
    n = build_radar(con)
    print(f"features.hardship_radar: {n:,} open cases ({time.time() - t0:.0f}s)")
    print("level - text - income - cases - conflicts")
    for row in summary(con):
        print("  ", row)
    for ctype, cnt in con.execute(
        "SELECT conflict_type, count(*) FROM features.hardship_radar WHERE signal_conflict GROUP BY 1"
    ).fetchall():
        print(f"  conflict {ctype}: {cnt:,}")


if __name__ == "__main__":
    main()
