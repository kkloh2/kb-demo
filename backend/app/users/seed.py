"""Reference data every database needs, applied at every start-up.

    sync_catalog       make source_system, hierarchy_level, permission, role and role_permission
                       match catalog.py; create each system's ROOT node and the built-in groups
                       (EVERYONE, Admin); give EVERYONE each system's everyone_role at its root (again
                       if someone removed it); remove grants of the retired ROOT ADMIN role (being an
                       administrator is being in the Admin group now)
    seed_admins        while the Admin group has no active member, put the LAN IDs in
                       settings.bootstrap_admins in it (how the first administrator gets in)

There is no demo data: people come from the directory when they sign in.
"""

import logging

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import get_settings
from app.users import access, catalog
from app.users.models import (
    GrantSource,
    GroupKind,
    GroupMember,
    HierarchyLevel,
    HierarchyNode,
    NodeGrant,
    Permission,
    Role,
    RolePermission,
    SourceSystem,
    User,
    UserGroup,
    UserStatus,
)

log = logging.getLogger("datahub")


def sync_catalog(db: Session) -> None:
    """The caller commits. Roles and permissions removed from the code are deleted when nothing
    refers to them; a role still granted somewhere is kept (and logged) until its grants go."""
    catalog.validate()
    for s in catalog.systems():
        row = db.get(SourceSystem, s.code) or SourceSystem(code=s.code)
        row.name, row.icon, row.nav_order, row.in_nav = s.name, s.icon, s.nav_order, s.in_nav
        db.add(row)
    db.flush()

    for s in catalog.systems():  # parents before children, so the self-referencing FK holds
        pending = dict(s.levels)
        while pending:
            for node_type, parent in list(pending.items()):
                if parent is None or parent not in pending:
                    level = db.get(HierarchyLevel, (s.code, node_type)) or HierarchyLevel(system_code=s.code, node_type=node_type)
                    level.parent_type = parent
                    db.add(level)
                    db.flush()
                    del pending[node_type]
        for code, name in s.permissions.items():
            p = db.get(Permission, (s.code, code)) or Permission(system_code=s.code, code=code)
            p.name = name
            db.add(p)
    db.flush()

    wanted_roles = {(s.code, nt, r.code): r for s in catalog.systems() for nt, roles in s.roles.items() for r in roles}
    for (system_code, node_type, code), r in wanted_roles.items():
        row = db.get(Role, (system_code, node_type, code)) or Role(system_code=system_code, node_type=node_type, code=code)
        row.name, row.description = r.name, r.description
        db.add(row)
    db.flush()
    db.execute(delete(RolePermission))
    db.add_all(
        RolePermission(system_code=sc, node_type=nt, role_code=code, permission_code=p)
        for (sc, nt, code), r in wanted_roles.items() for p in r.permissions
    )
    db.flush()
    _retire_admin_role(db)
    _remove_stale(db, wanted_roles)

    for s in catalog.systems():
        root = db.scalar(select(HierarchyNode).where(HierarchyNode.system_code == s.code,
                                                     HierarchyNode.node_type == catalog.ROOT))
        if root is None:
            db.add(HierarchyNode(system_code=s.code, node_type=catalog.ROOT, code=s.code, name=s.root_name or s.name))
        else:
            root.name = s.root_name or s.name

    if db.scalar(select(UserGroup).where(UserGroup.kind == GroupKind.EVERYONE)) is None:
        db.add(UserGroup(code=catalog.EVERYONE, name="Everyone", kind=GroupKind.EVERYONE,
                         description="Every active Enterprise Data & Knowledge Portal user. Built in; it has no member list."))
    db.flush()
    if db.scalar(select(UserGroup).where(UserGroup.kind == GroupKind.ADMINS)) is None:
        db.add(UserGroup(code=catalog.ADMINS, name="Admin", kind=GroupKind.ADMINS,
                         description="Administrators of every system: they create, see, change and share everything. "
                                     "Built in; administrators manage its members."))
    db.flush()

    everyone = access.Principal(group=access.everyone_group(db))
    for s in catalog.systems():
        if s.everyone_role:
            root = access.root_node(db, s.code)
            if access._existing(db, root, everyone, s.everyone_role) is None:
                access.grant(db, None, root, everyone, s.everyone_role, source=GrantSource.BOOTSTRAP)
    db.flush()


def _retire_admin_role(db: Session) -> None:
    """Remove every grant of the old ROOT ADMIN role, to anyone (audited): administrators are the
    Admin group's members now. Its role row then goes as a stale role."""
    for g in db.scalars(select(NodeGrant).where(NodeGrant.node_type == catalog.ROOT,
                                                NodeGrant.role_code == catalog.RETIRED_ROLE)).all():
        who = {"user": db.get(User, g.user_id).lan_id} if g.user_id else {"group": db.get(UserGroup, g.group_id).code}
        audit.record(db, "grant.removed", system_code=g.system_code, node_id=g.node_id, target_type="grant",
                     target_id=g.id, role=g.role_code, source=g.source, reason="admin_role_retired", **who)
        db.delete(g)
    db.flush()


def _remove_stale(db: Session, wanted_roles: dict) -> None:
    for role in db.scalars(select(Role)).all():
        key = (role.system_code, role.node_type, role.code)
        if key in wanted_roles:
            continue
        in_use = db.scalar(select(NodeGrant.id).where(NodeGrant.system_code == key[0], NodeGrant.node_type == key[1],
                                                      NodeGrant.role_code == key[2]).limit(1))
        if in_use is None:
            db.delete(role)
        else:
            log.warning("Role %s/%s/%s is no longer in the catalogue but is still granted; kept.", *key)
    db.flush()
    wanted_permissions = {p for s in catalog.systems() for p in s.permissions}
    for p in db.scalars(select(Permission)).all():
        if p.code not in wanted_permissions:
            db.delete(p)
    db.flush()


def seed_admins(db: Session) -> list[str]:
    """While the Admin group has no active member, put the LAN IDs in settings.bootstrap_admins in it.
    Missing users are created with their LAN ID as name (the directory fills in the rest at their
    first sign-in); inactive ones are reactivated. Returns the LAN IDs added. The caller commits."""
    group = access.admins_group(db)
    active = (select(GroupMember.user_id).join(User, User.id == GroupMember.user_id)
              .where(GroupMember.group_id == group.id, User.status == UserStatus.ACTIVE).limit(1))
    if db.scalar(active) is not None:
        return []
    given = []
    for lan_id in sorted({x.strip().lower() for x in get_settings().bootstrap_admins if x.strip()}):
        user = db.scalar(select(User).where(User.lan_id == lan_id))
        if user is None:
            user = User(lan_id=lan_id, display_name=lan_id)
            db.add(user)
            db.flush()
            audit.record(db, "user.created", target_type="user", target_id=lan_id, user=lan_id, reason="bootstrap")
        elif not user.active:
            user.status, user.deactivated_at = UserStatus.ACTIVE, None
            audit.record(db, "user.reactivated", target_type="user", target_id=lan_id, user=lan_id, reason="bootstrap")
        if db.get(GroupMember, (group.id, user.id)) is None:
            db.add(GroupMember(group_id=group.id, user_id=user.id, is_owner=False))
            audit.record(db, "group.member.added", target_type="group", target_id=group.code, group=group.code,
                         group_name=group.name, user=lan_id, reason="bootstrap")
        given.append(lan_id)
    db.flush()
    return given
