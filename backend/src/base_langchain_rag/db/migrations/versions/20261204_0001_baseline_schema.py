"""Baseline schema: documents, pending uploads, chunks, record manager, conversations, jobs.

Revision ID: 0001
Revises:
Create Date: 2026-12-04 23:23:26.125231
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply the revision."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("front_matter", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("fingerprint_version", sa.SmallInteger(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "processing",
                "indexed",
                "failed",
                name="status",
                native_enum=False,
                create_constraint=True,
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("ingest_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "status_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (failure_reason IS NOT NULL)",
            name=op.f("ck_documents_failure_reason_iff_failed"),
        ),
        sa.CheckConstraint(
            "ingest_attempts >= 0", name=op.f("ck_documents_ingest_attempts_not_negative")
        ),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_documents_size_bytes_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("fingerprint", name=op.f("uq_documents_fingerprint")),
    )
    op.create_index(op.f("ix_documents_file_name"), "documents", ["file_name"], unique=False)
    op.create_index(op.f("ix_documents_status"), "documents", ["status"], unique=False)
    op.create_table(
        "job_runs",
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("queue", sa.Text(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("idempotency_key", name=op.f("pk_job_runs")),
    )
    op.create_index(
        "ix_job_runs_queue_completed_at", "job_runs", ["queue", "completed_at"], unique=False
    )
    op.create_table(
        "pending_uploads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pending_uploads")),
    )
    op.create_index(
        op.f("ix_pending_uploads_expires_at"), "pending_uploads", ["expires_at"], unique=False
    )
    op.create_table(
        "upsertion_record",
        sa.Column("uuid", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=True),
        sa.Column("namespace", sa.String(), nullable=False),
        sa.Column("group_id", sa.String(), nullable=True),
        sa.Column("updated_at", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("uuid", name=op.f("pk_upsertion_record")),
        sa.UniqueConstraint("key", "namespace", name="uix_key_namespace"),
    )
    op.create_index("ix_key_namespace", "upsertion_record", ["key", "namespace"], unique=False)
    op.create_index(
        op.f("ix_upsertion_record_group_id"), "upsertion_record", ["group_id"], unique=False
    )
    op.create_index(op.f("ix_upsertion_record_key"), "upsertion_record", ["key"], unique=False)
    op.create_index(
        op.f("ix_upsertion_record_namespace"), "upsertion_record", ["namespace"], unique=False
    )
    op.create_index(
        op.f("ix_upsertion_record_updated_at"), "upsertion_record", ["updated_at"], unique=False
    )
    op.create_index(op.f("ix_upsertion_record_uuid"), "upsertion_record", ["uuid"], unique=False)
    op.create_table(
        "chunks",
        sa.Column("langchain_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("content_tsv", postgresql.TSVECTOR(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("langchain_metadata", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_chunks_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("langchain_id", name=op.f("pk_chunks")),
    )
    op.create_index(
        "ix_chunks_content_tsv", "chunks", ["content_tsv"], unique=False, postgresql_using="gin"
    )
    op.create_index(op.f("ix_chunks_document_id"), "chunks", ["document_id"], unique=False)
    op.create_index(
        "ix_chunks_embedding",
        "chunks",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("question", "answer", name="kind", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "answer_status",
            sa.Enum(
                "supported",
                "unsupported",
                "not_found",
                name="answer_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=True,
        ),
        sa.Column("model_name", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(kind = 'answer') = (answer_status IS NOT NULL)",
            name=op.f("ck_messages_answer_status_iff_answer"),
        ),
        sa.CheckConstraint(
            "kind = 'answer' OR model_name IS NULL",
            name=op.f("ck_messages_model_name_only_on_answer"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_messages_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
    )
    op.create_index(
        op.f("ix_messages_conversation_id"), "messages", ["conversation_id"], unique=False
    )
    op.create_table(
        "stream_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("seq >= 0", name=op.f("ck_stream_events_seq_not_negative")),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_stream_events_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stream_events")),
        sa.UniqueConstraint("run_id", "seq", name=op.f("uq_stream_events_run_id_seq")),
    )
    op.create_index(
        op.f("ix_stream_events_conversation_id"), "stream_events", ["conversation_id"], unique=False
    )
    op.create_table(
        "citations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("marker", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("chunk_id", sa.Uuid(), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("heading_path", sa.Text(), nullable=True),
        sa.Column("document_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(document_id IS NULL) = (document_deleted_at IS NOT NULL)",
            name=op.f("ck_citations_deleted_at_iff_document_cleared"),
        ),
        sa.CheckConstraint(
            "document_id IS NOT NULL OR (excerpt IS NULL AND heading_path IS NULL)",
            name=op.f("ck_citations_no_excerpt_of_deleted_document"),
        ),
        sa.CheckConstraint("marker >= 1", name=op.f("ck_citations_marker_positive")),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], name=op.f("fk_citations_document_id_documents")
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_citations_message_id_messages"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_citations")),
        sa.UniqueConstraint("message_id", "marker", name=op.f("uq_citations_message_id_marker")),
    )
    op.create_index(op.f("ix_citations_document_id"), "citations", ["document_id"], unique=False)
    op.create_index(op.f("ix_citations_message_id"), "citations", ["message_id"], unique=False)


def downgrade() -> None:
    """Revert the revision. The vector extension stays: other schemas may use it."""
    op.drop_index(op.f("ix_citations_message_id"), table_name="citations")
    op.drop_index(op.f("ix_citations_document_id"), table_name="citations")
    op.drop_table("citations")
    op.drop_index(op.f("ix_stream_events_conversation_id"), table_name="stream_events")
    op.drop_table("stream_events")
    op.drop_index(op.f("ix_messages_conversation_id"), table_name="messages")
    op.drop_table("messages")
    op.drop_index(
        "ix_chunks_embedding",
        table_name="chunks",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.drop_index(op.f("ix_chunks_document_id"), table_name="chunks")
    op.drop_index("ix_chunks_content_tsv", table_name="chunks", postgresql_using="gin")
    op.drop_table("chunks")
    op.drop_index(op.f("ix_upsertion_record_uuid"), table_name="upsertion_record")
    op.drop_index(op.f("ix_upsertion_record_updated_at"), table_name="upsertion_record")
    op.drop_index(op.f("ix_upsertion_record_namespace"), table_name="upsertion_record")
    op.drop_index(op.f("ix_upsertion_record_key"), table_name="upsertion_record")
    op.drop_index(op.f("ix_upsertion_record_group_id"), table_name="upsertion_record")
    op.drop_index("ix_key_namespace", table_name="upsertion_record")
    op.drop_table("upsertion_record")
    op.drop_index(op.f("ix_pending_uploads_expires_at"), table_name="pending_uploads")
    op.drop_table("pending_uploads")
    op.drop_index("ix_job_runs_queue_completed_at", table_name="job_runs")
    op.drop_table("job_runs")
    op.drop_index(op.f("ix_documents_status"), table_name="documents")
    op.drop_index(op.f("ix_documents_file_name"), table_name="documents")
    op.drop_table("documents")
    op.drop_table("conversations")
