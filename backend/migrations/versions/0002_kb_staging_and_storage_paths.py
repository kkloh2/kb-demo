"""Knowledge bases get a staging path (local; the sync writes only there) and a storage base (the
final place: a folder, s3:// or hdfs://). Existing knowledge bases get the defaults: the first
allowed root of each + the knowledge base's id (their files are downloaded again on the next sync).

Revision ID: 0002
Revises: 0001
Created: 2026-11-27 09:06:02.999614
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _roots() -> tuple[str, str]:
    """The first allowed staging and storage roots, as the app's settings say at migration time."""
    from app.core.config import BACKEND_DIR, get_settings

    s = get_settings()
    default = BACKEND_DIR / "data" / "knowledge-bases"
    staging = (s.knowledge_base_staging_roots or [str(default / "staging")])[0]
    storage = (s.knowledge_base_storage_roots or [str(default / "storage")])[0]
    return staging.rstrip("/"), storage.rstrip("/")


def upgrade() -> None:
    with op.batch_alter_table('knowledge_base', schema=None) as batch_op:
        batch_op.add_column(sa.Column('staging_path', sa.String(length=1024), nullable=True))
        batch_op.add_column(sa.Column('storage_base', sa.String(length=1024), nullable=True))

    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id FROM knowledge_base")).fetchall()
    if rows:
        staging, storage = _roots()
        for (raw,) in rows:
            kb_id = str(raw if isinstance(raw, uuid.UUID) else uuid.UUID(str(raw)))
            bind.execute(sa.text("UPDATE knowledge_base SET staging_path = :st, storage_base = :sb WHERE id = :id"),
                         {"st": f"{staging}/{kb_id}", "sb": f"{storage}/{kb_id}", "id": raw})

    with op.batch_alter_table('knowledge_base', schema=None) as batch_op:
        batch_op.alter_column('staging_path', existing_type=sa.String(length=1024), nullable=False)
        batch_op.alter_column('storage_base', existing_type=sa.String(length=1024), nullable=False)
        batch_op.create_unique_constraint('uq_kb_staging_path', ['staging_path'])
        batch_op.create_unique_constraint('uq_kb_storage_base', ['storage_base'])


def downgrade() -> None:
    with op.batch_alter_table('knowledge_base', schema=None) as batch_op:
        batch_op.drop_constraint('uq_kb_storage_base', type_='unique')
        batch_op.drop_constraint('uq_kb_staging_path', type_='unique')
        batch_op.drop_column('storage_base')
        batch_op.drop_column('staging_path')
