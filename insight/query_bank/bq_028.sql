-- question: Among randomised cases, compare the promise-kept rate of the champion strategy with challenger_A and challenger_B.
-- source: organisers' dev reference SQL for BQ-028 (verified against released gold)
-- trap: Only randomised cases give an unbiased comparison; rule-based assignment is confounded
SELECT c.test_cell, round(100.0 * avg(CASE WHEN p.ptp_status='kept' THEN 1 ELSE 0 END), 1) AS kept_pct, count(*) AS promises
FROM promises_to_pay p JOIN collections_cases c ON c.case_id = p.case_id
WHERE c.assignment_method = 'random' AND c.test_cell IN ('champion','challenger_A','challenger_B') AND p.ptp_status IN ('kept','partially_kept','broken')
GROUP BY 1 ORDER BY 1
