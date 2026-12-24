SELECT SUBSTR(CAST(a.appointment_date AS VARCHAR), 1, 7) AS month, b.id AS bill_id, b.total_amount AS amount
FROM medical_records_billing b
JOIN medical_records_appointment a ON a.id = b.appointment_id
WHERE b.is_flagged
ORDER BY b.total_amount DESC, b.id
