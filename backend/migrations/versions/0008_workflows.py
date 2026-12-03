"""Workflows (stage 3 of the Spaces port): workflow_definition, workflow_version, workflow_binding,
workflow_instance and step_instance; approval requests run on a workflow instance, and each task
belongs to a review step and names who decides it (role_code at the node, optionally group_id)
instead of a fixed permission. Spaces' default flow (SPACES.DOCUMENT_APPROVAL) is created the first
time it's needed.

Revision ID: 0008
Revises: 0007
Created: 2026-12-02 11:39:30.374950
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0008'
down_revision: str | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('workflow_definition',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=128), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('kind', sa.String(length=64), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    with op.batch_alter_table('workflow_definition', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_workflow_definition_kind'), ['kind'], unique=False)

    op.create_table('workflow_version',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('workflow_definition_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('definition', sa.JSON(), nullable=False),
    sa.Column('published_by_id', sa.Integer(), nullable=True),
    sa.Column('published_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['published_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workflow_definition_id'], ['workflow_definition.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workflow_definition_id', 'version', name='uq_workflow_version_number')
    )
    op.create_table('workflow_binding',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=64), nullable=False),
    sa.Column('workflow_definition_id', sa.Uuid(), nullable=False),
    sa.Column('bound_by_id', sa.Integer(), nullable=True),
    sa.Column('bound_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['bound_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['workflow_definition_id'], ['workflow_definition.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('node_id', 'kind', name='uq_workflow_binding_node_kind')
    )
    op.create_table('workflow_instance',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('workflow_version_id', sa.Uuid(), nullable=False),
    sa.Column('subject_type', sa.String(length=64), nullable=False),
    sa.Column('subject_id', sa.String(length=64), nullable=False),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('round', sa.Integer(), nullable=False),
    sa.Column('current_step', sa.String(length=64), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('outcome', sa.String(length=32), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("status IN ('RUNNING', 'COMPLETED', 'CANCELLED')", name='ck_workflow_instance_status'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['workflow_version_id'], ['workflow_version.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('workflow_instance', schema=None) as batch_op:
        batch_op.create_index('ix_workflow_instance_subject', ['subject_type', 'subject_id'], unique=False)

    op.create_table('step_instance',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('workflow_instance_id', sa.Uuid(), nullable=False),
    sa.Column('round', sa.Integer(), nullable=False),
    sa.Column('step_id', sa.String(length=64), nullable=False),
    sa.Column('step_type', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('outcome', sa.String(length=32), nullable=True),
    sa.Column('detail', sa.JSON(), nullable=False),
    sa.Column('started_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('completed_at', app.db.base.UTCDateTime(), nullable=True),
    sa.CheckConstraint("status IN ('ACTIVE', 'COMPLETED', 'CANCELLED')", name='ck_step_instance_status'),
    sa.ForeignKeyConstraint(['workflow_instance_id'], ['workflow_instance.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workflow_instance_id', 'round', 'step_id', name='uq_step_instance_round_step')
    )
    open_requests = op.get_bind().execute(sa.text(
        "SELECT count(*) FROM approval_request WHERE status IN ('PENDING', 'CHANGES_REQUESTED')")).scalar()
    if open_requests:
        raise RuntimeError(f"{open_requests} approval request(s) are still open from before workflows. "
                           "Decide or withdraw them first, then run this migration again.")
    with op.batch_alter_table('approval_request', schema=None) as batch_op:
        batch_op.add_column(sa.Column('last_submitted_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('last_submitted_at', app.db.base.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column('workflow_instance_id', sa.Uuid(), nullable=True))
        batch_op.create_foreign_key('fk_approval_request_workflow_instance_id', 'workflow_instance',
                                    ['workflow_instance_id'], ['id'])
        batch_op.create_foreign_key('fk_approval_request_last_submitted_by_id', 'users', ['last_submitted_by_id'],
                                    ['id'], ondelete='RESTRICT')
    with op.batch_alter_table('approval_task', schema=None) as batch_op:
        batch_op.add_column(sa.Column('step_instance_id', sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column('role_code', sa.String(length=32), nullable=False, server_default='CHECKER'))
        batch_op.add_column(sa.Column('group_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_approval_task_step_instance_id', 'step_instance', ['step_instance_id'], ['id'])
        batch_op.create_foreign_key('fk_approval_task_group_id', 'user_group', ['group_id'], ['id'])
        batch_op.drop_column('permission')


def downgrade() -> None:
    with op.batch_alter_table('approval_task', schema=None) as batch_op:
        batch_op.add_column(sa.Column('permission', sa.VARCHAR(length=64), nullable=False,
                                      server_default='spaces.document.approve'))
        batch_op.drop_constraint('fk_approval_task_group_id', type_='foreignkey')
        batch_op.drop_constraint('fk_approval_task_step_instance_id', type_='foreignkey')
        batch_op.drop_column('group_id')
        batch_op.drop_column('role_code')
        batch_op.drop_column('step_instance_id')
    with op.batch_alter_table('approval_request', schema=None) as batch_op:
        batch_op.drop_constraint('fk_approval_request_last_submitted_by_id', type_='foreignkey')
        batch_op.drop_constraint('fk_approval_request_workflow_instance_id', type_='foreignkey')
        batch_op.drop_column('workflow_instance_id')
        batch_op.drop_column('last_submitted_at')
        batch_op.drop_column('last_submitted_by_id')
    op.drop_table('step_instance')
    with op.batch_alter_table('workflow_instance', schema=None) as batch_op:
        batch_op.drop_index('ix_workflow_instance_subject')

    op.drop_table('workflow_instance')
    op.drop_table('workflow_binding')
    op.drop_table('workflow_version')
    with op.batch_alter_table('workflow_definition', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_workflow_definition_kind'))

    op.drop_table('workflow_definition')
