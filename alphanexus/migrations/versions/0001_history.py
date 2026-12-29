"""Run history and experiment snapshots.

Databases created before Alembic already hold these tables, so creation skips
whatever exists and leaves their rows alone.
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.Column("ticker", sa.Text, nullable=False),
        sa.Column("strategy", sa.Text, nullable=False),
        sa.Column("start_date", sa.Text, nullable=False),
        sa.Column("end_date", sa.Text, nullable=False),
        sa.Column("interval", sa.Text, nullable=False),
        sa.Column("total_return", sa.Float(53), nullable=False),
        sa.Column("benchmark_return", sa.Float(53), nullable=False),
        sa.Column("sharpe_ratio", sa.Float(53), nullable=False),
        sa.Column("max_drawdown", sa.Float(53), nullable=False),
        sa.Column("trade_count", sa.Integer, nullable=False),
        sqlite_autoincrement=True,
        if_not_exists=True,
    )
    op.create_table(
        "experiments",
        sa.Column("run_id", sa.Integer, sa.ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True,
                  autoincrement=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("experiments")
    op.drop_table("runs")
