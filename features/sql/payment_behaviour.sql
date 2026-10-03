-- Feature group: payment_behaviour (entity: customer, point-in-time) — logic v2
-- v2: no field that is filled in later. card_statements.days_late is only set once
-- the minimum is eventually paid and loan_instalments.instalment_status is the
-- status at the snapshot — both can reveal the future. Lateness is rebuilt "as
-- known on as_of_date" from the due date and the payment / paid date only.
-- Card statements (minimum paid by the due date, days late, cash advances) and
-- loan instalments (pre-authorised debits returned NSF, late / unpaid instalments).
-- Accounts reach the customer through features._acct_map (account_monthly_snapshot
-- account -> CRM; replaced by gold.identity_links once L1-06 publishes it).
-- Only statements whose due date and instalments whose due / PAD date fell
-- before as_of_date are used.
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
WITH card AS (
    SELECT m.crm_customer_id, TRY_CAST(cs.due_date AS DATE) AS due_date,
           TRY_CAST(cs.min_paid_flag AS BOOLEAN) AS min_paid,
           TRY_CAST(cs.first_payment_after_due_date AS DATE) AS paid_after_due,
           TRY_CAST(cs.cash_advances_amount AS DOUBLE) AS cash_adv
    FROM src.card_statements cs JOIN features._acct_map m ON m.account_id = cs.card_account_id
),
card_f AS (
    SELECT s.case_id, s.as_of_date,
           avg(c.min_paid::INTEGER)            AS card_min_paid_rate_6m,
           avg(CASE WHEN c.min_paid THEN 0                                   -- met by the due date
                    WHEN c.paid_after_due < s.as_of_date THEN date_diff('day', c.due_date, c.paid_after_due)
                    ELSE date_diff('day', c.due_date, s.as_of_date)          -- still unpaid on as_of_date
               END)                            AS card_avg_days_late_6m,
           (sum(c.cash_adv) > 0)::INTEGER      AS card_cash_advance_6m
    FROM {spine_alias} s
    JOIN card c ON c.crm_customer_id = s.crm_customer_id
               AND c.due_date < s.as_of_date AND c.due_date >= s.as_of_date - INTERVAL 183 DAY
    GROUP BY s.case_id, s.as_of_date
),
loan AS (
    SELECT m.crm_customer_id, TRY_CAST(li.due_date AS DATE) AS due_date,
           TRY_CAST(li.pad_attempt_date AS DATE) AS pad_date, li.pad_result,
           TRY_CAST(li.paid_date AS DATE) AS paid_date
    FROM src.loan_instalments li JOIN features._acct_map m ON m.account_id = li.loan_id
),
loan_f AS (
    SELECT s.case_id, s.as_of_date,
           count(*) FILTER (WHERE l.pad_result = 'nsf' AND l.pad_date < s.as_of_date)                 AS pad_nsf_6m,
           count(*) FILTER (WHERE l.paid_date IS NULL OR l.paid_date >= s.as_of_date            -- unpaid as of then
                                  OR l.paid_date > l.due_date + INTERVAL 3 DAY)                    AS loan_late_instalments_6m
    FROM {spine_alias} s
    JOIN loan l ON l.crm_customer_id = s.crm_customer_id
               AND l.due_date < s.as_of_date AND l.due_date >= s.as_of_date - INTERVAL 183 DAY
    GROUP BY s.case_id, s.as_of_date
)
SELECT s.case_id, s.as_of_date,
       card_f.card_min_paid_rate_6m, card_f.card_avg_days_late_6m, card_f.card_cash_advance_6m,
       loan_f.pad_nsf_6m, loan_f.loan_late_instalments_6m
FROM {spine} s
LEFT JOIN card_f USING (case_id, as_of_date)
LEFT JOIN loan_f USING (case_id, as_of_date)
