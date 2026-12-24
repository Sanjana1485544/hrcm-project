from functools import partial

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .events import EVENTS, build_event
from .producer import send_safely


@receiver(post_save, dispatch_uid="kafka_streaming.publish_on_save")
def publish_on_save(sender, instance, created, raw=False, **kwargs):
    if raw or sender not in EVENTS or not settings.KAFKA_CONFIG["enabled"]:
        return
    event = build_event(instance, "created" if created else "updated")
    # Publish only after the row is really in the database.
    transaction.on_commit(partial(send_safely, event))
