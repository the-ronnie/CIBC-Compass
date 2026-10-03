-- question: What was the right-party contact rate on outbound calls in September 2026, by local hour of day?
-- source: organisers' dev reference SQL for BQ-011 (verified against released gold)
-- trap: From 26-Sep the channel column moved to channel_v2; filtering on channel alone drops most late-September rows
SELECT contact_hour_local, round(100.0 * avg(CASE WHEN rpc_flag THEN 1 ELSE 0 END), 1) AS rpc_rate_pct, count(*) AS attempts
FROM contact_history WHERE coalesce(channel_v2, channel)='call' AND direction='outbound' AND contact_ts_local >= TIMESTAMP '2026-09-01' AND contact_ts_local < TIMESTAMP '2026-09-28'
GROUP BY 1 ORDER BY 1
