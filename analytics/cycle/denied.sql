-- The eight largest denied claims of each month, which include the eight largest of the year.
SELECT month, bill_id, claim_id, insurer, amount, owed, age, pre_auth, hospital
FROM (
    SELECT SUBSTR(CAST(a.appointment_date AS VARCHAR), 1, 7) AS month, b.id AS bill_id, c.id AS claim_id,
           c.provider AS insurer, c.claim_amount AS amount, b.total_amount - b.amount_paid AS owed, p.age,
           c.has_pre_auth AS pre_auth, c.hospital_type AS hospital,
           ROW_NUMBER() OVER (PARTITION BY SUBSTR(CAST(a.appointment_date AS VARCHAR), 1, 7)
                              ORDER BY c.claim_amount DESC, c.id) AS place
    FROM medical_records_insuranceclaim c
    JOIN medical_records_billing b ON b.id = c.bill_id
    JOIN medical_records_appointment a ON a.id = b.appointment_id
    JOIN medical_records_patient p ON p.id = c.patient_id
    WHERE NOT c.approved
) ranked
WHERE place <= 8
ORDER BY amount DESC, claim_id
