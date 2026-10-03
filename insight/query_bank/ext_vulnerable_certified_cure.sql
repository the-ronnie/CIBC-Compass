-- question: Do agents certified for vulnerable customers achieve a higher 30-day cure rate on hardship cases in the randomised pilot?
-- source: Compass team pattern (agent attribute joined to randomised cases, with a confounding-strata check)
-- trap: only assignment_method = 'random' cases give an unbiased comparison; certified agents get far more vulnerable-customer cases, which cure less, so the overall comparison can reverse inside strata (Simpson's paradox)
SELECT 'all hardship cases' AS stratum, a.vulnerable_customer_certified AS certified_agent,
       round(100.0 * avg(CASE WHEN c.cure_flag AND c.days_to_cure <= 30 THEN 1 ELSE 0 END), 1) AS cure_rate_pct, count(*) AS cases
FROM collections_cases c JOIN agents a ON a.agent_id = c.assigned_agent_id
WHERE c.assignment_method = 'random' AND c.hardship_flag AND c.case_open_date <= DATE '2026-08-29' GROUP BY 1, 2
UNION ALL
SELECT CASE WHEN c.vulnerable_customer_flag THEN 'vulnerable customers only' ELSE 'non-vulnerable customers only' END,
       a.vulnerable_customer_certified,
       round(100.0 * avg(CASE WHEN c.cure_flag AND c.days_to_cure <= 30 THEN 1 ELSE 0 END), 1), count(*)
FROM collections_cases c JOIN agents a ON a.agent_id = c.assigned_agent_id
WHERE c.assignment_method = 'random' AND c.hardship_flag AND c.case_open_date <= DATE '2026-08-29' GROUP BY 1, 2
ORDER BY 1, 2
