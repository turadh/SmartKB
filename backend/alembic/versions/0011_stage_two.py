"""Retrieval traces, alerts, export history, delivery logs, notice fields, backup checksum.

Revision ID: 0011_stage_two
Revises: 0010_stage_one
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_stage_two"
down_revision = "0010_stage_one"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("category", sa.String(length=32), nullable=False, server_default="system"))
    op.add_column("notifications", sa.Column("priority", sa.String(length=16), nullable=False, server_default="normal"))
    op.add_column("notifications", sa.Column("link", sa.String(length=200), nullable=True))
    op.add_column("backups", sa.Column("checksum", sa.String(length=64), nullable=True))
    op.create_table(
        "retrieval_traces",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("message_id", sa.Integer(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rewrite", sa.String(length=300), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("reranker", sa.String(length=80), nullable=False),
        sa.Column("vector_count", sa.Integer(), nullable=False),
        sa.Column("keyword_count", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("message_id", name="uq_retrieval_traces_message"),
    )
    op.create_table(
        "alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("metric", sa.String(length=32), nullable=False),
        sa.Column("value", sa.String(length=32), nullable=False),
        sa.Column("threshold", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "export_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("detail", sa.String(length=300), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "delivery_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("detail", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("delivery_logs")
    op.drop_table("export_records")
    op.drop_table("alerts")
    op.drop_table("retrieval_traces")
    op.drop_column("backups", "checksum")
    op.drop_column("notifications", "link")
    op.drop_column("notifications", "priority")
    op.drop_column("notifications", "category")
