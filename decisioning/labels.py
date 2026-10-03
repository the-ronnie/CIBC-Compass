"""L3-01 — labels, label maturity, hold-out split and the A0-A7 action map.

Writes three tables:

features.labels_case   one row per collections case
    cure_30d        1 if the case returned to current within 30 days of opening
                    (cure_flag AND days_to_cure <= 30). Same definition as the
                    certified `cure_rate` metric restricted to 30 days.
    label_mature    only cases opened >= 30 days before the snapshot can have a
                    30-day label (opened <= snapshot - 30d). Immature cases get
                    cure_30d = NULL, never 0 — otherwise recent cases look
                    "not cured" and a model learns the calendar.
    split           train / holdout / immature. Hold-out = the last N mature
                    calendar months (config/settings.yaml holdout.months).
    hist_action     the historical treatment mapped to our action families
                    A0-A7 (see ACTION_FAMILIES), used for evaluation and IPW.
    randomised      assignment_method = 'random' — the subset where test_cell
                    is a real experiment (TBC #5).

features.labels_decision  one row per case per decision age (0, 7, 14, 30, 45,
                       60 days) while the case is still delinquent: cure in the
                       next 30 days — the training rows for the cure model
features.labels_ptp    one row per resolved promise: promise_broken (1/0)
features.labels_rpc    one row per outbound call attempt: rpc (1/0) + local slot

Run: python -m decisioning.labels
"""

from __future__ import annotations

import time

from features.db import connect, load_settings, snapshot_date

# Our action families (design §2.6). The plain-English names are reused by the
# optimiser, the explanations and the app.
DECISION_AGES = (0, 7, 14, 30, 45, 60)

ACTION_FAMILIES = {
    "A0": "Wait / no contact (monitor for self-cure)",
    "A1": "Digital reminder with payment link",
    "A2": "Call in the best time slot",
    "A3": "Offer a payment plan",
    "A4": "Offer a hardship programme",
    "A5": "Promise-to-pay reminder",
    "A6": "Pause collections for dispute",
    "A7": "Escalate (senior agent / legal review)",
}

# Historical treatment -> action family. Order matters: the first rule that
# matches wins. Escalation-type treatments only map to A7; early digital
# channels to A1, calls to A2.
HIST_ACTION_SQL = """
CASE
    WHEN TRY_CAST(dispute_flag AS BOOLEAN)
         AND TRY_CAST(dispute_date AS DATE) <= TRY_CAST(case_open_date AS DATE) + INTERVAL 30 DAY THEN 'A6'
    WHEN TRY_CAST(hardship_program_accepted AS BOOLEAN) OR current_treatment = 'hardship_review' THEN 'A4'
    WHEN TRY_CAST(payment_plan_flag AS BOOLEAN) THEN 'A3'
    WHEN current_treatment IN ('senior_agent_escalation', 'legal_handoff', 'final_demand_letter',
                               'debt_sale', 'legal_recovery') THEN 'A7'
    WHEN test_cell = 'no_contact_holdout' OR treatment_path IS NULL THEN 'A0'
    WHEN split_part(treatment_path, '>', 1) = 'CALL' THEN 'A2'
    ELSE 'A1'
END
"""


def build_labels(con) -> dict:
    settings = load_settings()
    snap = snapshot_date()
    holdout_months = int(settings.get("holdout", {}).get("months", 3))

    # Last mature open date = snapshot - 30 days (2026-08-29 for 2026-09-28).
    maturity_cutoff = con.execute(f"SELECT (DATE '{snap}' - INTERVAL 30 DAY)::DATE").fetchone()[0]
    # Hold-out = the last N calendar months with mature cases (the newest one
    # only up to the maturity cutoff): Jun, Jul, Aug 2026 for N = 3.
    holdout_start = con.execute(
        f"SELECT (date_trunc('month', DATE '{maturity_cutoff}') - INTERVAL {holdout_months - 1} MONTH)::DATE"
    ).fetchone()[0]

    con.execute(
        f"""
        CREATE OR REPLACE TABLE features.labels_case AS
        WITH c AS (
            SELECT
                case_id,
                coll_customer_ref                                AS crm_customer_id,
                TRY_CAST(case_open_date AS DATE)                 AS case_open_date,
                primary_product,
                test_cell,
                assignment_method,
                strategy_code,
                treatment_path,
                current_treatment,
                TRY_CAST(cure_flag AS BOOLEAN)                   AS cure_flag,
                TRY_CAST(days_to_cure AS INTEGER)                AS days_to_cure,
                TRY_CAST(dpd_at_day_30 AS INTEGER)               AS dpd_at_day_30,
                TRY_CAST(entry_overdue AS DOUBLE)                AS entry_overdue,
                TRY_CAST(hardship_flag AS BOOLEAN)               AS hardship_flag_outcome,
                {HIST_ACTION_SQL}                                AS hist_action
            FROM src.collections_cases
        )
        SELECT
            *,
            date_trunc('month', case_open_date)::DATE            AS open_month,
            case_open_date <= DATE '{maturity_cutoff}'           AS label_mature,
            CASE WHEN case_open_date <= DATE '{maturity_cutoff}'
                 THEN (coalesce(cure_flag, false) AND days_to_cure <= 30)::INTEGER END AS cure_30d,
            CASE
                WHEN case_open_date > DATE '{maturity_cutoff}' THEN 'immature'
                WHEN case_open_date >= DATE '{holdout_start}' THEN 'holdout'
                ELSE 'train'
            END                                                  AS split,
            assignment_method = 'random'                         AS randomised,
            (test_cell <> 'no_contact_holdout' AND treatment_path IS NOT NULL) AS contacted
        FROM c
        """
    )

    # Decision snapshots: a case is re-decided as it ages (the nightly batch
    # scores open cases of every age), so training rows are the case at ages
    # 0, 7, 14, 30, 45 and 60 days while still uncured, labelled "cures within
    # the next 30 days". Same spine shape the online table uses (case at today).
    ages = ", ".join(f"({a})" for a in DECISION_AGES)
    con.execute(
        f"""
        CREATE OR REPLACE TABLE features.labels_decision AS
        WITH a AS (SELECT * FROM (VALUES {ages}) t(age)),
        c AS (
            SELECT l.case_id, l.crm_customer_id, l.case_open_date, l.cure_flag, l.days_to_cure,
                   l.randomised, l.test_cell, l.hist_action,
                   TRY_CAST(cc.outcome_date AS DATE) AS outcome_date
            FROM features.labels_case l JOIN src.collections_cases cc USING (case_id)
        )
        SELECT c.case_id, c.crm_customer_id, a.age,
               (c.case_open_date + to_days(a.age))::DATE                     AS as_of_date,
               c.case_open_date, c.randomised, c.test_cell, c.hist_action,
               (c.case_open_date + to_days(a.age + 30))::DATE <= DATE '{snap}' AS label_mature,
               CASE WHEN (c.case_open_date + to_days(a.age + 30))::DATE <= DATE '{snap}'
                    THEN (coalesce(c.cure_flag, false) AND c.days_to_cure > a.age
                          AND c.days_to_cure <= a.age + 30)::INTEGER END     AS cure_30d,
               CASE
                   WHEN (c.case_open_date + to_days(a.age + 30))::DATE > DATE '{snap}' THEN 'immature'
                   WHEN (c.case_open_date + to_days(a.age))::DATE >= DATE '{holdout_start}' THEN 'holdout'
                   ELSE 'train'
               END                                                           AS split
        FROM c CROSS JOIN a
        WHERE (c.case_open_date + to_days(a.age))::DATE <= DATE '{snap}'
          AND NOT (coalesce(c.cure_flag, false) AND c.days_to_cure <= a.age)  -- still delinquent
          AND (c.outcome_date IS NULL OR c.outcome_date > c.case_open_date + to_days(a.age))
        """
    )

    con.execute(
        f"""
        CREATE OR REPLACE TABLE features.labels_ptp AS
        SELECT
            ptp_id,
            case_id,
            crm_customer_id,
            TRY_CAST(ptp_created_ts AS TIMESTAMP)                AS ptp_created_ts,
            TRY_CAST(ptp_due_date AS DATE)                       AS ptp_due_date,
            ptp_status,
            (ptp_status IN ('broken', 'partially_kept'))::INTEGER AS promise_broken
        FROM src.promises_to_pay
        WHERE ptp_status IN ('kept', 'broken', 'partially_kept')
          AND TRY_CAST(ptp_due_date AS DATE) + INTERVAL (coalesce(TRY_CAST(grace_days AS INTEGER), 0)) DAY
              <= DATE '{snap}'
        """
    )

    con.execute(
        """
        CREATE OR REPLACE TABLE features.labels_rpc AS
        SELECT
            contact_id,
            case_id,
            crm_customer_id,
            TRY_CAST(contact_ts_local AS TIMESTAMP)              AS contact_ts_local,
            TRY_CAST(contact_hour_local AS INTEGER)              AS contact_hour_local,
            CASE
                WHEN TRY_CAST(contact_hour_local AS INTEGER) < 12 THEN '08-12'
                WHEN TRY_CAST(contact_hour_local AS INTEGER) < 17 THEN '12-17'
                ELSE '17-21'
            END                                                  AS time_band,
            day_of_week,
            coalesce(TRY_CAST(rpc_flag AS BOOLEAN), false)::INTEGER AS rpc
        FROM src.contact_history
        WHERE coalesce(channel_v2, channel) = 'call'   -- REL-0926: channel renamed
          AND direction = 'outbound'
        """
    )

    summary = con.execute(
        """
        SELECT split, count(*) AS cases, avg(cure_30d) AS cure_30d_rate,
               min(case_open_date) AS first_open, max(case_open_date) AS last_open
        FROM features.labels_case GROUP BY split ORDER BY first_open
        """
    ).fetchall()
    return {
        "maturity_cutoff": str(maturity_cutoff),
        "holdout_start": str(holdout_start),
        "splits": summary,
        "ptp_labels": con.execute("SELECT count(*), avg(promise_broken) FROM features.labels_ptp").fetchone(),
        "rpc_labels": con.execute("SELECT count(*), avg(rpc) FROM features.labels_rpc").fetchone(),
        "decisions": con.execute(
            "SELECT split, count(*), avg(cure_30d) FROM features.labels_decision GROUP BY 1 ORDER BY 1"
        ).fetchall(),
    }


def randomisation_check(con) -> list[tuple]:
    """30-day cure by test_cell on the randomised, mature subset — tells us
    whether contact strategy changes cure (it is the only unbiased view)."""
    return con.execute(
        """
        SELECT test_cell, count(*) AS cases, round(avg(cure_30d), 4) AS cure_30d_rate
        FROM features.labels_case
        WHERE randomised AND label_mature
        GROUP BY 1 ORDER BY 1
        """
    ).fetchall()


def main() -> None:
    t0 = time.time()
    con = connect()
    out = build_labels(con)
    print(f"maturity cutoff {out['maturity_cutoff']} - hold-out from {out['holdout_start']}")
    for split, n, rate, first, last in out["splits"]:
        rate_txt = "n/a" if rate is None else f"{rate:.4f}"
        print(f"  {split:9s} {n:>8,} cases  cure_30d={rate_txt}  opened {first} -> {last}")
    print(f"  promise labels: {out['ptp_labels'][0]:,} (broken rate {out['ptp_labels'][1]:.4f})")
    print(f"  RPC labels:     {out['rpc_labels'][0]:,} outbound calls (RPC rate {out['rpc_labels'][1]:.4f})")
    for split, n, rate in out["decisions"]:
        print(f"  decision rows {split:9s} {n:>8,}  cure_30d={'n/a' if rate is None else f'{rate:.4f}'}")
    print("randomised subset, cure_30d by test_cell:")
    for cell, n, rate in randomisation_check(con):
        print(f"  {cell:20s} {n:>7,}  {rate}")
    print(f"done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
