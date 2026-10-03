-- question: What share of active card accounts are 1 or more days past due today, by card product?
-- source: organisers' dev reference SQL for BQ-012 (verified against released gold)
-- trap: dpd is missing for ~8% of accounts; cycles_delinquent counts cycles, not days
SELECT product_code, round(100.0 * avg(CASE WHEN dpd >= 1 THEN 1 ELSE 0 END), 2) AS delinquency_rate_pct, count(*) AS accounts
FROM card_accounts WHERE snapshot_date = DATE '2026-09-28' AND account_status IN ('active','blocked') AND dpd IS NOT NULL GROUP BY 1 ORDER BY 1
