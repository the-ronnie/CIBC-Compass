-- question: What share of outbound calls in September 2026 were outside permitted calling hours, by customer province?
-- source: organisers' dev reference SQL for BQ-010 (verified against released gold)
-- trap: Out-of-hours calls concentrate in NL and SK (dialer scheduled on head-office time)
SELECT c.province_code, round(100.0 * avg(CASE WHEN NOT h.within_permitted_hours_flag THEN 1 ELSE 0 END), 2) AS out_of_hours_pct, count(*) AS calls
FROM contact_history h JOIN collections_cases c ON c.case_id = h.case_id
WHERE coalesce(channel_v2, channel)='call' AND h.direction='outbound' AND h.contact_ts_local >= TIMESTAMP '2026-09-01' GROUP BY 1 ORDER BY 1
