"""Decision context for every open case — what the rules and the optimiser read.

features.case_context = open case (collections_cases) + the customer's CRM
record (consent, contact flags, permitted hours, insolvency/deceased flags) +
the hardship level + online features needed by rules (ptp_broken_90d).

Hardship level: from features.hardship_radar (L3-07) when it exists; until
then a v0 rule set over recorded signals:
    clear     hardship recorded on the case (agent-coded or customer form)
    possible  hardship mentioned on a contact in 12 months, payroll down >= 30%,
              a payroll gap, or new benefit income (e.g. EI) started
    none      otherwise
"""

from __future__ import annotations

import duckdb

from features.db import _table_exists

HARDSHIP_V0_SQL = """
CASE
    WHEN TRY_CAST(c.hardship_flag AS BOOLEAN) THEN 'clear'
    WHEN coalesce(f.hardship_mentions_12m, 0) > 0
      OR f.payroll_change_pct <= -0.30
      OR coalesce(f.payroll_gap_months_3m, 0) > 0
      OR coalesce(f.new_benefit_income_flag, 0) = 1 THEN 'possible'
    ELSE 'none'
END
"""


def build_case_context(con: duckdb.DuckDBPyConnection) -> int:
    radar = _table_exists(con, "features", "hardship_radar")
    if radar:
        level_sql = f"coalesce(hr.hardship_level, {HARDSHIP_V0_SQL})"
        conflict_sql = "coalesce(hr.signal_conflict, false)"
        evidence_sql = "array_to_string(hr.evidence_ids, ',')"
        reason_sql = "hr.hardship_reason"
        radar_join = "LEFT JOIN features.hardship_radar hr ON hr.case_id = c.case_id"
    else:
        level_sql = HARDSHIP_V0_SQL
        conflict_sql = "false"
        evidence_sql = "NULL::VARCHAR"
        reason_sql = "NULL::VARCHAR"
        radar_join = ""
    slot_sql, slot_join = "NULL::VARCHAR AS best_call_band, NULL::DOUBLE AS best_p_rpc", ""
    if _table_exists(con, "features", "best_call_slot"):
        slot_sql = "bs.best_call_band, bs.best_p_rpc"
        slot_join = "LEFT JOIN features.best_call_slot bs ON bs.case_id = c.case_id"
    # golden_id from L1-06 (gold.crm_golden_id) when this laptop has built it; NULL otherwise.
    gid_sql, gid_join = "NULL::VARCHAR AS golden_id", ""
    if _table_exists(con, "gold", "crm_golden_id"):
        gid_sql = "g.golden_id"
        gid_join = "LEFT JOIN gold.crm_golden_id g ON g.crm_customer_id = c.coll_customer_ref"
    ptp_sql, ptp_join = "NULL::DOUBLE AS p_break", ""
    if _table_exists(con, "features", "ptp_break_scores"):
        ptp_sql = "pb.p_break"
        ptp_join = "LEFT JOIN features.ptp_break_scores pb ON pb.ptp_id = c.current_ptp_id"
    con.execute(
        f"""
        CREATE OR REPLACE TABLE features.case_context AS
        SELECT
            c.case_id,
            c.coll_customer_ref                                 AS crm_customer_id,
            {gid_sql},
            TRY_CAST(c.case_open_date AS DATE)                  AS case_open_date,
            c.primary_product,
            c.current_bucket,
            TRY_CAST(c.current_dpd AS INTEGER)                  AS current_dpd,
            TRY_CAST(c.total_overdue AS DOUBLE)                 AS total_overdue,
            TRY_CAST(c.total_exposure AS DOUBLE)                AS total_exposure,
            c.queue,
            c.assigned_team,
            c.assigned_agent_id,
            c.current_ptp_id,
            TRY_CAST(c.current_ptp_amount AS DOUBLE)            AS current_ptp_amount,
            TRY_CAST(c.current_ptp_due_date AS DATE)            AS current_ptp_due_date,
            c.dispute_flag, c.dispute_status, c.dispute_type, c.dispute_date,
            c.insolvency_hold_flag, c.deceased_hold_flag, c.cease_contact_flag,
            c.third_party_rep_flag, c.legal_referral_flag, c.legal_status,
            c.vulnerable_customer_flag,
            TRY_CAST(c.contact_cap_7d AS INTEGER)               AS contact_cap_7d,
            TRY_CAST(c.contacts_last_7d AS INTEGER)             AS contacts_last_7d,
            c.hardship_flag                                     AS hardship_recorded,
            c.hardship_reason                                   AS hardship_reason_recorded,
            c.nba_recommendation_last                           AS incumbent_nba,
            TRY_CAST(c.payment_plan_flag AS BOOLEAN)
              AND coalesce(TRY_CAST(c.plan_instalments_paid AS INTEGER), 0)
                  < coalesce(TRY_CAST(c.plan_instalments_total AS INTEGER), 0) AS plan_behind,
            u.consent_call, u.consent_sms, u.consent_email, u.consent_push,
            u.internal_do_not_call_flag, u.cease_communication_flag,
            u.deceased_flag, u.bankruptcy_flag, u.consumer_proposal_flag,
            u.legal_representative_flag, u.credit_counselling_agency_flag,
            u.vulnerability_flag, u.preferred_language, u.time_zone,
            u.permitted_call_start_local, u.permitted_call_end_local, u.sunday_contact_permitted,
            u.preferred_contact_window_start, u.preferred_contact_window_end,
            f.ptp_broken_90d,
            f.payroll_change_pct,
            f.hardship_mentions_12m,
            {level_sql}                                         AS hardship_level,
            {conflict_sql}                                      AS signal_conflict,
            {evidence_sql}                                      AS hardship_evidence_ids,
            {reason_sql}                                        AS hardship_reason_radar,
            {slot_sql},
            {ptp_sql}
        FROM src.collections_cases c
        LEFT JOIN src.customers u ON u.crm_customer_id = c.coll_customer_ref
        LEFT JOIN features.online_case f ON f.case_id = c.case_id
        {radar_join}
        {slot_join}
        {ptp_join}
        {gid_join}
        WHERE c.outcome IS NULL
        """
    )
    return con.execute("SELECT count(*) FROM features.case_context").fetchone()[0]


def load_programmes(con: duckdb.DuckDBPyConnection, as_of: str) -> list[dict]:
    """Current version of each hardship programme on `as_of`."""
    cur = con.execute(
        f"""
        SELECT * FROM src.hardship_programs
        WHERE TRY_CAST(effective_from AS DATE) <= DATE '{as_of}'
          AND TRY_CAST(effective_to AS DATE) >= DATE '{as_of}'
        """
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
