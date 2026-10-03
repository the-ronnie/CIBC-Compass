-- question: What is the hardship rate of cases opened in 2026, by primary product?
-- source: organisers' dev reference SQL for BQ-032 (verified against released gold)
-- trap: Agent-coded hardship under-records true hardship (~60% recall); notes and transcripts show more
SELECT primary_product, round(100.0 * avg(CASE WHEN hardship_flag THEN 1 ELSE 0 END), 1) AS hardship_rate_pct, count(*) AS cases
FROM collections_cases WHERE case_open_date >= DATE '2026-01-01' GROUP BY 1 ORDER BY 1
