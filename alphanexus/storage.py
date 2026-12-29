"""Persistence for completed backtest runs (SQLite or PostgreSQL, see db.py).

On hosts with an ephemeral filesystem (e.g. Render's free tier) a SQLite file
is wiped on redeploy. Set DATABASE_URL to a PostgreSQL database to keep history.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import delete, exists, func, insert, select

from alphanexus import db
from alphanexus.db import experiments, runs
from alphanexus.experiments import canonical_json

HISTORY_MAX_RUNS = 1000
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024
MAX_HISTORY_BYTES = 128 * 1024 * 1024


def save_run(
    ticker: str,
    strategy: str,
    start_date: str,
    end_date: str,
    interval: str,
    metrics: dict[str, float | int],
    snapshot: dict | None = None,
) -> int:
    """Insert one completed backtest summary and return its new row id."""
    payload = canonical_json(snapshot) if snapshot is not None else None
    size = len(payload.encode("utf-8")) if payload is not None else 0
    if size > MAX_SNAPSHOT_BYTES:
        raise ValueError("experiment exceeds the 8 MiB save limit")
    with db.engine().begin() as connection:
        run_id = connection.execute(
            insert(runs).values(
                created_at=datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                ticker=ticker,
                strategy=strategy,
                start_date=start_date,
                end_date=end_date,
                interval=interval,
                total_return=float(metrics["total_return"]),
                benchmark_return=float(metrics["benchmark_return"]),
                sharpe_ratio=float(metrics["sharpe_ratio"]),
                max_drawdown=float(metrics["max_drawdown"]),
                trade_count=int(metrics["trade_count"]),
            )
        ).inserted_primary_key[0]
        if payload is not None:
            connection.execute(insert(experiments).values(run_id=run_id, snapshot_json=payload, size_bytes=size))
        # Trim in the same transaction as the insert, so a failed save changes
        # nothing and a successful one leaves history within its caps.
        newest = select(runs.c.id).order_by(runs.c.id.desc()).limit(HISTORY_MAX_RUNS)
        connection.execute(delete(runs).where(runs.c.id.not_in(newest)))
        retained = select(
            experiments.c.run_id,
            func.sum(experiments.c.size_bytes).over(order_by=experiments.c.run_id.desc()).label("bytes"),
        ).subquery()
        over_budget = select(retained.c.run_id).where(retained.c.bytes > MAX_HISTORY_BYTES)
        connection.execute(delete(runs).where(runs.c.id.in_(over_budget)))
        return int(run_id)


def recent_runs(limit: int = 20) -> list[dict]:
    """Return the most recent runs, newest first."""
    # The API validates this too, but SQLite reads a negative LIMIT as
    # unbounded, so any future caller must not be able to pass one through.
    limit = max(1, min(int(limit), 100))
    has_snapshot = exists().where(experiments.c.run_id == runs.c.id).label("has_snapshot")
    with db.engine().connect() as connection:
        rows = connection.execute(select(runs, has_snapshot).order_by(runs.c.id.desc()).limit(limit))
        return [dict(row) for row in rows.mappings()]


def get_experiment(run_id: int) -> dict | None:
    query = (
        select(runs.c.id, runs.c.created_at, experiments.c.snapshot_json)
        .select_from(runs.outerjoin(experiments))
        .where(runs.c.id == run_id)
    )
    with db.engine().connect() as connection:
        row = connection.execute(query).mappings().first()
    if row is None:
        return None
    return {
        "id": row["id"], "created_at": row["created_at"],
        "snapshot": json.loads(row["snapshot_json"]) if row["snapshot_json"] is not None else None,
    }
