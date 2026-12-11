"""Streamed answer runs: each Conversation keeps its latest run and that run's events.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply the revision. Stream events are a replay buffer, so existing ones are discarded."""
    op.create_table(
        "stream_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("answer_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "running",
                "completed",
                "failed",
                name="status",
                native_enum=False,
                create_constraint=True,
            ),
            server_default="running",
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'failed') = (error IS NOT NULL)",
            name=op.f("ck_stream_runs_error_iff_failed"),
        ),
        sa.CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)",
            name=op.f("ck_stream_runs_finished_at_iff_not_running"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_stream_runs_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stream_runs")),
    )
    op.create_index(
        op.f("ix_stream_runs_conversation_id"), "stream_runs", ["conversation_id"], unique=False
    )
    op.create_index(
        "uq_stream_runs_running_conversation_id",
        "stream_runs",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.execute("DELETE FROM stream_events")
    op.drop_index(op.f("ix_stream_events_conversation_id"), table_name="stream_events")
    op.drop_constraint(
        op.f("fk_stream_events_conversation_id_conversations"),
        "stream_events",
        type_="foreignkey",
    )
    op.drop_column("stream_events", "conversation_id")
    op.create_foreign_key(
        op.f("fk_stream_events_run_id_stream_runs"),
        "stream_events",
        "stream_runs",
        ["run_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    """Revert the revision; stream events are discarded."""
    op.execute("DELETE FROM stream_events")
    op.drop_constraint(
        op.f("fk_stream_events_run_id_stream_runs"), "stream_events", type_="foreignkey"
    )
    op.add_column("stream_events", sa.Column("conversation_id", sa.Uuid(), nullable=False))
    op.create_foreign_key(
        op.f("fk_stream_events_conversation_id_conversations"),
        "stream_events",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        op.f("ix_stream_events_conversation_id"), "stream_events", ["conversation_id"], unique=False
    )
    op.drop_index(
        "uq_stream_runs_running_conversation_id",
        table_name="stream_runs",
        postgresql_where=sa.text("status = 'running'"),
    )
    op.drop_index(op.f("ix_stream_runs_conversation_id"), table_name="stream_runs")
    op.drop_table("stream_runs")
