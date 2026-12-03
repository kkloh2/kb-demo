"""Spaces (ported from Doc Hub): space, its documents and their versions, and metadata fields and values
on the space or on one document. The Spaces system itself (its root, levels, roles) is synced from
catalog.py at start-up.

Revision ID: 0006
Revises: 0005
Created: 2026-12-01 17:47:19.683071
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('space',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('node_id')
    )
    op.create_table('space_document',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('space_id', sa.Uuid(), nullable=False),
    sa.Column('folder', sa.String(length=512), nullable=False),
    sa.Column('filename', sa.String(length=256), nullable=False),
    sa.Column('content_type', sa.String(length=128), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('storage_path', sa.String(length=512), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('maker_id', sa.Integer(), nullable=True),
    sa.Column('latest_approval_request_id', sa.Uuid(), nullable=True),
    sa.Column('submitted_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('approved_version', sa.Integer(), nullable=True),
    sa.Column('deleted_by_id', sa.Integer(), nullable=True),
    sa.Column('deleted_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("status IN ('draft', 'pending_approval', 'changes_requested', 'approved', 'rejected')", name='ck_space_document_status'),
    sa.ForeignKeyConstraint(['deleted_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['maker_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['space_id'], ['space.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('space_document', schema=None) as batch_op:
        batch_op.create_index('ix_space_document_place', ['space_id', 'folder', 'filename'], unique=False)
        batch_op.create_index('ix_space_document_space_status', ['space_id', 'status'], unique=False)

    op.create_table('space_document_version',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('filename', sa.String(length=256), nullable=False),
    sa.Column('content_type', sa.String(length=128), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('storage_path', sa.String(length=512), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
    sa.Column('approval_request_id', sa.Uuid(), nullable=True),
    sa.Column('restored_from', sa.Integer(), nullable=True),
    sa.Column('metadata_snapshot', sa.JSON(), nullable=True),
    sa.Column('submitted_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('superseded_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('discarded_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('discarded_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("status IN ('draft', 'pending_approval', 'changes_requested', 'approved', 'rejected')", name='ck_space_document_version_status'),
    sa.ForeignKeyConstraint(['discarded_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['document_id'], ['space_document.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('document_id', 'number', name='uq_space_document_version_number')
    )
    op.create_table('space_metadata_field',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('space_id', sa.Uuid(), nullable=True),
    sa.Column('document_id', sa.Uuid(), nullable=True),
    sa.Column('key', sa.String(length=64), nullable=False),
    sa.Column('label', sa.String(length=64), nullable=False),
    sa.Column('overridable', sa.Boolean(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint('(space_id IS NULL) <> (document_id IS NULL)', name='ck_space_metadata_field_one_target'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['document_id'], ['space_document.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['space_id'], ['space.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('document_id', 'key', name='uq_space_metadata_field_document_key'),
    sa.UniqueConstraint('space_id', 'key', name='uq_space_metadata_field_space_key')
    )
    op.create_table('space_metadata_value',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('field_id', sa.Uuid(), nullable=False),
    sa.Column('space_id', sa.Uuid(), nullable=True),
    sa.Column('document_id', sa.Uuid(), nullable=True),
    sa.Column('value', sa.Text(), nullable=True),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('frozen', sa.Boolean(), nullable=False),
    sa.Column('set_by_id', sa.Integer(), nullable=True),
    sa.Column('set_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("source IN ('OWNER', 'MAKER', 'LLM', 'INHERITED')", name='ck_space_metadata_value_source'),
    sa.CheckConstraint('(space_id IS NULL) <> (document_id IS NULL)', name='ck_space_metadata_value_one_target'),
    sa.ForeignKeyConstraint(['document_id'], ['space_document.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['field_id'], ['space_metadata_field.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['set_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['space_id'], ['space.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('field_id', 'document_id', name='uq_space_metadata_value_field_document'),
    sa.UniqueConstraint('field_id', 'space_id', name='uq_space_metadata_value_field_space')
    )
    with op.batch_alter_table('space_metadata_value', schema=None) as batch_op:
        batch_op.create_index('ix_space_metadata_value_document', ['document_id'], unique=False)
        batch_op.create_index('ix_space_metadata_value_field_value', ['field_id', 'value'], unique=False)

    with op.batch_alter_table('kb_approval_file', schema=None) as batch_op:
        batch_op.alter_column('content',
               existing_type=sa.BLOB(),
               nullable=False)



def downgrade() -> None:
    with op.batch_alter_table('kb_approval_file', schema=None) as batch_op:
        batch_op.alter_column('content',
               existing_type=sa.BLOB(),
               nullable=True)

    with op.batch_alter_table('space_metadata_value', schema=None) as batch_op:
        batch_op.drop_index('ix_space_metadata_value_field_value')
        batch_op.drop_index('ix_space_metadata_value_document')

    op.drop_table('space_metadata_value')
    op.drop_table('space_metadata_field')
    op.drop_table('space_document_version')
    with op.batch_alter_table('space_document', schema=None) as batch_op:
        batch_op.drop_index('ix_space_document_space_status')
        batch_op.drop_index('ix_space_document_place')

    op.drop_table('space_document')
    op.drop_table('space')
