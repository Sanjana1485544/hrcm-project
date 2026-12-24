from django.core.exceptions import ValidationError
from django.db import models, transaction

class MedicalProvider(models.Model):
    name = models.CharField(max_length=255)
    specialization = models.CharField(max_length=255)

    def __str__(self):
        return self.name

class Patient(models.Model):
    GENDER_CHOICES = [('Male', 'Male'), ('Female', 'Female')]

    name = models.CharField(max_length=255)
    age = models.PositiveIntegerField()
    gender = models.CharField(max_length=6, choices=GENDER_CHOICES)
    address = models.TextField()
    pin_code = models.CharField(max_length=10, null=True, blank=True)
    phone_number = models.CharField(max_length=15, unique=True, null=True)
    email = models.EmailField(unique=True)

    def __str__(self):
        return self.name


class Appointment(models.Model):
    STATUS_CHOICES = [
        ('Scheduled', 'Scheduled'),
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
    ]

    PURPOSE_CHOICES = [
        ('Checkup', 'Checkup'),
        ('Surgery', 'Surgery'),
        ('Consultation', 'Consultation'),
        ('Follow-up', 'Follow-up'),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    appointment_date = models.DateTimeField()
    doctor_name = models.CharField(max_length=255)
    reason = models.TextField()
    purpose = models.CharField(max_length=100, choices=PURPOSE_CHOICES, default='Checkup')
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Scheduled')

    def __str__(self):
        return f"Appointment for {self.patient.name} on {self.appointment_date}"




class MedicalHistory(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    diagnosis = models.TextField()
    treatment = models.TextField()
    date = models.DateField()
    provider = models.ForeignKey(MedicalProvider, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name_plural = 'medical histories'

    def __str__(self):
        return f"History of {self.patient.name} on {self.date}"

class InsuranceClaim(models.Model):
    HOSPITAL_TYPE_CHOICES = [
        ('Government', 'Government'),
        ('Private', 'Private'),
        ('Trust', 'Trust'),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    bill = models.ForeignKey('Billing', on_delete=models.RESTRICT, null=True, blank=True, related_name='claims')
    provider = models.CharField(max_length=255)
    policy_number = models.CharField(max_length=20)
    claim_amount = models.DecimalField(max_digits=10, decimal_places=2)
    claim_date = models.DateField(null=True, blank=True)
    has_pre_auth = models.BooleanField(default=False)
    hospital_type = models.CharField(max_length=20, choices=HOSPITAL_TYPE_CHOICES, default='Private')
    approved = models.BooleanField(default=False)

    def __str__(self):
        return f"Insurance Claim for {self.patient.name}"

class ClaimPrediction(models.Model):
    """Approval probability for a claim. Written by `run_ml` or the Spark streaming job."""

    # No database constraint: Spark appends rows outside Django's transactions.
    claim = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE, related_name='predictions', db_constraint=False
    )
    source = models.CharField(max_length=20)
    approval_probability = models.FloatField()
    predicted_approved = models.BooleanField()
    scored_at = models.DateTimeField()
    # The Kafka event behind a streamed score. Unique, so a repeated event cannot add a second one.
    event_id = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    def __str__(self):
        return f"{self.source}: {self.approval_probability:.2f} for claim {self.claim_id}"

class Billing(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    appointment = models.ForeignKey(Appointment, on_delete=models.RESTRICT, null=True, blank=True, related_name='bills')
    bill_date = models.DateField()
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    # The sum of this bill's payments, kept here so lists need no join. Only Payment.save changes it.
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    anomaly_score = models.FloatField(null=True, blank=True)
    is_flagged = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_paid__gte=0, amount_paid__lte=models.F('total_amount')),
                name='bill_is_never_overpaid'),
        ]

    def __str__(self):
        return f"Billing for {self.patient.name} on {self.bill_date}"

class Medication(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    medication_name = models.CharField(max_length=255)
    dosage = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.medication_name} for {self.patient.name}"

class Payment(models.Model):
    """Money received for a bill. A payment is never edited, because the bill's total depends on it."""

    PAYER_CHOICES = [('Insurer', 'Insurer'), ('Patient', 'Patient')]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    bill = models.ForeignKey(Billing, on_delete=models.RESTRICT, null=True, related_name='payments')
    payer = models.CharField(max_length=10, choices=PAYER_CHOICES, default='Patient')
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name='payment_is_positive')]

    def __str__(self):
        return f"Payment by {self.patient.name} on {self.payment_date}"

    def clean(self):
        """Give the admin form a clear message. `save` checks again, with the bill locked."""
        if self.bill_id and self.amount and self.amount > self.bill.total_amount - self.bill.amount_paid:
            raise ValidationError({'amount': 'This is more than the bill still owes.'})

    def save(self, *args, **kwargs):
        """Store the payment and add it to its bill in one step.

        The bill's row is locked first. Two payments arriving together therefore take turns, and
        the second one sees what the first left to pay.
        """
        if self.pk:
            raise ValidationError('A payment cannot be changed.')
        with transaction.atomic():
            bill = Billing.objects.select_for_update().get(pk=self.bill_id)
            owed = bill.total_amount - bill.amount_paid
            if self.amount > owed:
                raise ValidationError({'amount': f'Only {owed} is still owed on this bill.'})
            self.patient_id = bill.patient_id
            super().save(*args, **kwargs)
            bill.amount_paid += self.amount
            bill.save(update_fields=['amount_paid'])

class MedicalTest(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    test_name = models.CharField(max_length=255)
    test_date = models.DateField()
    result = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.test_name} for {self.patient.name} on {self.test_date}"
