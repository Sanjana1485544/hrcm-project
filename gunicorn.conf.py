import os

bind = f"0.0.0.0:{os.environ.get('PORT', 8000)}"
workers = int(os.environ.get("WEB_WORKERS", 3))
threads = int(os.environ.get("WEB_THREADS", 4))
timeout = int(os.environ.get("WEB_TIMEOUT", 30))
graceful_timeout = 20
# No max_requests: recycling a worker closes its open connections, which the load test showed as failures.
keepalive = 30
preload_app = True


def when_ready(server):
    """Load the AI model once, before the workers fork, so no request waits for it."""
    from clinical_ai.views import service

    service()
    server.log.info("Search model loaded")
