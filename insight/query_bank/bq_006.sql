-- question: How many late-fee disputes were raised between 15 and 22 September 2026, compared with the 8 days before?
-- source: organisers' dev reference SQL for BQ-006 (verified against released gold)
-- trap: Spike follows INC-0914 (app outage, late fees charged in error)
SELECT CASE WHEN contact_ts_local >= TIMESTAMP '2026-09-15' THEN '15-22 Sep' ELSE '7-14 Sep' END AS period, count(*) AS disputes
FROM contact_history WHERE dispute_raised_flag AND contact_ts_local >= TIMESTAMP '2026-09-07' AND contact_ts_local < TIMESTAMP '2026-09-23' GROUP BY 1 ORDER BY 1
