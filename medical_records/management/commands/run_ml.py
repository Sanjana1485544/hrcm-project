import pandas as pd
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from medical_records.models import Billing, ClaimPrediction, InsuranceClaim
from ml.billing_anomaly import flag_bills
from ml.claims_model import evaluate, out_of_fold_probabilities


class Command(BaseCommand):
    help = "Score claims for approval and flag unusual bills, storing results in the database."

    def add_arguments(self, parser):
        parser.add_argument("--if-needed", action="store_true", help="Do nothing when every claim is already scored")

    def handle(self, *args, **options):
        if options["if_needed"]:
            unscored = InsuranceClaim.objects.exclude(predictions__source="sklearn")
            if InsuranceClaim.objects.exists() and not unscored.exists():
                self.stdout.write("Every claim is already scored.")
                return
        claims = pd.DataFrame(list(InsuranceClaim.objects.order_by("id").values(
            "id", "claim_amount", "patient__age", "has_pre_auth", "hospital_type", "provider", "approved"
        ))).rename(columns={"patient__age": "patient_age"})
        bills = pd.DataFrame(list(Billing.objects.annotate(claimed=Sum("claims__claim_amount")).order_by("id").values(
            "id", "total_amount", "claimed")))
        if claims.empty or bills.empty:
            raise CommandError("No claims or bills found. Run `python manage.py seed_data` first.")

        metrics = evaluate(claims)
        probabilities = out_of_fold_probabilities(claims)
        scores, flags = flag_bills(bills)
        now = timezone.now()
        with transaction.atomic():
            ClaimPrediction.objects.filter(source="sklearn").delete()
            ClaimPrediction.objects.bulk_create([
                ClaimPrediction(claim_id=int(i), source="sklearn", approval_probability=float(p),
                                predicted_approved=bool(p >= 0.5), scored_at=now)
                for i, p in zip(claims["id"], probabilities)
            ], batch_size=500)
            Billing.objects.bulk_update([
                Billing(id=int(i), anomaly_score=float(s), is_flagged=bool(f))
                for i, s, f in zip(bills["id"], scores, flags)
            ], ["anomaly_score", "is_flagged"], batch_size=500)

        for name, result in metrics["models"].items():
            self.stdout.write(f"{name}: ROC AUC {result['roc_auc']:.3f}, accuracy {result['accuracy']:.3f}")
        self.stdout.write(self.style.SUCCESS(
            f"Scored {len(claims)} claims; flagged {int(flags.sum())} of {len(bills)} bills."))
