-- One row per claim, with its bill and visit. A bill without a claim gives one row.
SELECT b.id AS bill_id, b.bill_date, b.total_amount AS billed, b.amount_paid AS paid, b.is_flagged AS unusual,
       CAST(a.appointment_date AS VARCHAR) AS visit_date, a.purpose, a.doctor_name AS doctor,
       pt.age, pt.gender,
       c.id AS claim_id, c.claim_date, c.claim_amount AS claimed, c.provider AS insurer, c.has_pre_auth AS pre_auth,
       c.hospital_type AS hospital, c.approved,
       (SELECT MAX(p.approval_probability) FROM medical_records_claimprediction p
        WHERE p.claim_id = c.id AND p.source = 'sklearn') AS approval_probability
FROM medical_records_billing b
JOIN medical_records_patient pt ON pt.id = b.patient_id
LEFT JOIN medical_records_appointment a ON a.id = b.appointment_id
LEFT JOIN medical_records_insuranceclaim c ON c.bill_id = b.id
{where}
ORDER BY b.id, c.id
