SELECT SUBSTR(CAST(a.appointment_date AS VARCHAR), 1, 7) AS month, c.provider AS insurer,
       c.has_pre_auth AS pre_auth, c.approved, COUNT(*) AS claims, SUM(c.claim_amount) AS amount
FROM medical_records_insuranceclaim c
JOIN medical_records_billing b ON b.id = c.bill_id
JOIN medical_records_appointment a ON a.id = b.appointment_id
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4
