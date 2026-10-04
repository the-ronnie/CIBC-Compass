-- question: How often does our recommendation differ from the incumbent next best action?
-- source: Compass team pattern over Layer 4 output
-- trap: our action codes (A0-A7) and incumbent_nba (call_evening, sms_payment_link, ...) are different vocabularies, so there is no one-to-one agreement rate: return a cross-tab
SELECT action AS our_action, coalesce(incumbent_nba, 'none') AS incumbent_nba, count(*) AS cases
FROM compass.gold.nba_recommendations
GROUP BY 1, 2 ORDER BY 1, 2
