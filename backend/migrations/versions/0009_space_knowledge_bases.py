"""Spaces revamp: space_knowledge_base, the knowledge bases each space's owners connect (read-only
in the space; opening one still needs access to the knowledge base). The EVERYONE group's USER role
on Spaces and Knowledge bases (so everyone sees both in the navigation) is given at start-up by
app.users.seed, not here.

Revision ID: 0009
Revises: 0008
Created: 2026-12-02 18:46:43.174225
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('space_knowledge_base',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('space_id', sa.Uuid(), nullable=False),
    sa.Column('kb_id', sa.Uuid(), nullable=False),
    sa.Column('connected_by_id', sa.Integer(), nullable=True),
    sa.Column('connected_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['connected_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['kb_id'], ['knowledge_base.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['space_id'], ['space.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('space_id', 'kb_id', name='uq_space_knowledge_base')
    )
    with op.batch_alter_table('space_knowledge_base', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_space_knowledge_base_kb_id'), ['kb_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_space_knowledge_base_space_id'), ['space_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('space_knowledge_base', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_space_knowledge_base_space_id'))
        batch_op.drop_index(batch_op.f('ix_space_knowledge_base_kb_id'))

    op.drop_table('space_knowledge_base')
