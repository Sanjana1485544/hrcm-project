from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from .models import OutboxEvent
from .producer import get_producer


def relay_batch(size=200):
    """Send waiting events and mark them sent. Returns how many were sent.

    If this stops after Kafka has the events but before they are marked, they are sent again
    later. Nothing is lost, and consumers drop repeats by `event_id`.
    """
    with transaction.atomic():
        waiting = OutboxEvent.objects.filter(published_at__isnull=True).order_by("id")
        if connection.features.has_select_for_update_skip_locked:
            waiting = waiting.select_for_update(skip_locked=True)  # a second relay takes other rows
        events = list(waiting[:size])
        if not events:
            return 0
        producer, topic = get_producer(), settings.KAFKA_CONFIG["topic"]
        # Keyed by patient, so one patient's events stay in order.
        sent = [producer.send(topic, key=event.key, value=event.payload) for event in events]
        producer.flush(timeout=30)
        for result in sent:
            result.get(timeout=10)  # raises if Kafka refused it, which undoes the marking
        OutboxEvent.objects.filter(pk__in=[event.pk for event in events]).update(published_at=timezone.now())
    return len(events)
