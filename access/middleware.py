import logging
import re
import time
import uuid

from . import views
from .models import AuditEvent

logger = logging.getLogger(__name__)
SAFE_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
NOT_AUDITED = ("/api/schema/", "/api/docs/", "/admin/jsi18n/")


class HealthMiddleware:
    """Answer health checks first, because hosting platforms call them without the public host name."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz":
            return views.healthy(request)
        if request.path == "/readyz":
            return views.ready(request)
        return self.get_response(request)


class RequestIdMiddleware:
    """Give each request an id that appears in the response, the logs and the audit trail."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        given = request.headers.get("X-Request-ID", "")
        request.request_id = given if SAFE_ID.fullmatch(given) else uuid.uuid4().hex
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        return response


class AuditMiddleware:
    """Record every API and admin request, including refused ones.

    Query strings and bodies are left out because they can hold patient details. This runs
    outside the view's transaction, so a request that was rolled back is still recorded.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(("/api/", "/admin/")) or request.path.startswith(NOT_AUDITED):
            return self.get_response(request)
        started = time.perf_counter()
        response = self.get_response(request)
        user = getattr(request, "user", None)
        known = bool(user and user.is_authenticated)
        try:
            AuditEvent.objects.create(
                request_id=request.request_id, user_id=user.pk if known else None,
                username=user.get_username() if known else "", method=request.method[:10], path=request.path[:300],
                status=response.status_code, milliseconds=round(1000 * (time.perf_counter() - started)))
        except Exception:
            logger.exception("Audit event was not saved for request %s", request.request_id)
        return response
