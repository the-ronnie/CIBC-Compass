-- question: How many accounts were charged off in the last 12 months and for how much, by product?
-- source: Compass team pattern (card + loan union by charge-off date)
-- trap: window is inclusive of both ends; accounts are written off at 181 days past due
SELECT product, count(*) AS accounts_charged_off, round(sum(chargeoff_amount), 2) AS charged_off_cad
FROM (SELECT 'card' AS product, chargeoff_date, chargeoff_amount FROM card_accounts WHERE chargeoff_flag
      UNION ALL
      SELECT product_type, chargeoff_date, chargeoff_amount FROM loan_accounts WHERE chargeoff_flag) t
WHERE chargeoff_date >= DATE '2025-09-28' AND chargeoff_date <= DATE '2026-09-28'
GROUP BY 1 ORDER BY 1
