import contextlib
import os
import sqlite3

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from alphanexus import db, storage


def sample_metrics(total_return: float) -> dict[str, float | int]:
    return {
        "total_return": total_return,
        "benchmark_return": 0.05,
        "sharpe_ratio": 1.2,
        "max_drawdown": -0.1,
        "trade_count": 3,
    }


def test_save_and_fetch_runs_returns_newest_first(tmp_path, monkeypatch):
    # Point storage at a throwaway database file for this test only.
    monkeypatch.setenv("DATABASE_PATH", os.path.join(tmp_path, "test_runs.db"))

    storage.save_run("AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(0.10))
    storage.save_run("MSFT", "rsi_mean_reversion", "2024-01-01", "2024-06-01", "1d", sample_metrics(0.20))

    runs = storage.recent_runs()

    assert len(runs) == 2
    # Newest run (MSFT) comes back first.
    assert runs[0]["ticker"] == "MSFT"
    assert runs[1]["ticker"] == "AAPL"
    assert runs[0]["total_return"] == 0.20
    assert runs[0]["trade_count"] == 3


def test_recent_runs_respects_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", os.path.join(tmp_path, "test_runs.db"))

    for _ in range(5):
        storage.save_run("AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(0.10))

    assert len(storage.recent_runs(limit=3)) == 3


def test_recent_runs_clamps_a_negative_limit(tmp_path, monkeypatch):
    # SQLite treats `LIMIT -1` as unbounded, so passing a negative limit
    # straight through would dump the whole table. The API validates this as
    # well; this asserts the storage layer is safe on its own.
    monkeypatch.setenv("DATABASE_PATH", os.path.join(tmp_path, "test_runs.db"))

    for _ in range(5):
        storage.save_run("AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(0.10))

    assert len(storage.recent_runs(limit=-1)) == 1
    assert len(storage.recent_runs(limit=0)) == 1


def test_recent_runs_caps_an_oversized_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", os.path.join(tmp_path, "test_runs.db"))

    for _ in range(3):
        storage.save_run("AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(0.10))

    # Fewer rows than the cap, so all three come back rather than erroring.
    assert len(storage.recent_runs(limit=10_000)) == 3


def test_history_retains_only_the_newest_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bounded.db"))
    monkeypatch.setattr(storage, "HISTORY_MAX_RUNS", 3)
    for index in range(7):
        saved_id = storage.save_run(
            "AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(index / 100)
        )

    runs = storage.recent_runs()
    assert [row["id"] for row in runs] == [saved_id, saved_id - 1, saved_id - 2]
    with db.engine().connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM runs")).scalar() == 3


@pytest.mark.sqlite_only
def test_a_database_from_before_alembic_is_upgraded_in_place(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    with contextlib.closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            """CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT,
               created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, ticker TEXT NOT NULL, strategy TEXT NOT NULL,
               start_date TEXT NOT NULL, end_date TEXT NOT NULL, interval TEXT NOT NULL,
               total_return REAL NOT NULL, benchmark_return REAL NOT NULL, sharpe_ratio REAL NOT NULL,
               max_drawdown REAL NOT NULL, trade_count INTEGER NOT NULL)"""
        )
        connection.execute(
            "INSERT INTO runs (ticker, strategy, start_date, end_date, interval, total_return,"
            " benchmark_return, sharpe_ratio, max_drawdown, trade_count)"
            " VALUES ('AAPL', 'sma_crossover', '2024-01-01', '2024-06-01', '1d', 0.1, 0, 0, 0, 1)"
        )

    (run,) = storage.recent_runs()

    assert run["ticker"] == "AAPL"
    assert storage.get_experiment(run["id"])["snapshot"] is None


@pytest.mark.sqlite_only
def test_snapshot_failure_rolls_back_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "atomic.db"))
    with db.engine().begin() as connection:
        connection.execute(text("""CREATE TRIGGER fail_snapshot BEFORE INSERT ON experiments
                                   BEGIN SELECT RAISE(ABORT, 'forced failure'); END"""))
    with pytest.raises(IntegrityError):
        storage.save_run("AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(.1), {"data": 1})
    assert storage.recent_runs() == []


def test_snapshot_retention_cascades_and_bounds_payload_bytes(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "retention.db"))
    monkeypatch.setattr(storage, "MAX_HISTORY_BYTES", 25)
    ids = [storage.save_run(
        "AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(.1), {"data": i},
    ) for i in range(4)]
    assert storage.get_experiment(ids[0]) is None
    assert [run["id"] for run in storage.recent_runs()] == ids[-1:-3:-1]
    with db.engine().connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM experiments")).scalar() == 2
        assert connection.execute(text("SELECT SUM(size_bytes) FROM experiments")).scalar() <= 25


def test_oversized_snapshot_is_not_partially_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "size.db"))
    monkeypatch.setattr(storage, "MAX_SNAPSHOT_BYTES", 5)
    with pytest.raises(ValueError, match="save limit"):
        storage.save_run("AAPL", "sma_crossover", "2024-01-01", "2024-06-01", "1d", sample_metrics(.1), {"data": 1})
    assert storage.recent_runs() == []
