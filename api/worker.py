"""Runs queued jobs, in a thread inside the API or as its own process.

    python -m api.worker
"""

from __future__ import annotations

import logging
import threading

from alphanexus import jobs
from api.observability import JOBS

logger = logging.getLogger(__name__)
IDLE_SECONDS = 1.0


def run_next() -> bool:
    """Run one queued job. Return False if there was nothing to do."""
    from api.main import run_walk_forward_job  # main imports this module

    job = jobs.claim()
    if job is None:
        return False
    try:
        result, error = run_walk_forward_job(job["request"]), None
    except (ValueError, RuntimeError) as exc:
        result, error = None, str(exc)  # expected: bad input or the data provider
    except Exception:  # noqa: BLE001 - one bad job must not stop the worker
        logger.exception("job %s crashed", job["id"])
        result, error = None, "The job failed unexpectedly."
    jobs.finish(job["id"], result=result, error=error)
    JOBS.labels("failed" if error else "succeeded").inc()
    return True


def work(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            busy = run_next()
        except Exception:  # noqa: BLE001 - e.g. the database is briefly down
            logger.exception("worker could not reach the job queue")
            busy = False
        if not busy:
            stop.wait(IDLE_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        work(threading.Event())
    except KeyboardInterrupt:
        pass
