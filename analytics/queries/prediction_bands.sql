-- Compares predicted approval bands with what actually happened.
SELECT band, COUNT(*) AS claims,
       ROUND(100.0 * SUM(approved_flag) / COUNT(*), 1) AS actual_approval_rate_pct
FROM (
    SELECT CASE WHEN p.approval_probability < 0.2 THEN '0-20%'
                WHEN p.approval_probability < 0.4 THEN '20-40%'
                WHEN p.approval_probability < 0.6 THEN '40-60%'
                WHEN p.approval_probability < 0.8 THEN '60-80%'
                ELSE '80-100%' END AS band,
           CASE WHEN c.approved THEN 1 ELSE 0 END AS approved_flag
    FROM medical_records_claimprediction p
    JOIN medical_records_insuranceclaim c ON c.id = p.claim_id
    WHERE p.source = 'sklearn'
) scored
GROUP BY band
ORDER BY band
