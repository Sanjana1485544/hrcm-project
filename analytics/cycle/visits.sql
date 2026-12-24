-- Visits by the month they happened. Later queries use the same month, so one month's visits,
-- bills, claims and payments all describe the same patients' care.
SELECT SUBSTR(CAST(appointment_date AS VARCHAR), 1, 7) AS month, purpose, status, COUNT(*) AS visits
FROM medical_records_appointment
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3
