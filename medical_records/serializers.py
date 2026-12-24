from rest_framework import serializers

from . import models


def serializer_for(model_class, read_only=()):
    meta = type("Meta", (), {"model": model_class, "fields": "__all__", "read_only_fields": read_only})
    return type(f"{model_class.__name__}Serializer", (serializers.ModelSerializer,), {"Meta": meta})


class BillingSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Billing
        fields = "__all__"
        read_only_fields = ("anomaly_score", "is_flagged")

    def validate(self, attrs):
        total = attrs.get("total_amount", getattr(self.instance, "total_amount", None))
        paid = attrs.get("amount_paid", getattr(self.instance, "amount_paid", None))
        if total is not None and total < 0 or paid is not None and paid < 0:
            raise serializers.ValidationError("Amounts cannot be negative.")
        if total is not None and paid is not None and paid > total:
            raise serializers.ValidationError("amount_paid cannot exceed total_amount.")
        return attrs


class InsuranceClaimSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.InsuranceClaim
        fields = "__all__"

    def validate_claim_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("claim_amount must be greater than zero.")
        return value
