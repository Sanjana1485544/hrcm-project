import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Link visit, bill, claim and payment. The links may be empty, so records from before still load."""

    dependencies = [("medical_records", "0003_prediction_event_id")]

    operations = [
        migrations.AddField("billing", "appointment", models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.RESTRICT, related_name="bills",
            to="medical_records.appointment")),
        migrations.AddField("insuranceclaim", "bill", models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.RESTRICT, related_name="claims",
            to="medical_records.billing")),
        migrations.AddField("payment", "bill", models.ForeignKey(
            null=True, on_delete=django.db.models.deletion.RESTRICT, related_name="payments",
            to="medical_records.billing")),
        migrations.AddField("payment", "payer", models.CharField(
            choices=[("Insurer", "Insurer"), ("Patient", "Patient")], default="Patient", max_length=10)),
        migrations.AlterField("billing", "amount_paid", models.DecimalField(
            decimal_places=2, default=0, max_digits=10)),
        migrations.AddConstraint("billing", models.CheckConstraint(
            condition=models.Q(("amount_paid__gte", 0), ("amount_paid__lte", models.F("total_amount"))),
            name="bill_is_never_overpaid")),
        migrations.AddConstraint("payment", models.CheckConstraint(
            condition=models.Q(("amount__gt", 0)), name="payment_is_positive")),
    ]
