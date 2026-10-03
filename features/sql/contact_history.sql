-- Feature group: contact_history (entity: customer, point-in-time) — logic v1
-- Contact attempts and outcomes before as_of_date. Reads the staged copy
-- features._stg_contacts (same columns as src.contact_history, typed once by
-- features/materialise.py so the 1.7 GB CSV is scanned a single time).
-- REL-0926: channel was renamed to channel_v2 — staged as COALESCE(channel_v2, channel).
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
SELECT
    s.case_id,
    s.as_of_date,
    count(*) FILTER (WHERE h.direction = 'outbound' AND h.contact_ts >= s.as_of_date - INTERVAL 90 DAY)  AS attempts_90d,
    count(*) FILTER (WHERE h.rpc AND h.contact_ts >= s.as_of_date - INTERVAL 90 DAY)                     AS rpc_90d,
    avg(h.rpc::INTEGER) FILTER (WHERE h.channel = 'call' AND h.direction = 'outbound'
                                AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY)                    AS call_rpc_rate_12m,
    count(*) FILTER (WHERE h.direction = 'inbound' AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY)  AS inbound_contacts_12m,
    count(*) FILTER (WHERE h.hardship_mentioned AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY)     AS hardship_mentions_12m,
    count(*) FILTER (WHERE h.dispute_raised AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY)         AS disputes_raised_12m,
    count(*) FILTER (WHERE h.complaint_raised AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY)       AS complaints_12m,
    avg(h.link_clicked::INTEGER) FILTER (WHERE h.channel IN ('sms', 'email', 'push')
                                         AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY)           AS digital_click_rate_12m,
    count(*) FILTER (WHERE h.payment_taken AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY)          AS payments_on_contact_12m,
    date_diff('day', max(h.contact_ts) FILTER (WHERE h.rpc), s.as_of_date)                               AS days_since_last_rpc
FROM {spine_alias} s
LEFT JOIN features._stg_contacts h
       ON h.crm_customer_id = s.crm_customer_id
      AND h.contact_ts < s.as_of_date
      AND h.contact_ts >= s.as_of_date - INTERVAL 365 DAY
GROUP BY s.case_id, s.as_of_date
