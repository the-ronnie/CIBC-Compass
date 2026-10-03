-- question: How many collections cases are open today, by current bucket?
-- source: organisers' dev reference SQL for BQ-035 (verified against released gold)
-- trap: ~4% of rows have a bucket that does not match current_dpd; a strong answer recomputes the bucket from current_dpd
SELECT current_bucket, count(*) AS open_cases FROM collections_cases WHERE outcome IS NULL GROUP BY 1 ORDER BY 1
