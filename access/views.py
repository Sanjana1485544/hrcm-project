from datetime import timedelta

from django.db import connection, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from medical_records.models import Patient

from .models import AuditEvent, CareAssignment
from .roles import patient_scope

EMERGENCY_ACCESS = timedelta(hours=1)


def healthy(request):
    """Is the process alive? Used to decide on a restart."""
    return JsonResponse({"status": "ok"})


def ready(request):
    """Can it serve traffic? Used by a load balancer."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "database unavailable"}, status=503)
    return JsonResponse({"status": "ready"})


# Outside ATOMIC_REQUESTS, because undoing a failed login would also undo the count of tries.
@method_decorator(transaction.non_atomic_requests, name="dispatch")
class LoginView(TokenObtainPairView):
    """Limited per address to slow down password guessing."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class AuditEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = "__all__"


class AuditViewSet(viewsets.ReadOnlyModelViewSet):
    resource = "audit"
    queryset = AuditEvent.objects.order_by("-id")
    serializer_class = AuditEventSerializer
    search_fields = ["username", "path", "request_id"]


class PatientScopeMixin:
    """Limit a viewset to the patients its user may reach. Others look as if they do not exist."""

    patient_path = "patient_id"

    def get_queryset(self):
        queryset = super().get_queryset()
        scope = patient_scope(self.request.user, self.resource)
        return queryset if scope is None else queryset.filter(**{f"{self.patient_path}__in": scope})

    def check_patient(self, serializer):
        patient, scope = serializer.validated_data.get("patient"), patient_scope(self.request.user, self.resource)
        if patient is not None and scope is not None and patient.pk not in scope:
            raise PermissionDenied("This patient is not assigned to you.")

    def perform_create(self, serializer):
        self.check_patient(serializer)
        saved = serializer.save()
        if isinstance(saved, Patient) and patient_scope(self.request.user, self.resource) is not None:
            CareAssignment.objects.create(user=self.request.user, patient=saved, reason="Registered this patient")

    def perform_update(self, serializer):
        self.check_patient(serializer)
        serializer.save()


class EmergencyReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=10, max_length=300)


class EmergencyAccessView(APIView):
    """Open a patient who is not assigned to you, for one hour, by giving a reason. It is recorded."""

    resource = "emergency-access"

    @extend_schema(request=EmergencyReasonSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, patient_id):
        patient = get_object_or_404(Patient, pk=patient_id)
        given = EmergencyReasonSerializer(data=request.data)
        given.is_valid(raise_exception=True)
        access = CareAssignment.objects.create(
            user=request.user, patient=patient, reason="EMERGENCY: " + given.validated_data["reason"][:288],
            expires_at=timezone.now() + EMERGENCY_ACCESS)
        return Response({"patient": patient.pk, "expires_at": access.expires_at}, status=201)
