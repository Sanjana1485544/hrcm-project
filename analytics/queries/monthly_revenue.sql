SELECT SUBSTR(CAST(bill_date AS VARCHAR), 1, 7) AS bill_month,
       ROUND(SUM(total_amount), 0) AS billed,
       ROUND(SUM(amount_paid), 0) AS collected
FROM medical_records_billing
GROUP BY SUBSTR(CAST(bill_date AS VARCHAR), 1, 7)
ORDER BY bill_month
