from django.db import connection
from rest_framework import viewsets
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from analytics import load_query, query_names

from . import models
from .serializers import BillingSerializer, InsuranceClaimSerializer, serializer_for


def viewset_for(model, search=(), serializer=None, read_only=False):
    base = viewsets.ReadOnlyModelViewSet if read_only else viewsets.ModelViewSet
    queryset = model.objects.order_by("id")
    return type(f"{model.__name__}ViewSet", (base,), {
        "queryset": queryset,
        "serializer_class": serializer or serializer_for(model),
        "search_fields": list(search),
    })


VIEWSETS = {
    "patients": viewset_for(models.Patient, ["name", "email"]),
    "appointments": viewset_for(models.Appointment, ["doctor_name", "status", "purpose"]),
    "medical-history": viewset_for(models.MedicalHistory, ["diagnosis"]),
    "claims": viewset_for(models.InsuranceClaim, ["policy_number", "provider"], serializer=InsuranceClaimSerializer),
    "claim-predictions": viewset_for(models.ClaimPrediction, ["source"], read_only=True),
    "providers": viewset_for(models.MedicalProvider, ["name", "specialization"]),
    "billing": viewset_for(models.Billing, ["patient__name"], serializer=BillingSerializer),
    "medications": viewset_for(models.Medication, ["medication_name"]),
    "tests": viewset_for(models.MedicalTest, ["test_name", "result"]),
    "payments": viewset_for(models.Payment, ["patient__name"]),
}


class AnalyticsView(APIView):
    """Run one of the saved queries that also power the Metabase dashboard."""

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
