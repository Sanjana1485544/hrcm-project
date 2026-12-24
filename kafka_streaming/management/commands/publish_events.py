from django.core.management.base import BaseCommand
from django.db import transaction

from kafka_streaming.events import EVENTS, build_event
from kafka_streaming.models import OutboxEvent


class Command(BaseCommand):
    help = "Queue stored records as events. (Bulk seeding does not fire Django signals.)"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100, help="Records per entity")

    def handle(self, *args, **options):
        events = []
        for model, (entity, _) in EVENTS.items():
            queryset = model.objects.order_by("id")
            if entity == "insurance_claim":
                queryset = queryset.select_related("patient")
            events += [build_event(row, "replayed") for row in queryset[: options["limit"]]]
        with transaction.atomic():
            OutboxEvent.objects.bulk_create(events, batch_size=500)
        self.stdout.write(self.style.SUCCESS(f"Queued {len(events)} events for the relay."))
