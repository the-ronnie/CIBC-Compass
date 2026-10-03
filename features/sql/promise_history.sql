-- Feature group: promise_history (entity: customer, point-in-time) — logic v1
-- Promises the customer made before as_of_date. A promise only counts as kept
-- or broken once its status was recorded (status_ts) before as_of_date.
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
WITH p AS (
    SELECT
        crm_customer_id,
        TRY_CAST(ptp_created_ts AS TIMESTAMP)   AS created_ts,
        TRY_CAST(status_ts AS TIMESTAMP)        AS status_ts,
        ptp_status,
        TRY_CAST(ptp_to_overdue_ratio AS DOUBLE) AS ptp_to_overdue_ratio
    FROM src.promises_to_pay
)
SELECT
    s.case_id,
    s.as_of_date,
    count(p.created_ts) FILTER (WHERE p.created_ts >= s.as_of_date - INTERVAL 365 DAY)            AS ptp_made_12m,
    count(*) FILTER (WHERE p.ptp_status = 'kept' AND p.status_ts < s.as_of_date
                     AND p.status_ts >= s.as_of_date - INTERVAL 365 DAY)                           AS ptp_kept_12m,
    count(*) FILTER (WHERE p.ptp_status IN ('broken', 'partially_kept') AND p.status_ts < s.as_of_date
                     AND p.status_ts >= s.as_of_date - INTERVAL 365 DAY)                           AS ptp_broken_12m,
    count(*) FILTER (WHERE p.ptp_status IN ('broken', 'partially_kept') AND p.status_ts < s.as_of_date
                     AND p.status_ts >= s.as_of_date - INTERVAL 90 DAY)                            AS ptp_broken_90d,
    avg(p.ptp_to_overdue_ratio) FILTER (WHERE p.created_ts >= s.as_of_date - INTERVAL 365 DAY)    AS ptp_to_overdue_ratio_avg_12m,
    date_diff('day', max(p.status_ts) FILTER (WHERE p.ptp_status IN ('broken', 'partially_kept')
                                              AND p.status_ts < s.as_of_date), s.as_of_date)       AS days_since_last_broken_ptp
FROM {spine_alias} s
LEFT JOIN p
       ON p.crm_customer_id = s.crm_customer_id
      AND p.created_ts < s.as_of_date
GROUP BY s.case_id, s.as_of_date
