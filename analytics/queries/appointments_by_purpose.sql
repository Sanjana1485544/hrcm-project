SELECT purpose,
       SUM(CASE WHEN status = 'Completed' THEN 1 ELSE 0 END) AS completed,
       SUM(CASE WHEN status = 'Scheduled' THEN 1 ELSE 0 END) AS scheduled,
       SUM(CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled
FROM medical_records_appointment
GROUP BY purpose
ORDER BY COUNT(*) DESC
