from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .events import EVENTS, build_event


@receiver(post_save, dispatch_uid="kafka_streaming.save_event")
def save_event(sender, instance, created, raw=False, **kwargs):
    """Store the event beside the record. ATOMIC_REQUESTS makes both succeed or neither."""
    if raw or sender not in EVENTS or not settings.KAFKA_CONFIG["enabled"]:
        return
    build_event(instance, "created" if created else "updated").save()
