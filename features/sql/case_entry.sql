-- Feature group: case_entry (entity: case) — logic v3
-- What the bank knew about the case at the decision date: entry-time columns
-- plus the case's state at its current case age (days in collections, never the customer's age). State uses the point-in-time
-- snapshots dpd_at_day_N / overdue_at_day_N (filled only once the case reaches
-- day N), taking the latest N < days in collections (strictly before the decision day) — the same rule for
-- training rows (case at day 0/7/14/30/45/60) and for today's open cases.
-- Never current_dpd / strategy_code / treatment_path: they are written after
-- the decision and would leak.
-- {spine}: case_id, crm_customer_id, as_of_date
WITH c AS (
    SELECT
        case_id,
        TRY_CAST(case_open_date AS DATE)            AS open_date,
        primary_product,
        TRY_CAST(accounts_in_case_count AS INTEGER) AS accounts_in_case_count,
        TRY_CAST(entry_overdue AS DOUBLE)           AS entry_overdue,
        TRY_CAST(entry_dpd AS INTEGER)              AS entry_dpd,
        case_open_reason,
        TRY_CAST(prior_cases_12m AS INTEGER)        AS prior_cases_12m,
        TRY_CAST(dpd_at_day_7 AS INTEGER)  AS d7,  TRY_CAST(overdue_at_day_7 AS DOUBLE)  AS o7,
        TRY_CAST(dpd_at_day_14 AS INTEGER) AS d14, TRY_CAST(overdue_at_day_14 AS DOUBLE) AS o14,
        TRY_CAST(dpd_at_day_21 AS INTEGER) AS d21, TRY_CAST(overdue_at_day_21 AS DOUBLE) AS o21,
        TRY_CAST(dpd_at_day_30 AS INTEGER) AS d30, TRY_CAST(overdue_at_day_30 AS DOUBLE) AS o30,
        TRY_CAST(dpd_at_day_45 AS INTEGER) AS d45, TRY_CAST(overdue_at_day_45 AS DOUBLE) AS o45,
        TRY_CAST(dpd_at_day_60 AS INTEGER) AS d60, TRY_CAST(overdue_at_day_60 AS DOUBLE) AS o60,
        TRY_CAST(dpd_at_day_90 AS INTEGER) AS d90, TRY_CAST(overdue_at_day_90 AS DOUBLE) AS o90
    FROM src.collections_cases
),
x AS (
    SELECT s.case_id, s.as_of_date, c.*, date_diff('day', c.open_date, s.as_of_date) AS case_age_days
    FROM {spine} s JOIN c USING (case_id)
)
SELECT
    case_id,
    as_of_date,
    primary_product,
    accounts_in_case_count,
    entry_overdue,
    case_open_reason,
    prior_cases_12m,
    (case_open_reason = 'returned_pad')::INTEGER                       AS returned_pad_flag,
    case_age_days                                                      AS days_in_collections,
    CASE WHEN case_age_days > 90 THEN d90 WHEN case_age_days > 60 THEN d60 WHEN case_age_days > 45 THEN d45 WHEN case_age_days > 30 THEN d30
         WHEN case_age_days > 21 THEN d21 WHEN case_age_days > 14 THEN d14 WHEN case_age_days > 7 THEN d7 ELSE entry_dpd END AS case_dpd_latest,
    CASE WHEN case_age_days > 90 THEN o90 WHEN case_age_days > 60 THEN o60 WHEN case_age_days > 45 THEN o45 WHEN case_age_days > 30 THEN o30
         WHEN case_age_days > 21 THEN o21 WHEN case_age_days > 14 THEN o14 WHEN case_age_days > 7 THEN o7 ELSE entry_overdue END
      / nullif(entry_overdue, 0)                                       AS overdue_vs_entry
FROM x
