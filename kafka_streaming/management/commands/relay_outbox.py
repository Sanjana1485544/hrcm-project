import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from kafka_streaming.relay import relay_batch

logger = logging.getLogger("kafka_streaming")


class Command(BaseCommand):
    help = "Send saved events to Kafka. Runs until stopped."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Send what is waiting, then stop")

    def handle(self, *args, **options):
        wait = 1
        while True:
            try:
                count = relay_batch()
                wait = 1
            except Exception:
                if options["once"]:
                    raise
                logger.exception("Could not reach Kafka or the database; trying again in %s seconds", wait)
                time.sleep(wait)
                wait = min(wait * 2, 30)
                close_old_connections()
                continue
            if count:
                logger.info("Sent %s events", count)
            elif options["once"]:
                return
            else:
                time.sleep(0.5)
