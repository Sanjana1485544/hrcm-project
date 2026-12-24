import hashlib
import json

from django.db import IntegrityError, transaction
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from .models import IdempotencyRecord


class KeyReused(APIException):
    status_code = 422
    default_detail = "This Idempotency-Key was already used for a different request."


class IdempotentCreateMixin:
    """A retried POST with the same `Idempotency-Key` returns the first answer and creates nothing.

    The unique constraint does the work. Two identical requests at the same moment both try to
    insert the key; the database makes the second wait for the first, then refuses it.
    """

    def create(self, request, *args, **kwargs):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key:
            return super().create(request, *args, **kwargs)
        if len(key) > 100:
            raise ValidationError({"Idempotency-Key": "Use at most 100 characters."})
        content = json.dumps(dict(request.data), sort_keys=True, default=str)
        fingerprint = hashlib.sha256(content.encode()).hexdigest()
        lookup = {"user_id": request.user.pk, "resource": self.resource, "key": key}

        with transaction.atomic():
            try:
                with transaction.atomic():
                    record = IdempotencyRecord.objects.create(**lookup, fingerprint=fingerprint)
            except IntegrityError:
                record = IdempotencyRecord.objects.get(**lookup)
                if record.fingerprint != fingerprint:
                    raise KeyReused()
                return Response(record.body, status=record.status, headers={"Idempotent-Replay": "true"})
            # A validation error here rolls the key back too, so a corrected retry can reuse it.
            response = super().create(request, *args, **kwargs)
            record.status = response.status_code
            record.body = json.loads(JSONRenderer().render(response.data))
            record.save(update_fields=["status", "body"])
            return response
