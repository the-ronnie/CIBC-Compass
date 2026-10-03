-- question: What is the average days past due of open cases by queue?
-- source: organisers' dev reference SQL for BQ-004 (verified against released gold)
-- trap: none
SELECT queue, round(avg(current_dpd), 1) AS avg_dpd, count(*) AS open_cases FROM collections_cases WHERE outcome IS NULL GROUP BY 1 ORDER BY 1
