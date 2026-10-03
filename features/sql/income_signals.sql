-- Feature group: income_signals (entity: customer, point-in-time) — logic v2
-- v2: dropped non_payroll_income_3m (tracks age through pension income; L4-09 proxy check).
-- Monthly salary/income credits from salary_credit_history. A month is only
-- known once it has ended, so only months whose last day is before as_of_date
-- are used. employer_flag = 'N' rows are non-payroll income (EI, CPP, transfers).
-- m1 = the latest complete month, m2..m4 = the three before it.
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
WITH sc AS (
    SELECT
        crm_customer_id,
        last_day(TRY_CAST(credit_month || '-01' AS DATE))               AS month_end,
        employer_flag,
        coalesce(TRY_CAST(credit_amount_total AS DOUBLE), 0)           AS amount,
        coalesce(TRY_CAST(gap_flag AS BOOLEAN), false)                  AS gap_flag,
        TRY_CAST(first_credit_date AS DATE)                             AS first_credit_date
    FROM src.salary_credit_history
),
m AS (
    SELECT
        s.case_id,
        s.as_of_date,
        sc.employer_flag,
        sc.amount,
        sc.gap_flag,
        sc.first_credit_date,
        sc.month_end,
        date_diff('month', sc.month_end, last_day(s.as_of_date - INTERVAL 1 MONTH)) + 1 AS months_back
    FROM {spine_alias} s
    JOIN sc
      ON sc.crm_customer_id = s.crm_customer_id
     AND sc.month_end < s.as_of_date
     AND sc.month_end >= s.as_of_date - INTERVAL 13 MONTH
)
SELECT
    s.case_id,
    s.as_of_date,
    sum(m.amount) FILTER (WHERE m.employer_flag = 'Y' AND m.months_back = 1)                    AS payroll_m1,
    sum(m.amount) FILTER (WHERE m.employer_flag = 'Y' AND m.months_back BETWEEN 2 AND 4) / 3.0   AS payroll_avg_m2_m4,
    CASE WHEN sum(m.amount) FILTER (WHERE m.employer_flag = 'Y' AND m.months_back BETWEEN 2 AND 4) > 0
         THEN coalesce(sum(m.amount) FILTER (WHERE m.employer_flag = 'Y' AND m.months_back = 1), 0)
              / (sum(m.amount) FILTER (WHERE m.employer_flag = 'Y' AND m.months_back BETWEEN 2 AND 4) / 3.0) - 1
    END                                                                                          AS payroll_change_pct,
    count(*) FILTER (WHERE m.employer_flag = 'Y' AND m.gap_flag AND m.months_back <= 3)          AS payroll_gap_months_3m,
    (count(*) FILTER (WHERE m.employer_flag = 'N' AND m.months_back <= 3 AND m.amount > 0) > 0
     AND count(*) FILTER (WHERE m.employer_flag = 'N' AND m.months_back BETWEEN 4 AND 12 AND m.amount > 0) = 0)::INTEGER
                                                                                                 AS new_benefit_income_flag,
    avg(extract('day' FROM m.first_credit_date)) FILTER (WHERE m.employer_flag = 'Y' AND m.months_back = 1)
      - avg(extract('day' FROM m.first_credit_date)) FILTER (WHERE m.employer_flag = 'Y' AND m.months_back BETWEEN 2 AND 4)
                                                                                                 AS payroll_day_shift,
    (count(m.month_end) > 0)::INTEGER                                                            AS has_salary_history
FROM {spine} s
LEFT JOIN m USING (case_id, as_of_date)
GROUP BY s.case_id, s.as_of_date
