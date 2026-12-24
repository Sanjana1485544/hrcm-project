SELECT b.bill_id, b.payer, b.amount, b.payment_date
FROM medical_records_payment b
{where}
ORDER BY b.bill_id, b.payment_date, b.id
