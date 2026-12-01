"""Knowledge bases' approval evidence: the files themselves, kept in the database (required when a
knowledge base is created; existing knowledge bases start with none).

Revision ID: 0005
Revises: 0004
Created: 2026-12-01 17:16:09.402523
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('kb_approval_file',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('kb_id', sa.Uuid(), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('content_type', sa.String(length=128), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
    sa.Column('uploaded_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['kb_id'], ['knowledge_base.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('kb_approval_file', schema=None) as batch_op:
        batch_op.create_index('ix_kb_approval_file_kb', ['kb_id', 'uploaded_at'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('kb_approval_file', schema=None) as batch_op:
        batch_op.drop_index('ix_kb_approval_file_kb')

    op.drop_table('kb_approval_file')
