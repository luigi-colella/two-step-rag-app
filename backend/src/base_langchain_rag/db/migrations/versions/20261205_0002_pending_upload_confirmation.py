"""Pending uploads keep what confirming needs: the file size and the Document they replace.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply the revision. Pending uploads are short-lived, so existing ones are discarded."""
    op.execute("DELETE FROM pending_uploads")
    op.add_column("pending_uploads", sa.Column("size_bytes", sa.Integer(), nullable=False))
    op.add_column("pending_uploads", sa.Column("replaces_document_id", sa.Uuid(), nullable=True))
    op.create_check_constraint(
        op.f("ck_pending_uploads_size_bytes_positive"), "pending_uploads", "size_bytes > 0"
    )
    op.create_index(
        op.f("ix_pending_uploads_replaces_document_id"),
        "pending_uploads",
        ["replaces_document_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_pending_uploads_replaces_document_id_documents"),
        "pending_uploads",
        "documents",
        ["replaces_document_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Revert the revision."""
    op.drop_constraint(
        op.f("fk_pending_uploads_replaces_document_id_documents"),
        "pending_uploads",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_pending_uploads_replaces_document_id"), table_name="pending_uploads")
    op.drop_constraint(
        op.f("ck_pending_uploads_size_bytes_positive"), "pending_uploads", type_="check"
    )
    op.drop_column("pending_uploads", "replaces_document_id")
    op.drop_column("pending_uploads", "size_bytes")
