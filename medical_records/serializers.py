from decimal import Decimal

from django.core.exceptions import ValidationError
from rest_framework import serializers

from . import models


def serializer_for(model_class, read_only=()):
    meta = type("Meta", (), {"model": model_class, "fields": "__all__", "read_only_fields": read_only})
    return type(f"{model_class.__name__}Serializer", (serializers.ModelSerializer,), {"Meta": meta})


def same_patient(attrs, instance, link):
    """A bill must belong to the patient whose visit or claim it is linked to."""
    current = lambda name: attrs.get(name, getattr(instance, name, None))  # noqa: E731
    linked, patient = current(link), current("patient")
    if linked is not None and patient is not None and linked.patient_id != patient.pk:
        raise serializers.ValidationError({link: "This belongs to a different patient."})


class BillingSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Billing
        fields = "__all__"
        # amount_paid follows from the payments, so nobody can type it in.
        read_only_fields = ("amount_paid", "anomaly_score", "is_flagged")

    def validate_total_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("total_amount must be greater than zero.")
        if self.instance and value < self.instance.amount_paid:
            raise serializers.ValidationError("total_amount cannot be less than what is already paid.")
        return value

    def validate(self, attrs):
        same_patient(attrs, self.instance, "appointment")
        return attrs


class InsuranceClaimSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.InsuranceClaim
        fields = "__all__"
        extra_kwargs = {"bill": {"required": True, "allow_null": False}}

    def validate_claim_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("claim_amount must be greater than zero.")
        return value

    def validate(self, attrs):
        same_patient(attrs, self.instance, "bill")
        bill = attrs.get("bill", getattr(self.instance, "bill", None))
        amount = attrs.get("claim_amount", getattr(self.instance, "claim_amount", None))
        if bill is not None and amount is not None and amount > bill.total_amount:
            raise serializers.ValidationError({"claim_amount": "A claim cannot be larger than its bill."})
        return attrs


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Payment
        fields = "__all__"
        read_only_fields = ("patient",)  # taken from the bill
        extra_kwargs = {"bill": {"required": True, "allow_null": False}, "amount": {"min_value": Decimal("0.01")}}

    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except ValidationError as error:  # the amount was more than the bill still owed
            raise serializers.ValidationError(error.message_dict)
