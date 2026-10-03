-- Feature group: case_entry (entity: case) — logic v1
-- What the bank knew about the case on the day it opened. Only entry-time
-- columns: every other collections_cases column (current_dpd, strategy_code,
-- treatment_path, outcome...) is written after the decision and would leak.
-- {spine}: case_id, crm_customer_id, as_of_date
SELECT
    s.case_id,
    s.as_of_date,
    c.primary_product                                         AS primary_product,
    TRY_CAST(c.accounts_in_case_count AS INTEGER)             AS accounts_in_case_count,
    TRY_CAST(c.entry_overdue AS DOUBLE)                       AS entry_overdue,
    c.case_open_reason                                        AS case_open_reason,
    TRY_CAST(c.prior_cases_12m AS INTEGER)                    AS prior_cases_12m,
    (c.case_open_reason = 'returned_pad')::INTEGER            AS returned_pad_flag
FROM {spine} s
JOIN src.collections_cases c USING (case_id)
