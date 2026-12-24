"""Export claims from the Django database as training data for the Spark job."""
import csv
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "rcm_project.settings")
django.setup()

from medical_records.models import InsuranceClaim  # noqa: E402

with open("insurance_claims.csv", mode="w", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerow(["claim_amount", "patient_age", "has_pre_auth", "hospital_type", "approved", "provider"])
    count = 0
    for claim in InsuranceClaim.objects.select_related("patient").order_by("id"):
        writer.writerow([float(claim.claim_amount), claim.patient.age, int(claim.has_pre_auth),
                         claim.hospital_type, int(claim.approved), claim.provider])
        count += 1
print(f"Exported {count} claims.")
