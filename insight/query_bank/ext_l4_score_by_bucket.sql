-- question: What is our model's average predicted 30-day cure probability by current bucket for open cases?
-- source: Compass team pattern (compass.gold.compass_model_scores joined to collections_cases)
-- trap: model_scores is the incumbent's table; compass.gold.compass_model_scores.score is OUR calibrated probability
SELECT c.current_bucket, round(avg(m.score), 4) AS avg_p_cure_30d, count(*) AS cases
FROM compass.gold.compass_model_scores m JOIN collections_cases c ON c.case_id = m.case_id
WHERE c.outcome IS NULL GROUP BY 1 ORDER BY 1
