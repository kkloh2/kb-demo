"""The document checker's table: one row per check of an uploaded file or of a knowledge base's
synced file, with its result (score, grade, report, extracted markdown).

Revision ID: 0004
Revises: 0003
Created: 2026-12-01 16:52:58.613221
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('doc_check',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('source', sa.String(length=8), nullable=False),
    sa.Column('file_name', sa.String(length=512), nullable=False),
    sa.Column('file_type', sa.String(length=8), nullable=False),
    sa.Column('size', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=8), nullable=False),
    sa.Column('score', sa.Integer(), nullable=True),
    sa.Column('grade', sa.String(length=2), nullable=True),
    sa.Column('units', sa.Integer(), nullable=True),
    sa.Column('unit_name', sa.String(length=16), nullable=True),
    sa.Column('report', sa.Text(), nullable=True),
    sa.Column('markdown', sa.Text(), nullable=True),
    sa.Column('error', sa.String(length=1000), nullable=True),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('started_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('finished_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('kb_id', sa.Uuid(), nullable=True),
    sa.Column('item_id', sa.String(length=256), nullable=True),
    sa.Column('version_tag', sa.String(length=256), nullable=True),
    sa.CheckConstraint("(source = 'KB') = (kb_id IS NOT NULL AND item_id IS NOT NULL)", name='ck_doc_check_kb'),
    sa.CheckConstraint("source IN ('UPLOAD', 'KB')", name='ck_doc_check_source'),
    sa.CheckConstraint("status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED')", name='ck_doc_check_status'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['kb_id'], ['knowledge_base.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('kb_id', 'item_id', name='uq_doc_check_kb_item')
    )
    with op.batch_alter_table('doc_check', schema=None) as batch_op:
        batch_op.create_index('ix_doc_check_owner', ['created_by_id', 'created_at'], unique=False)
        batch_op.create_index('ix_doc_check_status', ['status', 'created_at'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('doc_check', schema=None) as batch_op:
        batch_op.drop_index('ix_doc_check_status')
        batch_op.drop_index('ix_doc_check_owner')

    op.drop_table('doc_check')
