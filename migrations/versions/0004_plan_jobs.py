"""Background planning jobs and their progress

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "plan_jobs",
        sa.Column("run_id", sa.String(40), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("command", JSONB()),
        sa.Column("snapshot", JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6)),
        _timestamp("created_at"),
        _timestamp("updated_at"),
    )
    op.create_index("ix_plan_jobs_user_id", "plan_jobs", ["user_id"])
    op.create_table(
        "plan_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(40),
            sa.ForeignKey("plan_jobs.run_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("step", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        _timestamp("created_at"),
    )
    op.create_index("ix_plan_events_run_id", "plan_events", ["run_id"])


def downgrade() -> None:
    op.drop_table("plan_events")
    op.drop_table("plan_jobs")
