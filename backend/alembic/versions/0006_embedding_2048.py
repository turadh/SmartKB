"""Widen chunk embeddings from 1536 to 2048 dimensions.

Revision ID: 0006_embedding_2048
Revises: 0005_conversations
Create Date: 2026-11-27

Volcengine Ark's doubao-embedding-vision model returns 2048 floats.
The chunks table is still empty of vectors, so the column can change size.
"""

from __future__ import annotations

from alembic import op

revision = "0006_embedding_2048"
down_revision = "0005_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(2048)")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(1536)")
