SELECT ROUND(100.0 * SUM(amount_paid) / NULLIF(SUM(total_amount), 0), 1) AS collection_rate_pct
FROM medical_records_billing
