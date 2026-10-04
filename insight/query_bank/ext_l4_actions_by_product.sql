-- question: How many open cases does our model recommend each action for, by primary product?
-- source: Compass team pattern over Layer 4 output (compass.gold.nba_recommendations)
-- trap: Layer 4 tables live in the compass catalog; action codes are A0-A7 (A0 = wait, A4 = hardship programme)
SELECT action, action_name, primary_product, count(*) AS recommendations, round(sum(value_cad), 2) AS expected_value_cad
FROM compass.gold.nba_recommendations
GROUP BY 1, 2, 3 ORDER BY 1, 3
