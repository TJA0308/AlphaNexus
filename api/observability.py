"""Request ids, JSON request logs and Prometheus metrics."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter("http_requests_total", "HTTP requests handled.", ["method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Time to handle a request.", ["method", "route"])
JOBS = Counter("jobs_finished_total", "Background jobs finished.", ["status"])

logger = logging.getLogger("alphanexus.requests")


def configure_logging() -> None:
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)


def record(request: Request, request_id: str, status: int, seconds: float) -> None:
    # The route template ("/jobs/{job_id}"), not the path, so ids do not create
    # a new metric series per request.
    route = getattr(request.scope.get("route"), "path", "unmatched")
    REQUESTS.labels(request.method, route, str(status)).inc()
    LATENCY.labels(request.method, route).observe(seconds)
    logger.info(json.dumps({
        "request_id": request_id, "method": request.method, "route": route,
        "status": status, "duration_ms": round(seconds * 1000, 1),
    }))


def instrument(app: FastAPI) -> None:
    configure_logging()

    @app.middleware("http")
    async def observe(request: Request, call_next):
        supplied = request.headers.get("x-request-id", "")
        # Accept a caller's id only if it is harmless to write into a log.
        request_id = supplied if re.fullmatch(r"[A-Za-z0-9-]{1,64}", supplied) else uuid.uuid4().hex
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            record(request, request_id, status, time.perf_counter() - started)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
