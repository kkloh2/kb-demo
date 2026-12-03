"""Users, user groups, systems with their hierarchy, roles and permissions, and grants.

    users             one row per person; created at first sign-in, refreshed from the directory
                      every sign-in. Never deleted: deactivating sets status INACTIVE.
    user_group        MANAGED groups (members kept here) and the built-in EVERYONE group (every
                      active user; it has no member rows)
    group_member      who is in a MANAGED group, and who owns it
    source_system     the systems (modules) of the navigation panel, synced from catalog.py
    hierarchy_level   the node types each system allows, and their parent type
    hierarchy_node    the nodes; each system has exactly one ROOT
    permission        actions, per system
    role              named sets of permissions, per system and level
    role_permission   which permissions each role carries
    node_grant        "this user (or group) holds this role on this node". The only way to get access.

The audit trail (audit_event) is its own package, app.audit.

Access is never inherited from a parent node: a node's grants are all that count there.
"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, utcnow


class UserStatus:
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class GroupKind:
    MANAGED = "MANAGED"
    EVERYONE = "EVERYONE"
    ADMINS = "ADMINS"  # the built-in Admin group: administrator of every system


class GrantSource:
    MANUAL = "MANUAL"  # someone granted it
    AUTO = "AUTO"  # USER at a system root, added because of a grant on a node below it
    BOOTSTRAP = "BOOTSTRAP"  # settings.bootstrap_admins, when nobody active held ADMIN


# --------------------------------------------------------------------------- people and groups


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_users_status"),
        Index("uq_users_email", "email", unique=True, sqlite_where=text("email IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    lan_id: Mapped[str] = mapped_column(String(64), unique=True)  # stored lower-case; never reused
    display_name: Mapped[str] = mapped_column(String(128))
    email: Mapped[str | None] = mapped_column(String(256))  # unique when present
    department: Mapped[str] = mapped_column(String(128), default="")  # directory text (profile only; grants no access)
    title: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(16), default=UserStatus.ACTIVE)
    deactivated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    @property
    def active(self) -> bool:
        return self.status == UserStatus.ACTIVE


class UserGroup(Base):
    __tablename__ = "user_group"
    __table_args__ = (
        CheckConstraint("kind IN ('MANAGED', 'EVERYONE', 'ADMINS')", name="ck_user_group_kind"),
        CheckConstraint("code = upper(code) AND length(code) > 0", name="ck_user_group_code"),
        Index("uq_user_group_everyone", "kind", unique=True, sqlite_where=text("kind = 'EVERYONE'")),
        Index("uq_user_group_admins", "kind", unique=True, sqlite_where=text("kind = 'ADMINS'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16), default=GroupKind.MANAGED)
    description: Mapped[str] = mapped_column(String(512), default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class GroupMember(Base):
    __tablename__ = "group_member"
    __table_args__ = (Index("ix_group_member_user", "user_id"),)

    group_id: Mapped[int] = mapped_column(ForeignKey("user_group.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    is_owner: Mapped[bool] = mapped_column(default=False)
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# --------------------------------------------------------------------------- systems and hierarchy


class SourceSystem(Base):
    __tablename__ = "source_system"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    icon: Mapped[str] = mapped_column(String(32), default="")
    nav_order: Mapped[int] = mapped_column(default=0)
    in_nav: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class HierarchyLevel(Base):
    __tablename__ = "hierarchy_level"
    __table_args__ = (
        ForeignKeyConstraint(["system_code", "parent_type"], ["hierarchy_level.system_code", "hierarchy_level.node_type"]),
    )

    system_code: Mapped[str] = mapped_column(ForeignKey("source_system.code"), primary_key=True)
    node_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    parent_type: Mapped[str | None] = mapped_column(String(32))  # None for ROOT


class HierarchyNode(Base):
    __tablename__ = "hierarchy_node"
    __table_args__ = (
        ForeignKeyConstraint(["system_code", "node_type"], ["hierarchy_level.system_code", "hierarchy_level.node_type"]),
        # a parent is always in the same system
        ForeignKeyConstraint(["parent_id", "system_code"], ["hierarchy_node.id", "hierarchy_node.system_code"]),
        UniqueConstraint("id", "system_code", name="uq_hierarchy_node_id_system"),
        UniqueConstraint("id", "system_code", "node_type", name="uq_hierarchy_node_id_system_type"),
        UniqueConstraint("system_code", "code", name="uq_hierarchy_node_code"),
        Index("uq_hierarchy_node_root", "system_code", unique=True, sqlite_where=text("node_type = 'ROOT'")),
        Index("ix_hierarchy_node_parent", "parent_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    system_code: Mapped[str] = mapped_column(String(32))
    node_type: Mapped[str] = mapped_column(String(32))
    parent_id: Mapped[int | None] = mapped_column()
    code: Mapped[str | None] = mapped_column(String(64))  # roots: the system code
    name: Mapped[str] = mapped_column(String(256))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


# --------------------------------------------------------------------------- roles and permissions


class Permission(Base):
    __tablename__ = "permission"

    system_code: Mapped[str] = mapped_column(ForeignKey("source_system.code"), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), primary_key=True, unique=True)
    name: Mapped[str] = mapped_column(String(256))


class Role(Base):
    __tablename__ = "role"
    __table_args__ = (
        ForeignKeyConstraint(["system_code", "node_type"], ["hierarchy_level.system_code", "hierarchy_level.node_type"]),
    )

    system_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    node_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(String(512), default="")


class RolePermission(Base):
    __tablename__ = "role_permission"
    __table_args__ = (
        ForeignKeyConstraint(["system_code", "node_type", "role_code"], ["role.system_code", "role.node_type", "role.code"],
                             ondelete="CASCADE"),
        # a role only carries permissions of its own system
        ForeignKeyConstraint(["system_code", "permission_code"], ["permission.system_code", "permission.code"]),
    )

    system_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    node_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    role_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    permission_code: Mapped[str] = mapped_column(String(64), primary_key=True)


# --------------------------------------------------------------------------- grants


class NodeGrant(Base):
    __tablename__ = "node_grant"
    __table_args__ = (
        CheckConstraint("(user_id IS NULL) <> (group_id IS NULL)", name="ck_node_grant_one_principal"),
        CheckConstraint("source IN ('MANUAL', 'AUTO', 'BOOTSTRAP')", name="ck_node_grant_source"),
        # system_code/node_type always match the node, and the role is one given at that level
        ForeignKeyConstraint(["node_id", "system_code", "node_type"],
                             ["hierarchy_node.id", "hierarchy_node.system_code", "hierarchy_node.node_type"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["system_code", "node_type", "role_code"], ["role.system_code", "role.node_type", "role.code"]),
        UniqueConstraint("node_id", "user_id", "role_code", name="uq_node_grant_user"),
        UniqueConstraint("node_id", "group_id", "role_code", name="uq_node_grant_group"),
        Index("ix_node_grant_user", "user_id"),
        Index("ix_node_grant_group", "group_id"),
        Index("ix_node_grant_node", "node_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column()
    system_code: Mapped[str] = mapped_column(String(32))
    node_type: Mapped[str] = mapped_column(String(32))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("user_group.id", ondelete="CASCADE"))
    role_code: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(16), default=GrantSource.MANUAL)
    granted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
