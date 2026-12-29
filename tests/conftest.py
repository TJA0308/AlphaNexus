"""Run the suite on PostgreSQL as well: TEST_DATABASE_URL=postgresql://... pytest"""

import os

import pytest
from sqlalchemy import delete

from alphanexus import db


@pytest.fixture(autouse=True)
def database(monkeypatch, request):
    url = os.getenv("TEST_DATABASE_URL")
    # Never let a developer's own DATABASE_URL receive test rows.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    if not url:
        return
    if request.node.get_closest_marker("sqlite_only"):
        pytest.skip("exercises SQLite itself")
    monkeypatch.setenv("DATABASE_URL", url)
    with db.engine().begin() as connection:
        for table in reversed(db.metadata.sorted_tables):
            connection.execute(delete(table))
