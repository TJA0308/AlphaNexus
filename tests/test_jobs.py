"""The background job queue, its HTTP endpoints and the observability hooks."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from alphanexus import db, jobs
from api.limits import BacktestLimiter
from api.main import app
from api.worker import run_next
from benchmarks.scenarios import load_fixture


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "jobs.db"))
    monkeypatch.setattr("api.main.fetch_prices", lambda *_args: load_fixture("cyclical"))
    app.state.backtest_limiter = BacktestLimiter()
    return TestClient(app)


def walk_forward_request(**overrides) -> dict:
    return {
        "ticker": "AAPL", "start": "2022-01-01", "end": "2023-12-31",
        "grid": [{"fast_window": 5, "slow_window": 20}, {"fast_window": 10, "slow_window": 40}],
        "train_bars": 120, "test_bars": 30, **overrides,
    }


def test_a_submitted_job_is_queued_then_run_by_the_worker(client):
    accepted = client.post("/walk-forward/jobs", json=walk_forward_request())
    assert accepted.status_code == 202
    location = accepted.headers["Location"]
    assert client.get(location).json()["status"] == "queued"

    assert run_next()

    job = client.get(location).json()
    assert job["status"] == "succeeded"
    # The job returns exactly what the direct endpoint returns.
    assert job["result"] == client.post("/walk-forward", json=walk_forward_request()).json()
    assert not run_next()


def test_bad_settings_are_rejected_before_queueing(client):
    response = client.post("/walk-forward/jobs", json=walk_forward_request(start="2024-01-01", end="2023-01-01"))
    assert response.status_code == 400
    assert not run_next()


def test_a_failure_while_running_is_reported_on_the_job(client, monkeypatch):
    monkeypatch.setattr("api.main.fetch_prices", lambda *_args: load_fixture("cyclical").iloc[:50])
    location = client.post("/walk-forward/jobs", json=walk_forward_request()).headers["Location"]
    run_next()
    job = client.get(location).json()
    assert job["status"] == "failed"
    assert "full window" in job["error"]


def test_an_unexpected_crash_does_not_leak_details(client, monkeypatch):
    def crash(*_args):
        raise KeyError("secret internals")

    monkeypatch.setattr("api.main.fetch_prices", crash)
    location = client.post("/walk-forward/jobs", json=walk_forward_request()).headers["Location"]
    run_next()
    assert client.get(location).json()["error"] == "The job failed unexpectedly."


def test_unknown_job_is_404_and_a_full_queue_is_503(client, monkeypatch):
    assert client.get("/jobs/nope").status_code == 404
    monkeypatch.setattr(jobs, "MAX_PENDING", 1)
    assert client.post("/walk-forward/jobs", json=walk_forward_request()).status_code == 202
    full = client.post("/walk-forward/jobs", json=walk_forward_request())
    assert full.status_code == 503
    assert full.headers["Retry-After"] == "10"


def test_each_job_is_claimed_by_only_one_worker(client):
    submitted = {jobs.submit({}) for _ in range(8)}
    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = [job["id"] for job in pool.map(lambda _: jobs.claim(), range(16)) if job]
    assert sorted(claimed) == sorted(submitted)


def test_a_job_abandoned_by_its_worker_is_retried_then_failed(client, monkeypatch):
    job_id = jobs.submit({})
    monkeypatch.setattr(jobs, "LEASE_SECONDS", -1)  # every running job looks abandoned
    for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
        assert jobs.claim()["attempts"] == attempt
    assert jobs.claim() is None
    assert jobs.get(job_id)["status"] == "failed"


def test_requests_carry_an_id_and_are_counted(client):
    assert client.get("/ready").json() == {"status": "ready"}
    assert client.get("/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"] == "abc-123"
    # Anything that could forge a log line is replaced.
    assert client.get("/health", headers={"X-Request-ID": 'a"b'}).headers["X-Request-ID"] != 'a"b'
    client.get("/jobs/some-id")
    body = client.get("/metrics").text
    assert 'route="/jobs/{job_id}"' in body and "some-id" not in body


def test_hosted_postgres_urls_name_the_driver(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pw@host/name")
    assert db.database_url() == "postgresql+psycopg://user:pw@host/name"
