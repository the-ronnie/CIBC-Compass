-- Feature group: delinquency_history (entity: customer, point-in-time) — logic v1
-- Credit-product month-end snapshots (account_monthly_snapshot, quarter-ends
-- Dec 2023 onwards) and this customer's earlier collections cases.
-- Only snapshots dated before as_of_date and earlier cases whose outcome was
-- recorded before as_of_date are used.
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
WITH snap AS (
    SELECT
        crm_customer_id,
        TRY_CAST(month_end_date AS DATE)                    AS month_end,
        product_type,
        TRY_CAST(dpd AS INTEGER)                            AS dpd,
        TRY_CAST(balance AS DOUBLE)                         AS balance,
        TRY_CAST(limit_or_original_amount AS DOUBLE)        AS limit_amt,
        TRY_CAST(minimum_due AS DOUBLE)                     AS minimum_due,
        TRY_CAST(payment_made AS DOUBLE)                    AS payment_made
    FROM src.account_monthly_snapshot
    WHERE product_type NOT IN ('chequing', 'savings', 'tfsa_savings', 'usd_account', 'deposit')
),
sn AS (
    SELECT
        s.case_id,
        s.as_of_date,
        max(x.dpd) FILTER (WHERE x.month_end >= s.as_of_date - INTERVAL 365 DAY)          AS max_dpd_12m,
        count(*) FILTER (WHERE x.dpd > 0 AND x.month_end >= s.as_of_date - INTERVAL 365 DAY) AS delinquent_snapshots_12m,
        max(x.month_end)                                                                 AS latest_snapshot
    FROM {spine_alias} s
    LEFT JOIN snap x
           ON x.crm_customer_id = s.crm_customer_id
          AND x.month_end < s.as_of_date
          AND x.month_end >= s.as_of_date - INTERVAL 365 DAY
    GROUP BY s.case_id, s.as_of_date
),
latest AS (
    SELECT
        s.case_id,
        s.as_of_date,
        sum(x.balance)                                                       AS credit_balance_latest,
        sum(x.balance) FILTER (WHERE x.product_type IN ('card', 'loc', 'heloc'))
          / nullif(sum(x.limit_amt) FILTER (WHERE x.product_type IN ('card', 'loc', 'heloc')), 0) AS revolving_utilisation_latest,
        sum(x.payment_made) / nullif(sum(x.minimum_due), 0)                  AS payment_to_minimum_latest,
        count(DISTINCT x.product_type)                                       AS credit_product_types
    FROM {spine_alias} s
    JOIN sn USING (case_id, as_of_date)
    JOIN snap x
      ON x.crm_customer_id = s.crm_customer_id
     AND x.month_end = sn.latest_snapshot
    GROUP BY s.case_id, s.as_of_date
),
prior AS (
    SELECT
        s.case_id,
        s.as_of_date,
        count(*)                                                             AS prior_cases_total,
        avg((coalesce(TRY_CAST(p.cure_flag AS BOOLEAN), false)
             AND TRY_CAST(p.days_to_cure AS INTEGER) <= 30)::INTEGER)        AS prior_cure_30d_rate,
        max(TRY_CAST(p.hardship_flag AS BOOLEAN)::INTEGER)                   AS prior_hardship_case
    FROM {spine_alias} s
    JOIN src.collections_cases p
      ON p.coll_customer_ref = s.crm_customer_id
     AND p.case_id <> s.case_id
     AND TRY_CAST(p.outcome_date AS DATE) < s.as_of_date
    GROUP BY s.case_id, s.as_of_date
)
SELECT
    s.case_id,
    s.as_of_date,
    sn.max_dpd_12m,
    sn.delinquent_snapshots_12m,
    latest.credit_balance_latest,
    latest.revolving_utilisation_latest,
    latest.payment_to_minimum_latest,
    latest.credit_product_types,
    coalesce(prior.prior_cases_total, 0)                                     AS prior_cases_total,
    prior.prior_cure_30d_rate,
    coalesce(prior.prior_hardship_case, 0)                                   AS prior_hardship_case
FROM {spine} s
LEFT JOIN sn     USING (case_id, as_of_date)
LEFT JOIN latest USING (case_id, as_of_date)
LEFT JOIN prior  USING (case_id, as_of_date)
