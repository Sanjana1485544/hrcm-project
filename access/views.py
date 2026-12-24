from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken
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


class DemoTokenView(APIView):
    """Give a visitor to the public site a five-minute token for the read-only Demo role.

    There is no password to leak: the account cannot log in, and this is the only way to act as it.
    It exists only when DEMO_ACCESS is on, which should never be true beside real patient data.
    """

    authentication_classes, permission_classes = [], [AllowAny]
    throttle_classes, throttle_scope = [ScopedRateThrottle], "demo"

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        if not settings.DEMO_ACCESS:
            raise NotFound()
        user, created = get_user_model().objects.get_or_create(username="demo-visitor")
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
            user.groups.set([Group.objects.get_or_create(name="Demo")[0]])
        if user.is_superuser or user.is_staff or not user.is_active:
            raise NotFound()  # someone changed the account, so stop handing it out
        return Response({"access": str(AccessToken.for_user(user))})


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
