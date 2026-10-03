-- Feature group: bureau (entity: customer, point-in-time) — logic v2
-- v2: one record per pull date (most adverse across linked CIFs) — deterministic; parity check caught a tie.
-- Semi-annual bureau pulls (April / October). The bureau is keyed by the core
-- banking CIF; features._cif_map links CIF -> CRM through the deposit accounts
-- that receive salary credits (replaced by gold.identity_links once published).
-- Only pulls dated before as_of_date.
-- {spine}: case_id, crm_customer_id, as_of_date
-- {spine_alias}: same, one row per case per CRM ID of the same person (golden_id, L1-06)
WITH b AS (
    SELECT m.crm_customer_id, TRY_CAST(h.pull_date AS DATE) AS pull_date,
           TRY_CAST(h.risk_score AS INTEGER)              AS risk_score,
           TRY_CAST(h.inquiries_hard_6m AS INTEGER)       AS inquiries,
           TRY_CAST(h.delinquent_trades_count AS INTEGER) AS delinquent_trades,
           TRY_CAST(h.revolving_utilisation AS DOUBLE)    AS utilisation
    FROM src.bureau_history h JOIN features._cif_map m ON m.cif = h.bank_subject_ref
    WHERE h.hit_status = 'hit'
),
per_pull AS (
    -- One record per pull date: a person can have several linked CIFs pulled on the same
    -- day; take the most adverse values so the result never depends on row order.
    SELECT s.case_id, s.as_of_date, b.pull_date,
           min(b.risk_score) AS risk_score, max(b.inquiries) AS inquiries,
           max(b.delinquent_trades) AS delinquent_trades, max(b.utilisation) AS utilisation
    FROM {spine_alias} s
    JOIN b ON b.crm_customer_id = s.crm_customer_id AND b.pull_date < s.as_of_date
    GROUP BY s.case_id, s.as_of_date, b.pull_date
),
ranked AS (
    SELECT *, row_number() OVER (PARTITION BY case_id, as_of_date ORDER BY pull_date DESC) AS rn
    FROM per_pull
)
SELECT s.case_id, s.as_of_date,
       max(r.risk_score) FILTER (WHERE r.rn = 1)                                              AS bureau_score,
       max(r.risk_score) FILTER (WHERE r.rn = 1) - max(r.risk_score) FILTER (WHERE r.rn = 2)  AS bureau_score_change,
       max(r.inquiries) FILTER (WHERE r.rn = 1)                                               AS bureau_inquiries_6m,
       max(r.delinquent_trades) FILTER (WHERE r.rn = 1)                                       AS bureau_delinquent_trades,
       max(r.utilisation) FILTER (WHERE r.rn = 1)                                             AS bureau_revolving_utilisation
FROM {spine} s
LEFT JOIN ranked r USING (case_id, as_of_date)
GROUP BY s.case_id, s.as_of_date
