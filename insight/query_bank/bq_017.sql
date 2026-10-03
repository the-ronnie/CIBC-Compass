-- question: Of accounts that were 1-30 days past due at the end of March 2026, what share had rolled to a worse bucket by the end of June 2026, by product?
-- source: organisers' dev reference SQL for BQ-017 (verified against released gold)
-- trap: month_end_date comes in several formats; dpd_bucket is inconsistent in ~4% of rows and dpd is missing in ~8%
WITH s AS (SELECT account_id, product_type, coalesce(try_strptime(month_end_date, '%Y-%m-%d'), try_strptime(month_end_date, '%d/%m/%Y'),
 try_strptime(month_end_date, '%Y%m%d'))::DATE AS me, dpd FROM account_monthly_snapshot WHERE dpd IS NOT NULL)
SELECT a.product_type, round(100.0 * avg(CASE WHEN b.dpd > 30 THEN 1 ELSE 0 END), 1) AS roll_rate_pct, count(*) AS accounts
FROM s a JOIN s b ON a.account_id = b.account_id AND b.me = DATE '2026-06-30'
WHERE a.me = DATE '2026-03-31' AND a.dpd BETWEEN 1 AND 30 GROUP BY 1 ORDER BY 1
