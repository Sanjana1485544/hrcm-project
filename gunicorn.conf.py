import os

bind = "0.0.0.0:8000"
workers = int(os.environ.get("WEB_WORKERS", 3))
threads = int(os.environ.get("WEB_THREADS", 4))
timeout = 30
graceful_timeout = 20
max_requests = 5000  # recycle workers now and then, at slightly different times
max_requests_jitter = 500
preload_app = True


def when_ready(server):
    """Load the AI model once, before the workers fork, so no request waits for it."""
    from clinical_ai.views import service

    service()
    server.log.info("Search model loaded")
