from django.core.management.base import BaseCommand

from kafka_streaming.events import EVENTS, build_event
from kafka_streaming.producer import get_producer, send


class Command(BaseCommand):
    help = "Replay stored records to Kafka. (Bulk seeding does not fire Django signals.)"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100, help="Records per entity")

    def handle(self, *args, **options):
        pending = []
        for model, (entity, _) in EVENTS.items():
            queryset = model.objects.order_by("id")
            if entity == "insurance_claim":
                queryset = queryset.select_related("patient")
            pending += [send(build_event(row, "replayed")) for row in queryset[: options["limit"]]]
        get_producer().flush(timeout=30)
        for future in pending:
            future.get(timeout=10)  # raises if the broker rejected the message
        self.stdout.write(self.style.SUCCESS(f"Published {len(pending)} events."))
