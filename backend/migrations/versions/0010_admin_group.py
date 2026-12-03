"""The built-in Admin group: user_group.kind may be ADMINS (at most one such group). Its members are
administrators of every system. Start-up seeding (app.users.seed) creates the group, gives it each
system's ADMIN role at the root and puts the bootstrap administrators in it.

SQLite can't change a CHECK constraint, so user_group is rebuilt. The migration runner turns foreign
keys off while it runs (app.db.migrations), so rebuilding doesn't cascade into group_member or
node_grant.

Revision ID: 0010
Revises: 0009
Created: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _user_group(kinds: str) -> sa.Table:
    """user_group as it is, with the kind constraint allowing `kinds`."""
    return sa.Table(
        "user_group", sa.MetaData(),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", app.db.base.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.base.UTCDateTime(), nullable=False),
        sa.CheckConstraint(f"kind IN ({kinds})", name="ck_user_group_kind"),
        sa.CheckConstraint("code = upper(code) AND length(code) > 0", name="ck_user_group_code"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.Index("uq_user_group_everyone", "kind", unique=True, sqlite_where=sa.text("kind = 'EVERYONE'")),
    )


def upgrade() -> None:
    with op.batch_alter_table("user_group", recreate="always",
                              copy_from=_user_group("'MANAGED', 'EVERYONE', 'ADMINS'")) as batch_op:
        batch_op.create_index("uq_user_group_admins", ["kind"], unique=True, sqlite_where=sa.text("kind = 'ADMINS'"))


def downgrade() -> None:
    op.execute("DELETE FROM user_group WHERE kind = 'ADMINS'")  # its members and grants go with it
    with op.batch_alter_table("user_group", recreate="always", copy_from=_user_group("'MANAGED', 'EVERYONE'")):
        pass  # rebuilt from copy_from: the ADMINS index isn't in it
