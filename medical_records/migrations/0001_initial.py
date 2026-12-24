import django.db.models.deletion
from django.db import migrations, models


def pk():
    return models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")


def patient_fk():
    return models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="medical_records.patient")


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="MedicalProvider",
            fields=[
                ("id", pk()),
                ("name", models.CharField(max_length=255)),
                ("specialization", models.CharField(max_length=255)),
            ],
        ),
        migrations.CreateModel(
            name="Patient",
            fields=[
                ("id", pk()),
                ("name", models.CharField(max_length=255)),
                ("age", models.PositiveIntegerField()),
                ("gender", models.CharField(choices=[("Male", "Male"), ("Female", "Female")], max_length=6)),
                ("address", models.TextField()),
                ("pin_code", models.CharField(blank=True, max_length=10, null=True)),
                ("phone_number", models.CharField(max_length=15, null=True, unique=True)),
                ("email", models.EmailField(max_length=254, unique=True)),
            ],
        ),
        migrations.CreateModel(
            name="Appointment",
            fields=[
                ("id", pk()),
                ("appointment_date", models.DateTimeField()),
                ("doctor_name", models.CharField(max_length=255)),
                ("reason", models.TextField()),
                ("purpose", models.CharField(
                    choices=[("Checkup", "Checkup"), ("Surgery", "Surgery"),
                             ("Consultation", "Consultation"), ("Follow-up", "Follow-up")],
                    default="Checkup", max_length=100)),
                ("status", models.CharField(
                    choices=[("Scheduled", "Scheduled"), ("Completed", "Completed"), ("Cancelled", "Cancelled")],
                    default="Scheduled", max_length=50)),
                ("patient", patient_fk()),
            ],
        ),
        migrations.CreateModel(
            name="MedicalHistory",
            fields=[
                ("id", pk()),
                ("diagnosis", models.TextField()),
                ("treatment", models.TextField()),
                ("date", models.DateField()),
                ("patient", patient_fk()),
                ("provider", models.ForeignKey(
                    null=True, on_delete=django.db.models.deletion.SET_NULL, to="medical_records.medicalprovider")),
            ],
        ),
        migrations.CreateModel(
            name="InsuranceClaim",
            fields=[
                ("id", pk()),
                ("provider", models.CharField(max_length=255)),
                ("policy_number", models.CharField(max_length=20)),
                ("claim_amount", models.DecimalField(decimal_places=2, max_digits=10)),
                ("claim_date", models.DateField(blank=True, null=True)),
                ("has_pre_auth", models.BooleanField(default=False)),
                ("hospital_type", models.CharField(
                    choices=[("Government", "Government"), ("Private", "Private"), ("Trust", "Trust")],
                    default="Private", max_length=20)),
                ("approved", models.BooleanField(default=False)),
                ("patient", patient_fk()),
            ],
        ),
        migrations.CreateModel(
            name="ClaimPrediction",
            fields=[
                ("id", pk()),
                ("source", models.CharField(max_length=20)),
                ("approval_probability", models.FloatField()),
                ("predicted_approved", models.BooleanField()),
                ("scored_at", models.DateTimeField()),
                ("claim", models.ForeignKey(
                    db_constraint=False, on_delete=django.db.models.deletion.CASCADE,
                    related_name="predictions", to="medical_records.insuranceclaim")),
            ],
        ),
        migrations.CreateModel(
            name="Billing",
            fields=[
                ("id", pk()),
                ("bill_date", models.DateField()),
                ("total_amount", models.DecimalField(decimal_places=2, max_digits=10)),
                ("amount_paid", models.DecimalField(decimal_places=2, max_digits=10)),
                ("anomaly_score", models.FloatField(blank=True, null=True)),
                ("is_flagged", models.BooleanField(default=False)),
                ("patient", patient_fk()),
            ],
        ),
        migrations.CreateModel(
            name="Medication",
            fields=[
                ("id", pk()),
                ("medication_name", models.CharField(max_length=255)),
                ("dosage", models.CharField(max_length=100)),
                ("patient", patient_fk()),
            ],
        ),
        migrations.CreateModel(
            name="Payment",
            fields=[
                ("id", pk()),
                ("payment_date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=10)),
                ("patient", patient_fk()),
            ],
        ),
        migrations.CreateModel(
            name="MedicalTest",
            fields=[
                ("id", pk()),
                ("test_name", models.CharField(max_length=255)),
                ("test_date", models.DateField()),
                ("result", models.CharField(max_length=50)),
                ("patient", patient_fk()),
            ],
        ),
    ]
