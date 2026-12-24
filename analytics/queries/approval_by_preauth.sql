SELECT hospital_type,
       ROUND(100.0 * SUM(CASE WHEN has_pre_auth AND approved THEN 1 ELSE 0 END)
             / NULLIF(SUM(CASE WHEN has_pre_auth THEN 1 ELSE 0 END), 0), 1) AS with_pre_auth_pct,
       ROUND(100.0 * SUM(CASE WHEN NOT has_pre_auth AND approved THEN 1 ELSE 0 END)
             / NULLIF(SUM(CASE WHEN has_pre_auth THEN 0 ELSE 1 END), 0), 1) AS without_pre_auth_pct
FROM medical_records_insuranceclaim
GROUP BY hospital_type
ORDER BY hospital_type
