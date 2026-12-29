"""Alembic environment. `alphanexus.db.engine` supplies the open connection."""

from alembic import context
from sqlalchemy import text

from alphanexus.db import metadata

connection = context.config.attributes["connection"]
if connection.dialect.name == "postgresql":
    # The API and the worker may start together; only one may migrate at a time.
    # The lock is released when the surrounding transaction ends.
    connection.execute(text("SELECT pg_advisory_xact_lock(727274)"))

context.configure(connection=connection, target_metadata=metadata)
with context.begin_transaction():
    context.run_migrations()
