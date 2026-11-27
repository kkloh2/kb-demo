"""Knowledge bases no longer sync when they're created: a new one starts as NEW (shown as "Not
synced") until its first sync. Existing knowledge bases keep their status. Earlier runs started by
creating a knowledge base keep their CREATE trigger.

Revision ID: 0003
Revises: 0002
Created: 2026-11-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('knowledge_base') as batch:
        batch.drop_constraint('ck_kb_status', type_='check')
        batch.create_check_constraint('ck_kb_status', "sync_status IN ('NEW', 'SYNCING', 'READY', 'PARTIAL', 'FAILED')")


def downgrade() -> None:
    op.execute("UPDATE knowledge_base SET sync_status = 'READY' WHERE sync_status = 'NEW'")
    with op.batch_alter_table('knowledge_base') as batch:
        batch.drop_constraint('ck_kb_status', type_='check')
        batch.create_check_constraint('ck_kb_status', "sync_status IN ('SYNCING', 'READY', 'PARTIAL', 'FAILED')")
