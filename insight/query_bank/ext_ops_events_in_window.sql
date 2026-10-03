-- question: Which incidents or outages overlapped a date range, and what did they affect?
-- source: Compass team pattern
-- trap: overlapping ops_events incidents explain spikes and drops; ops_events times are Eastern Time
SELECT event_id, event_type, system, start_ts, end_ts, severity, description, affected_tables, reference_doc_id
FROM ops_events
WHERE start_ts < TIMESTAMP '2026-09-25' AND end_ts >= TIMESTAMP '2026-09-23'
ORDER BY start_ts
