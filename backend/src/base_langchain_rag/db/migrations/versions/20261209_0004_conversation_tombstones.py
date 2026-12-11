"""Deleted Conversations stay as tombstones: their deletion date, without a title (ADR-0036).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply the revision."""
    op.add_column(
        "conversations", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_conversations_title_cleared_when_deleted"),
        "conversations",
        "deleted_at IS NULL OR title = ''",
    )


def downgrade() -> None:
    """Revert the revision; deleted Conversations, which have no content left, are removed."""
    op.execute("DELETE FROM conversations WHERE deleted_at IS NOT NULL")
    op.drop_constraint(
        op.f("ck_conversations_title_cleared_when_deleted"), "conversations", type_="check"
    )
    op.drop_column("conversations", "deleted_at")
