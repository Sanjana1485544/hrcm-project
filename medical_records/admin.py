from django.contrib import admin

from . import models


@admin.register(models.Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("name", "age", "gender", "pin_code")
    search_fields = ("name", "email")
    list_filter = ("gender",)


@admin.register(models.InsuranceClaim)
class InsuranceClaimAdmin(admin.ModelAdmin):
    list_display = ("policy_number", "provider", "hospital_type", "has_pre_auth", "claim_amount", "approved")
    list_filter = ("approved", "has_pre_auth", "hospital_type", "provider")
    search_fields = ("policy_number",)
    raw_id_fields = ("patient",)


@admin.register(models.Billing)
class BillingAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "bill_date", "total_amount", "amount_paid", "is_flagged")
    list_filter = ("is_flagged",)
    list_select_related = ("patient",)
    raw_id_fields = ("patient",)


@admin.register(models.Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("patient", "appointment_date", "doctor_name", "purpose", "status")
    list_filter = ("status", "purpose")
    list_select_related = ("patient",)
    raw_id_fields = ("patient",)


@admin.register(models.ClaimPrediction)
class ClaimPredictionAdmin(admin.ModelAdmin):
    list_display = ("claim_id", "source", "approval_probability", "predicted_approved", "scored_at")
    list_filter = ("source", "predicted_approved")
    raw_id_fields = ("claim",)


@admin.register(models.MedicalHistory, models.Medication, models.MedicalTest, models.Payment)
class PatientRecordAdmin(admin.ModelAdmin):
    list_display = ("id", "patient")
    list_select_related = ("patient",)
    raw_id_fields = ("patient",)


admin.site.register(models.MedicalProvider)
