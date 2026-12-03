"""Approvals (stage 2 of the Spaces port): approval_request (one per submission, continues through
rounds while changes are requested), approval_task (one per round) and approval_decision. The
Approvals system itself (its root and USER role) is synced from catalog.py at start-up.

Revision ID: 0007
Revises: 0006
Created: 2026-12-02 11:23:53.180102
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('approval_request',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=64), nullable=False),
    sa.Column('subject_id', sa.String(length=64), nullable=False),
    sa.Column('subject_version', sa.Integer(), nullable=True),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=256), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('round', sa.Integer(), nullable=False),
    sa.Column('maker_id', sa.Integer(), nullable=True),
    sa.Column('submitted_by_id', sa.Integer(), nullable=True),
    sa.Column('submitted_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('completed_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("status IN ('PENDING', 'CHANGES_REQUESTED', 'APPROVED', 'REJECTED', 'CANCELLED')", name='ck_approval_request_status'),
    sa.ForeignKeyConstraint(['maker_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['submitted_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('approval_request', schema=None) as batch_op:
        batch_op.create_index('ix_approval_request_subject', ['kind', 'subject_id'], unique=False)

    op.create_table('approval_task',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('request_id', sa.Uuid(), nullable=False),
    sa.Column('round', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=128), nullable=False),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('permission', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('outcome', sa.String(length=24), nullable=True),
    sa.Column('submitted_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('completed_at', app.db.base.UTCDateTime(), nullable=True),
    sa.CheckConstraint("status IN ('OPEN', 'CLOSED')", name='ck_approval_task_status'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['request_id'], ['approval_request.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['submitted_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('approval_task', schema=None) as batch_op:
        batch_op.create_index('ix_approval_task_open', ['status', 'node_id'], unique=False)
        batch_op.create_index('ix_approval_task_request', ['request_id', 'round'], unique=False)

    op.create_table('approval_decision',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('task_id', sa.Uuid(), nullable=False),
    sa.Column('request_id', sa.Uuid(), nullable=False),
    sa.Column('round', sa.Integer(), nullable=False),
    sa.Column('decision', sa.String(length=24), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('decided_by_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("decision IN ('APPROVED', 'REJECTED', 'CHANGES_REQUESTED')", name='ck_approval_decision_decision'),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['request_id'], ['approval_request.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['task_id'], ['approval_task.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('task_id')
    )
    with op.batch_alter_table('approval_decision', schema=None) as batch_op:
        batch_op.create_index('ix_approval_decision_request', ['request_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('approval_decision', schema=None) as batch_op:
        batch_op.drop_index('ix_approval_decision_request')

    op.drop_table('approval_decision')
    with op.batch_alter_table('approval_task', schema=None) as batch_op:
        batch_op.drop_index('ix_approval_task_request')
        batch_op.drop_index('ix_approval_task_open')

    op.drop_table('approval_task')
    with op.batch_alter_table('approval_request', schema=None) as batch_op:
        batch_op.drop_index('ix_approval_request_subject')

    op.drop_table('approval_request')
