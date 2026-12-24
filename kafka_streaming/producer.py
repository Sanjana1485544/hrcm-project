import json
import logging
import threading

from django.conf import settings

logger = logging.getLogger(__name__)
_lock = threading.Lock()
_producer = None


def get_producer():
    global _producer
    with _lock:
        if _producer is None:
            from kafka import KafkaProducer

            _producer = KafkaProducer(
                bootstrap_servers=settings.KAFKA_CONFIG["bootstrap_servers"],
                key_serializer=lambda key: str(key).encode(),
                value_serializer=lambda value: json.dumps(value).encode(),
                acks="all",
                max_block_ms=5000,
            )
    return _producer


def send(event):
    """Queue an event keyed by patient, so one patient's events stay in order."""
    return get_producer().send(settings.KAFKA_CONFIG["topic"], key=event["data"]["patient_id"], value=event)


def send_safely(event):
    """Used by signals: a broker outage must not fail the user's request."""
    try:
        send(event).add_errback(lambda exc: logger.error("Kafka delivery failed: %s", exc))
    except Exception:
        logger.exception("Could not publish %s", event["event_type"])
