from django.db import connection
from django.http import JsonResponse
from rest_framework import serializers, viewsets
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import AuditEvent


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
