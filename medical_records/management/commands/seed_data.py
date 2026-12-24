from decimal import Decimal

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, transaction

from medical_records.synthetic import MODEL_ORDER, generate

MONEY = {"claim_amount", "total_amount", "amount_paid", "amount"}


class Command(BaseCommand):
    help = "Load deterministic synthetic data (invented people and insurers)."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--if-empty", action="store_true", help="Do nothing when patients already exist")
        parser.add_argument("--if-outdated", action="store_true",
                            help="Also replace synthetic records from before bills, claims and payments were linked")
        parser.add_argument("--replace", action="store_true", help="Delete existing records first")

    @staticmethod
    def from_before_links(models):
        """True only for the untouched seed data: nothing linked, no extra rows, no assigned patients."""
        rows = {name: models[name].objects.count() for name in ("Patient", "InsuranceClaim", "Billing", "Payment")}
        return (rows == {"Patient": 1200, "InsuranceClaim": 1500, "Billing": 1500, "Payment": 1500}
                and not models["Payment"].objects.filter(bill__isnull=False).exists()
                and not apps.get_model("access", "CareAssignment").objects.exists())

    def handle(self, *args, **options):
        models = {name: apps.get_model("medical_records", name) for name in MODEL_ORDER}
        if any(model.objects.exists() for model in models.values()):
            if options["if_outdated"] and self.from_before_links(models):
                self.stdout.write("Replacing the old, unlinked synthetic records.")
                options["replace"] = True
            elif options["if_empty"] or options["if_outdated"]:
                self.stdout.write("Records already exist; nothing to seed.")
                return
            if not options["replace"]:
                raise CommandError("Records already exist. Use --replace to delete them and reseed.")

        data, _ = generate(seed=options["seed"])
        with transaction.atomic():
            apps.get_model("medical_records", "ClaimPrediction").objects.all().delete()
            for name in reversed(MODEL_ORDER):
                models[name].objects.all().delete()
            for name in MODEL_ORDER:
                rows = [
                    models[name](**{k: Decimal(str(v)) if k in MONEY else v for k, v in row.items()})
                    for row in data[name]
                ]
                models[name].objects.bulk_create(rows, batch_size=500)
                self.stdout.write(f"{name}: {len(rows)}")
            # Rows carry explicit ids, so move PostgreSQL sequences past them.
            with connection.cursor() as cursor:
                for sql in connection.ops.sequence_reset_sql(no_style(), list(models.values())):
                    cursor.execute(sql)
        self.stdout.write(self.style.SUCCESS("Synthetic data loaded."))
