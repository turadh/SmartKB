"""Library recycle, per-library retrieval settings, chunk versions, and index jobs.

Revision ID: 0010_stage_one
Revises: 0009_library_content
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_stage_one"
down_revision = "0009_library_content"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge_bases", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("knowledge_bases", sa.Column("top_k", sa.Integer(), nullable=True))
    op.add_column("knowledge_bases", sa.Column("chunk_size", sa.Integer(), nullable=True))
    op.add_column("knowledge_bases", sa.Column("chunk_overlap", sa.Integer(), nullable=True))
    op.add_column("knowledge_bases", sa.Column("similarity_min", sa.String(length=16), nullable=True))
    op.add_column("documents", sa.Column("search_version", sa.Integer(), nullable=True))
    with op.batch_alter_table("chunks") as batch:
        batch.add_column(sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("page", sa.Integer(), nullable=True))
        batch.drop_constraint("uq_chunks_document_position", type_="unique")
        batch.create_unique_constraint(
            "uq_chunks_document_version_position",
            ["document_id", "version_number", "position"],
        )
    op.create_table(
        "index_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_index_jobs_document_id", "index_jobs", ["document_id"])


def downgrade() -> None:
    op.drop_index("ix_index_jobs_document_id", table_name="index_jobs")
    op.drop_table("index_jobs")
    with op.batch_alter_table("chunks") as batch:
        batch.drop_constraint("uq_chunks_document_version_position", type_="unique")
        batch.create_unique_constraint("uq_chunks_document_position", ["document_id", "position"])
        batch.drop_column("page")
        batch.drop_column("version_number")
    op.drop_column("documents", "search_version")
    op.drop_column("knowledge_bases", "similarity_min")
    op.drop_column("knowledge_bases", "chunk_overlap")
    op.drop_column("knowledge_bases", "chunk_size")
    op.drop_column("knowledge_bases", "top_k")
    op.drop_column("knowledge_bases", "deleted_at")
