from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditEvent(models.Model):
    """One API request. Rows are never changed: PostgreSQL enforces this with a trigger.

    The user is stored by value, so deleting an account does not alter history.
    """

    at = models.DateTimeField(auto_now_add=True)
    request_id = models.CharField(max_length=64)
    user_id = models.BigIntegerField(null=True)
    username = models.CharField(max_length=150, blank=True)
    method = models.CharField(max_length=10)
    path = models.CharField(max_length=300)
    status = models.PositiveSmallIntegerField()
    milliseconds = models.PositiveIntegerField()

    class Meta:
        indexes = [
            models.Index(fields=["user_id", "at"], name="audit_user_at"),
            models.Index(fields=["path", "at"], name="audit_path_at"),
        ]

    def __str__(self):
        return f"{self.username or 'anonymous'} {self.method} {self.path} {self.status}"


class IdempotencyRecord(models.Model):
    """The first answer to a request, returned again if the client retries with the same key."""

    user_id = models.BigIntegerField()
    resource = models.CharField(max_length=50)
    key = models.CharField(max_length=100)
    fingerprint = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField(default=0)
    body = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user_id", "resource", "key"], name="one_result_per_key"),
        ]


class CareAssignmentQuerySet(models.QuerySet):
    def active(self):
        return self.filter(models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=timezone.now()))


class CareAssignment(models.Model):
    """A clinician may see this patient. Emergency access is an assignment that expires."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    patient = models.ForeignKey("medical_records.Patient", on_delete=models.CASCADE)
    reason = models.CharField(max_length=300, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = CareAssignmentQuerySet.as_manager()

    def __str__(self):
        return f"{self.user} may see patient {self.patient_id}"
