from django.db import connection
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from access.idempotency import IdempotentCreateMixin
from access.views import AuditViewSet, PatientScopeMixin
from analytics import load_query, query_names

from . import models
from .serializers import BillingSerializer, InsuranceClaimSerializer, serializer_for


def viewset_for(model, search=(), serializer=None, read_only=False, idempotent=False, patient="patient_id"):
    bases = (viewsets.ReadOnlyModelViewSet if read_only else viewsets.ModelViewSet,)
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
    "payments": viewset_for(models.Payment, ["patient__name"], idempotent=True),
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
