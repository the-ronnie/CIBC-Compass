-- question: Why did outbound call volume drop on specific days? Show daily outbound call attempts around those dates.
-- source: Compass team pattern (daily volume + ops_events incident lookup)
-- trap: a drop can be an operational incident (see ops_events and incident reports), not customer behaviour; channel renamed channel_v2 on 26-Sep
SELECT CAST(contact_ts_local AS DATE) AS day, count(*) AS outbound_call_attempts,
       sum(CASE WHEN rpc_flag THEN 1 ELSE 0 END) AS rpc
FROM contact_history
WHERE coalesce(channel_v2, channel) = 'call' AND direction = 'outbound'
  AND contact_ts_local >= TIMESTAMP '2026-09-15' AND contact_ts_local < TIMESTAMP '2026-09-29'
GROUP BY 1 ORDER BY 1
