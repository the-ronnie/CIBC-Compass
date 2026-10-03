-- question: What was the broken-promise rate by agent site for promises due in July-September 2026?
-- source: organisers' dev reference SQL for BQ-007 (verified against released gold)
-- trap: none
SELECT coalesce(a.site, 'self_serve') AS site, round(100.0 * avg(CASE WHEN p.ptp_status='broken' THEN 1 ELSE 0 END), 1) AS broken_rate_pct, count(*) AS promises
FROM promises_to_pay p LEFT JOIN agents a ON a.agent_id = p.agent_id
WHERE p.ptp_due_date BETWEEN DATE '2026-07-01' AND DATE '2026-09-28' AND p.ptp_status IN ('kept','partially_kept','broken') GROUP BY 1 ORDER BY 1
