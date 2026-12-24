SELECT provider AS insurer,
       COUNT(*) AS claims,
       ROUND(100.0 * SUM(CASE WHEN approved THEN 1 ELSE 0 END) / COUNT(*), 1) AS approval_rate_pct
FROM medical_records_insuranceclaim
GROUP BY provider
ORDER BY approval_rate_pct DESC
