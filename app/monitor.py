"""No query, path, tenant, user or exception text in telemetry."""
import json
import logging
from time import monotonic
from uuid import uuid4

from prometheus_client import Counter, Gauge, Histogram

requests = Counter("rag_requests", "Completed HTTP responses", ["status"])
duration = Histogram("rag_request_duration_seconds", "HTTP completion")
inflight = Gauge("rag_inflight", "Active HTTP requests")
stages = Histogram("rag_stage_duration_seconds", "Stage duration", ["stage"],
                   buckets=(.0001, .0005, .001, .002, .005, .01, .02, .05, .1, .25, .5, 1, 2, 5))
errors = Counter("rag_errors", "Dependency failures", ["stage", "kind"])
pool_used = Gauge("rag_pool_used", "Checked out connections")
truncated = Counter("rag_truncations", "Truncated query inputs")
logger = logging.getLogger("uvicorn.error")
logging.getLogger("psycopg.pool").disabled = True


class Monitoring:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start = monotonic()
        scope["start"] = start
        status = 500

        async def capture(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        inflight.inc()
        try:
            await self.app(scope, receive, capture)
        finally:
            elapsed = monotonic() - start
            inflight.dec()
            duration.observe(elapsed)
            requests.labels(f"{status // 100}xx").inc()
            logger.info(json.dumps({"request_id": uuid4().hex, "status": status,
                                    "duration_ms": round(1000 * elapsed, 3)}))
