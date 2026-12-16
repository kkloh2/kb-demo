"""space document checks: the document checker also checks each version of a space's documents

    doc_check   new source SPACE: one row per space_document_version (space_version_id), checked
                again when a draft's file changes (version_tag holds the file's sha256)

Revision ID: 0004
Revises: 0003
Created: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _source_checks() -> list[str]:
    """The name(s) of doc_check's CHECK on `source` (the one listing 'UPLOAD'). Found by what it
    checks, not by name: a database whose tables weren't made by 0001 (e.g. from exported DDL)
    may call it something else, such as PostgreSQL's own doc_check_source_check."""
    checks = sa.inspect(op.get_bind()).get_check_constraints('doc_check')
    return [c['name'] for c in checks if c.get('name') and "'UPLOAD'" in str(c.get('sqltext', ''))]


def upgrade() -> None:
    old = _source_checks()
    with op.batch_alter_table('doc_check', schema=None) as batch_op:
        batch_op.add_column(sa.Column('space_version_id', sa.Uuid(), nullable=True))
        for name in old:
            batch_op.drop_constraint(name, type_='check')
        batch_op.create_check_constraint('ck_doc_check_source', "source IN ('UPLOAD', 'KB', 'SPACE')")
        batch_op.create_check_constraint('ck_doc_check_space', "(source = 'SPACE') = (space_version_id IS NOT NULL)")
        batch_op.create_unique_constraint('uq_doc_check_space_version', ['space_version_id'])
        batch_op.create_foreign_key('fk_doc_check_space_version_id_space_document_version', 'space_document_version',
                                    ['space_version_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    op.execute("DELETE FROM doc_check WHERE source = 'SPACE'")
    old = _source_checks()
    with op.batch_alter_table('doc_check', schema=None) as batch_op:
        batch_op.drop_constraint('fk_doc_check_space_version_id_space_document_version', type_='foreignkey')
        batch_op.drop_constraint('uq_doc_check_space_version', type_='unique')
        batch_op.drop_constraint('ck_doc_check_space', type_='check')
        for name in old:
            batch_op.drop_constraint(name, type_='check')
        batch_op.create_check_constraint('ck_doc_check_source', "source IN ('UPLOAD', 'KB')")
        batch_op.drop_column('space_version_id')
