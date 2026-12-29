"""A small durable job queue kept in the database.

A job moves queued -> running -> succeeded or failed. Because the queue is a
table, jobs survive a restart and several workers can share it.
"""

from __future__ import annotations

import json
import time
import uuid

from sqlalchemy import delete, func, insert, select, update

from alphanexus import db
from alphanexus.db import jobs

MAX_PENDING = 50
MAX_KEPT = 200
MAX_ATTEMPTS = 3
# A job running longer than this is assumed to have lost its worker.
LEASE_SECONDS = 300


class QueueFull(RuntimeError):
    """Too many jobs are already waiting."""


def submit(request: dict) -> str:
    job_id = uuid.uuid4().hex  # unguessable: knowing the id is what grants access
    with db.engine().begin() as connection:
        pending = connection.scalar(
            select(func.count()).select_from(jobs).where(jobs.c.status.in_(("queued", "running")))
        )
        if pending >= MAX_PENDING:
            raise QueueFull("the job queue is full; try again shortly")
        connection.execute(insert(jobs).values(
            id=job_id, status="queued", request_json=json.dumps(request), attempts=0, created_at=time.time(),
        ))
        finished = jobs.c.status.in_(("succeeded", "failed"))
        newest = select(jobs.c.id).where(finished).order_by(jobs.c.finished_at.desc()).limit(MAX_KEPT)
        connection.execute(delete(jobs).where(finished, jobs.c.id.not_in(newest)))
    return job_id


def get(job_id: str) -> dict | None:
    with db.engine().connect() as connection:
        row = connection.execute(select(jobs).where(jobs.c.id == job_id)).mappings().first()
    if row is None:
        return None
    job = dict(row)
    job["request"] = json.loads(job.pop("request_json"))
    result = job.pop("result_json")
    job["result"] = json.loads(result) if result is not None else None
    return job


def claim() -> dict | None:
    """Take the oldest queued job, or return None. Safe with concurrent workers."""
    now = time.time()
    abandoned = (jobs.c.status == "running") & (jobs.c.started_at < now - LEASE_SECONDS)
    with db.engine().begin() as connection:
        connection.execute(
            update(jobs).where(abandoned, jobs.c.attempts >= MAX_ATTEMPTS)
            .values(status="failed", error="The job was interrupted too many times.", finished_at=now)
        )
        connection.execute(update(jobs).where(abandoned).values(status="queued"))
        # On PostgreSQL, SKIP LOCKED makes other workers pass over this row
        # instead of waiting for it. SQLite ignores the clause; there the
        # status check in the UPDATE below stops a second claim.
        job_id = connection.scalar(
            select(jobs.c.id).where(jobs.c.status == "queued").order_by(jobs.c.created_at)
            .limit(1).with_for_update(skip_locked=True)
        )
        if job_id is None:
            return None
        claimed = connection.execute(
            update(jobs).where(jobs.c.id == job_id, jobs.c.status == "queued")
            .values(status="running", started_at=now, attempts=jobs.c.attempts + 1)
        )
        if claimed.rowcount != 1:
            return None
    return get(job_id)


def finish(job_id: str, *, result: dict | None = None, error: str | None = None) -> None:
    with db.engine().begin() as connection:
        connection.execute(update(jobs).where(jobs.c.id == job_id).values(
            status="failed" if error else "succeeded",
            result_json=json.dumps(result) if result is not None else None,
            error=error,
            finished_at=time.time(),
        ))
