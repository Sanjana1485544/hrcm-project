import time

from django.db import connection
from django.db.models import RestrictedError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.exceptions import APIException, NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from access.idempotency import IdempotentCreateMixin
from access.views import AuditViewSet, PatientScopeMixin
from analytics import load_query, query_names
from analytics.revenue_cycle import journey, overview

from . import models
from .serializers import BillingSerializer, InsuranceClaimSerializer, PaymentSerializer, serializer_for


class InUse(APIException):
    status_code = 409
    default_detail = "Other records depend on this one, such as claims or payments."


class KeepLinkedRecordsMixin:
    def perform_destroy(self, instance):
        try:
            super().perform_destroy(instance)
        except RestrictedError:
            raise InUse()


def viewset_for(model, search=(), serializer=None, read_only=False, idempotent=False, patient="patient_id",
                methods=viewsets.ModelViewSet.http_method_names):
    bases = (KeepLinkedRecordsMixin, viewsets.ReadOnlyModelViewSet if read_only else viewsets.ModelViewSet)
    if idempotent:
        bases = (IdempotentCreateMixin, *bases)
    if patient:
        bases = (PatientScopeMixin, *bases)
    queryset = model.objects.order_by("id")
    return type(f"{model.__name__}ViewSet", bases, {
        "queryset": queryset,
        "patient_path": patient,
        "serializer_class": serializer or serializer_for(model),
        "search_fields": list(search),
        "http_method_names": methods,
    })


VIEWSETS = {
    "patients": viewset_for(models.Patient, ["name", "email"], patient="id"),
    "appointments": viewset_for(models.Appointment, ["doctor_name", "status", "purpose"]),
    "medical-history": viewset_for(models.MedicalHistory, ["diagnosis"]),
    "claims": viewset_for(models.InsuranceClaim, ["policy_number", "provider"], serializer=InsuranceClaimSerializer,
                          idempotent=True),
    "claim-predictions": viewset_for(models.ClaimPrediction, ["source"], read_only=True, patient="claim__patient_id"),
    "providers": viewset_for(models.MedicalProvider, ["name", "specialization"], patient=None),
    "billing": viewset_for(models.Billing, ["patient__name"], serializer=BillingSerializer, idempotent=True),
    "medications": viewset_for(models.Medication, ["medication_name"]),
    "tests": viewset_for(models.MedicalTest, ["test_name", "result"]),
    "payments": viewset_for(models.Payment, ["patient__name"], serializer=PaymentSerializer, idempotent=True,
                            methods=["get", "post", "head", "options"]),  # recorded once, never edited
    "audit": AuditViewSet,
}
for _name, _viewset in VIEWSETS.items():
    _viewset.resource = _name  # RolePermission looks this up in access/roles.py


class AnalyticsView(APIView):
    """Run one of the saved queries that also power the Metabase dashboard."""

    resource = "analytics"

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, name=None):
        if name is None:
            return Response({"queries": query_names()})
        if name not in query_names():
            raise NotFound(f"Unknown query: {name}")
        with connection.cursor() as cursor:
            cursor.execute(load_query(name))
            columns = [c[0] for c in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return Response({"name": name, "rows": rows})


def run_sql(sql, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return [c[0] for c in cursor.description], cursor.fetchall()


def answer(build):
    """The result, with the database used and the time it took, which the app shows on screen."""
    started = time.perf_counter()
    result = build()
    source = {"database": connection.display_name, "milliseconds": round(1000 * (time.perf_counter() - started))}
    return result and {**result, "source": source}


class CycleView(APIView):
    """Visits, bills, claims and payments by month, with the largest denied claims."""

    resource = "cycle"

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(answer(lambda: overview(run_sql)))


class JourneyView(APIView):
    """One bill: the visit before it, the claims made for it, the payments received and what is still owed."""

    resource = "cycle"

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, bill_id):
        found = answer(lambda: journey(run_sql, bill_id))
        if not found:
            raise NotFound(f"There is no bill {bill_id}.")
        return Response(found)
