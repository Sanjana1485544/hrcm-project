SELECT id AS bill_id, bill_date, total_amount, amount_paid,
       ROUND(total_amount - amount_paid, 2) AS outstanding
FROM medical_records_billing
WHERE is_flagged
ORDER BY total_amount DESC
LIMIT 15
