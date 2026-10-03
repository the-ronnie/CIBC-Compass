-- question: What was the promise-kept rate for promises due in August 2026?
-- source: organisers' dev reference SQL for BQ-034 (verified against released gold)
-- trap: Exclude open and cancelled promises from the denominator
SELECT round(100.0 * sum(CASE WHEN ptp_status='kept' THEN 1 ELSE 0 END) / sum(CASE WHEN ptp_status IN ('kept','partially_kept','broken') THEN 1 ELSE 0 END), 1) AS promise_kept_rate_pct
FROM promises_to_pay WHERE ptp_due_date BETWEEN DATE '2026-08-01' AND DATE '2026-08-31'
