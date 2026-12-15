"""marketplace: spaces and business domains published as products, and subscriptions to them

    mkt_listing              a space or business domain in the Marketplace (published or not)
    mkt_listing_version      a version its owner declared and submitted for approval
    mkt_subscription         someone's subscription to a listing (a record only)

Revision ID: 0003
Revises: 0002
Created: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('mkt_listing',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('space_id', sa.Uuid(), nullable=True),
    sa.Column('business_domain_id', sa.Uuid(), nullable=True),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('published_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('unpublished_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('unpublished_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("(kind = 'KNOWLEDGE' AND space_id IS NOT NULL AND business_domain_id IS NULL) OR (kind = 'DATA' AND business_domain_id IS NOT NULL AND space_id IS NULL)", name='ck_mkt_listing_item'),
    sa.CheckConstraint("kind IN ('DATA', 'KNOWLEDGE')", name='ck_mkt_listing_kind'),
    sa.CheckConstraint("status IN ('PUBLISHED', 'UNPUBLISHED')", name='ck_mkt_listing_status'),
    sa.ForeignKeyConstraint(['business_domain_id'], ['business_domain.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['space_id'], ['space.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['unpublished_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_domain_id'),
    sa.UniqueConstraint('space_id')
    )
    with op.batch_alter_table('mkt_listing', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_mkt_listing_node_id'), ['node_id'], unique=False)

    op.create_table('mkt_listing_version',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('listing_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.String(length=64), nullable=False),
    sa.Column('notes', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('submitted_by_id', sa.Integer(), nullable=True),
    sa.Column('submitted_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('decided_by_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('approval_request_id', sa.Uuid(), nullable=True),
    sa.CheckConstraint("status IN ('PENDING', 'CHANGES_REQUESTED', 'APPROVED', 'REJECTED', 'WITHDRAWN')", name='ck_mkt_listing_version_status'),
    sa.CheckConstraint('length(notes) <= 500', name='ck_mkt_listing_version_notes'),
    sa.ForeignKeyConstraint(['approval_request_id'], ['approval_request.id'], ),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['listing_id'], ['mkt_listing.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['submitted_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('mkt_listing_version', schema=None) as batch_op:
        batch_op.create_index('ix_mkt_listing_version_listing', ['listing_id', 'submitted_at'], unique=False)

    op.create_table('mkt_subscription',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('listing_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('version', sa.String(length=64), nullable=False),
    sa.Column('requested_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('decided_by_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('end_reason', sa.String(length=16), nullable=True),
    sa.Column('ended_by_id', sa.Integer(), nullable=True),
    sa.Column('ended_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('approval_request_id', sa.Uuid(), nullable=True),
    sa.CheckConstraint("end_reason IS NULL OR end_reason IN ('CANCELLED', 'REVOKED', 'UNPUBLISHED')", name='ck_mkt_subscription_end_reason'),
    sa.CheckConstraint("status IN ('PENDING', 'CHANGES_REQUESTED', 'APPROVED', 'REJECTED', 'CANCELLED', 'ENDED')", name='ck_mkt_subscription_status'),
    sa.CheckConstraint('length(reason) <= 500', name='ck_mkt_subscription_reason'),
    sa.ForeignKeyConstraint(['approval_request_id'], ['approval_request.id'], ),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['ended_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['listing_id'], ['mkt_listing.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('mkt_subscription', schema=None) as batch_op:
        batch_op.create_index('ix_mkt_subscription_listing', ['listing_id', 'status'], unique=False)
        batch_op.create_index('ix_mkt_subscription_user', ['user_id', 'requested_at'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('mkt_subscription', schema=None) as batch_op:
        batch_op.drop_index('ix_mkt_subscription_user')
        batch_op.drop_index('ix_mkt_subscription_listing')

    op.drop_table('mkt_subscription')
    with op.batch_alter_table('mkt_listing_version', schema=None) as batch_op:
        batch_op.drop_index('ix_mkt_listing_version_listing')

    op.drop_table('mkt_listing_version')
    with op.batch_alter_table('mkt_listing', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_mkt_listing_node_id'))

    op.drop_table('mkt_listing')
