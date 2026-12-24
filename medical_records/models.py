from django.db import models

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
    bill_date = models.DateField()
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    anomaly_score = models.FloatField(null=True, blank=True)
    is_flagged = models.BooleanField(default=False)

    def __str__(self):
        return f"Billing for {self.patient.name} on {self.bill_date}"

class Medication(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    medication_name = models.CharField(max_length=255)
    dosage = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.medication_name} for {self.patient.name}"

class Payment(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"Payment by {self.patient.name} on {self.payment_date}"

class MedicalTest(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    test_name = models.CharField(max_length=255)
    test_date = models.DateField()
    result = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.test_name} for {self.patient.name} on {self.test_date}"
