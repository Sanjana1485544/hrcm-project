-- Where unpaid money sits. Only possible because each claim is linked to its bill.
SELECT CASE WHEN c.approved THEN 'Approved' ELSE 'Denied' END AS claim_outcome,
       ROUND(SUM(b.total_amount), 0) AS billed,
       ROUND(SUM(b.total_amount - b.amount_paid), 0) AS still_owed
FROM medical_records_billing b
JOIN medical_records_insuranceclaim c ON c.bill_id = b.id
GROUP BY CASE WHEN c.approved THEN 'Approved' ELSE 'Denied' END
ORDER BY claim_outcome
