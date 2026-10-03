-- Feature group: call_signals (entity: customer, point-in-time, TEXT) — logic v1
-- Signals extracted from call transcripts (L3-05: rules on every call, LLM where
-- the rules were unsure) — features.text_signals_calls, final extractor only.
-- A call counts once it has ended (recorded_at = call_end_ts) before as_of_date.
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
WITH c AS (
    SELECT crm_customer_id, recorded_at, hardship_level, dispute_flag, ptp_intent_strength, sentiment,
           CASE hardship_level WHEN 'clear' THEN 2 WHEN 'possible' THEN 1 ELSE 0 END AS hardship_rank
    FROM features.text_signals_calls
    WHERE is_final
)
SELECT
    s.case_id,
    s.as_of_date,
    count(c.recorded_at)                                                          AS calls_transcribed_12m,
    max(c.hardship_rank) FILTER (WHERE c.recorded_at >= s.as_of_date - INTERVAL 90 DAY) AS call_hardship_rank_90d,
    count(*) FILTER (WHERE c.dispute_flag AND c.recorded_at >= s.as_of_date - INTERVAL 90 DAY) AS call_disputes_90d,
    arg_max(c.ptp_intent_strength, c.recorded_at)                                 AS last_call_ptp_intent,
    (arg_max(c.sentiment, c.recorded_at) IN ('hostile', 'frustrated', 'distressed'))::INTEGER AS last_call_negative
FROM {spine_alias} s
LEFT JOIN c
       ON c.crm_customer_id = s.crm_customer_id
      AND c.recorded_at < s.as_of_date
      AND c.recorded_at >= s.as_of_date - INTERVAL 365 DAY
GROUP BY s.case_id, s.as_of_date
