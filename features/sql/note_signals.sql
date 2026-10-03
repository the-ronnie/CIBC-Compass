-- Feature group: note_signals (entity: customer, point-in-time, TEXT) — logic v1
-- Hardship recorded in agent notes, from the L3-06 classifier (features/text/notes.py,
-- TF-IDF + logistic regression, measured on the 500 human labels). A note counts
-- once its final text existed (recorded_at = last edit, else creation) before as_of_date.
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
WITH n AS (
    SELECT crm_customer_id, recorded_at,
           CASE hardship_level WHEN 'clear' THEN 2 WHEN 'possible' THEN 1 ELSE 0 END AS hardship_rank
    FROM features.note_signals
)
SELECT
    s.case_id,
    s.as_of_date,
    count(n.recorded_at)                                                   AS notes_90d,
    max(n.hardship_rank)                                                   AS note_hardship_rank_90d,
    count(*) FILTER (WHERE n.hardship_rank > 0)                            AS notes_with_hardship_90d
FROM {spine_alias} s
LEFT JOIN n
       ON n.crm_customer_id = s.crm_customer_id
      AND n.recorded_at < s.as_of_date
      AND n.recorded_at >= s.as_of_date - INTERVAL 90 DAY
GROUP BY s.case_id, s.as_of_date
