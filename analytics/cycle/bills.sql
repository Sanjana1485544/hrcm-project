SELECT SUBSTR(CAST(a.appointment_date AS VARCHAR), 1, 7) AS month,
       CASE WHEN c.bill_id IS NULL THEN 'No claim' WHEN c.approved = 1 THEN 'Approved' ELSE 'Denied' END AS outcome,
       COUNT(*) AS bills, SUM(b.total_amount) AS billed, SUM(b.amount_paid) AS collected,
       SUM(COALESCE(c.claimed, 0)) AS claimed, SUM(COALESCE(p.insurer_paid, 0)) AS insurer_paid,
       SUM(CASE WHEN b.amount_paid >= b.total_amount THEN 1 ELSE 0 END) AS paid_in_full,
       SUM(CASE WHEN b.amount_paid = 0 THEN 1 ELSE 0 END) AS unpaid
FROM medical_records_billing b
JOIN medical_records_appointment a ON a.id = b.appointment_id
LEFT JOIN (SELECT bill_id, SUM(claim_amount) AS claimed, MAX(CASE WHEN approved THEN 1 ELSE 0 END) AS approved
           FROM medical_records_insuranceclaim GROUP BY bill_id) c ON c.bill_id = b.id
LEFT JOIN (SELECT bill_id, SUM(amount) AS insurer_paid
           FROM medical_records_payment WHERE payer = 'Insurer' GROUP BY bill_id) p ON p.bill_id = b.id
GROUP BY 1, 2
ORDER BY 1, 2
