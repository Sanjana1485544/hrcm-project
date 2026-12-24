import uuid

from django.db import models


class OutboxEvent(models.Model):
    """An event waiting to go to Kafka, saved in the same transaction as the record it describes.

    Saving to a database and sending to Kafka cannot be one atomic step. So the event is saved
    first, and `relay_outbox` sends it afterwards, as many times as it takes.
    """

    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    event_type = models.CharField(max_length=60)
    key = models.CharField(max_length=50)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["id"], name="outbox_waiting", condition=models.Q(published_at__isnull=True)),
        ]

    def __str__(self):
        return f"{self.event_type} {self.event_id}"
