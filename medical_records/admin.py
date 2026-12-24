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
    raw_id_fields = ("patient", "bill")


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ClaimInline(ReadOnlyInline):
    model = models.InsuranceClaim
    fields = ("claim_date", "provider", "claim_amount", "has_pre_auth", "approved")


class PaymentInline(ReadOnlyInline):
    model = models.Payment
    fields = ("payment_date", "payer", "amount")


@admin.register(models.Billing)
class BillingAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "bill_date", "total_amount", "amount_paid", "is_flagged")
    list_filter = ("is_flagged",)
    list_select_related = ("patient",)
    raw_id_fields = ("patient", "appointment")
    readonly_fields = ("amount_paid", "anomaly_score", "is_flagged")  # worked out by the system
    inlines = [ClaimInline, PaymentInline]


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


@admin.register(models.MedicalHistory, models.Medication, models.MedicalTest)
class PatientRecordAdmin(admin.ModelAdmin):
    list_display = ("id", "patient")
    list_select_related = ("patient",)
    raw_id_fields = ("patient",)


admin.site.register(models.MedicalProvider)


@admin.register(models.Payment)
class PaymentAdmin(admin.ModelAdmin):
    """Payments can be added but not changed. Payment.save checks what the bill still owes."""

    list_display = ("id", "bill_id", "patient", "payer", "amount", "payment_date")
    list_filter = ("payer",)
    list_select_related = ("patient",)
    raw_id_fields = ("bill",)
    exclude = ("patient",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
