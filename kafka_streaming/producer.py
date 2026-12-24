import json
import threading

from django.conf import settings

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
                max_block_ms=10000,
            )
    return _producer
