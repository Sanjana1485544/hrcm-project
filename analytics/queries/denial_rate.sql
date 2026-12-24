SELECT ROUND(100.0 * SUM(CASE WHEN approved THEN 0 ELSE 1 END) / NULLIF(COUNT(*), 0), 1) AS denial_rate_pct
FROM medical_records_insuranceclaim
