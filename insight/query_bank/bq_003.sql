-- question: How do broken-promise rates change with the number of previously broken promises?
-- source: organisers' dev reference SQL for BQ-003 (verified against released gold)
-- trap: none
SELECT least(prior_broken_ptp_count, 3) AS prior_broken, round(100.0 * avg(CASE WHEN ptp_status='broken' THEN 1 ELSE 0 END), 1) AS broken_rate_pct, count(*) AS promises
FROM promises_to_pay WHERE ptp_status IN ('kept','partially_kept','broken') GROUP BY 1 ORDER BY 1
