"""Users and user groups.

Who may do what (endpoints check the permissions; the rules about the data are kept here):
    users.manage    (Administration ADMIN)  list users, deactivate and reactivate them. Users are
                                            created at their first sign-in and never deleted.
    groups.manage   (Administration ADMIN)  create and delete groups, and manage any group
    a group's owners                        add and remove its members and owners, rename it

Rules: a MANAGED group always keeps at least one owner, and owners are members; EVERYONE can't be
changed; someone active always stays an administrator (access.enforce_admin_remains). Every
change is audited.
"""

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.auth.service import revoke_sessions
from app.core.errors import Conflict, Forbidden, InvalidRequest, NotFound
from app.db.base import utcnow
from app.users import access, catalog
from app.users.models import (
    GroupKind,
    GroupMember,
    HierarchyNode,
    NodeGrant,
    User,
    UserGroup,
    UserStatus,
)

# --------------------------------------------------------------------------- users


def get_by_lan_id(db: Session, lan_id: str) -> User | None:
    return db.scalar(select(User).where(User.lan_id == lan_id.strip().lower()))


def require_user(db: Session, lan_id: str) -> User:
    user = get_by_lan_id(db, lan_id)
    if user is None:
        raise NotFound(f"No user with LAN ID {lan_id.strip().lower()!r}. "
                       f"They get one when they first sign in, or an administrator can add them.")
    return user


def actor(db: Session, lan_id: str) -> User:
    """The signed-in caller's user record."""
    return require_user(db, lan_id)


def list_users(db: Session, *, include_inactive: bool = False) -> list[User]:
    q = select(User).order_by(User.lan_id)
    if not include_inactive:
        q = q.where(User.status == UserStatus.ACTIVE)
    return list(db.scalars(q))


def deactivate_user(db: Session, by: User, lan_id: str) -> User:
    """Stop the user signing in and end their sessions. Their grants and memberships are kept but
    count for nothing until they are reactivated."""
    user = require_user(db, lan_id)
    if user.id == by.id:
        raise Conflict("You can't deactivate yourself.")
    if not user.active:
        return user
    user.status, user.deactivated_at = UserStatus.INACTIVE, utcnow()
    access.enforce_admin_remains(db)
    revoke_sessions(db, user.lan_id, reason="user_deactivated")
    audit.record(db, "user.deactivated", actor_id=by.id, target_type="user", target_id=user.lan_id, user=user.lan_id)
    db.commit()
    return user


def reactivate_user(db: Session, by: User, lan_id: str) -> User:
    """Let the user sign in again, with the grants and memberships they had."""
    user = require_user(db, lan_id)
    if user.active:
        return user
    user.status, user.deactivated_at = UserStatus.ACTIVE, None
    audit.record(db, "user.reactivated", actor_id=by.id, target_type="user", target_id=user.lan_id, user=user.lan_id)
    db.commit()
    return user


# --------------------------------------------------------------------------- a user's access (for admins)


@dataclass(frozen=True)
class GrantView:
    grant: NodeGrant
    node: HierarchyNode
    via: str  # "direct", or the group's code
    via_name: str
    granted_by: str | None


def access_of(db: Session, user: User) -> list[GrantView]:
    """Every grant that counts for the user (directly, through their groups, through EVERYONE),
    whatever its state, so admins can see where each piece of access comes from."""
    memberships = {g.id: g for g in db.scalars(
        select(UserGroup).join(GroupMember, GroupMember.group_id == UserGroup.id).where(GroupMember.user_id == user.id)
    )}
    everyone = access.everyone_group(db)
    groups = {**memberships, everyone.id: everyone}
    rows = db.execute(
        select(NodeGrant, HierarchyNode, User.lan_id)
        .join(HierarchyNode, HierarchyNode.id == NodeGrant.node_id)
        .outerjoin(User, User.id == NodeGrant.granted_by_id)
        .where((NodeGrant.user_id == user.id) | NodeGrant.group_id.in_(groups))
        .order_by(HierarchyNode.system_code, HierarchyNode.id, NodeGrant.role_code)
    )
    return [
        GrantView(g, n, "direct" if g.user_id else groups[g.group_id].code,
                  "Direct" if g.user_id else groups[g.group_id].name, by)
        for g, n, by in rows
    ]


def groups_of(db: Session, user: User) -> list[tuple[UserGroup, bool]]:
    """The user's MANAGED groups, with whether they own each."""
    return [(g, owner) for g, owner in db.execute(
        select(UserGroup, GroupMember.is_owner).join(GroupMember, GroupMember.group_id == UserGroup.id)
        .where(GroupMember.user_id == user.id).order_by(UserGroup.name)
    )]


# --------------------------------------------------------------------------- groups


_CODE = re.compile(r"[^A-Z0-9]+")


def _code_from(name: str) -> str:
    return _CODE.sub("_", name.strip().upper()).strip("_")[:64]


def get_group(db: Session, code: str) -> UserGroup | None:
    return db.scalar(select(UserGroup).where(UserGroup.code == code.strip().upper()))


def require_group(db: Session, code: str) -> UserGroup:
    group = get_group(db, code)
    if group is None:
        raise NotFound(f"No group {code.strip().upper()!r}.")
    return group


def is_group_admin(db: Session, user: User) -> bool:
    root = access.root_node(db, catalog.ADMIN_SYSTEM)
    return access.can(db, user, catalog.P.GROUPS_MANAGE, root.id)


def membership(db: Session, group: UserGroup, user: User) -> GroupMember | None:
    return db.get(GroupMember, (group.id, user.id))


def can_manage_group(db: Session, user: User, group: UserGroup) -> bool:
    if group.kind == GroupKind.EVERYONE:
        return False
    if is_group_admin(db, user):
        return True
    m = membership(db, group, user)
    return bool(m and m.is_owner and user.active)


def _built_in(group: UserGroup) -> bool:
    return group.kind in (GroupKind.EVERYONE, GroupKind.ADMINS)


def require_manager(db: Session, user: User, group: UserGroup) -> None:
    if group.kind == GroupKind.EVERYONE:
        raise Conflict("EVERYONE is built in and can't be changed.")
    if not can_manage_group(db, user, group):
        raise Forbidden("Only the group's owners or an administrator can change it.")


def can_see_group(db: Session, user: User, group: UserGroup) -> bool:
    return group.kind == GroupKind.EVERYONE or is_group_admin(db, user) or membership(db, group, user) is not None


def list_groups(db: Session, user: User) -> list[UserGroup]:
    """Administrators see every group; others the groups they're in (and EVERYONE)."""
    q = select(UserGroup).order_by(UserGroup.kind != GroupKind.EVERYONE, UserGroup.kind != GroupKind.ADMINS,
                                   UserGroup.name)  # EVERYONE, then Admin, first
    if not is_group_admin(db, user):
        mine = select(GroupMember.group_id).where(GroupMember.user_id == user.id)
        q = q.where((UserGroup.id.in_(mine)) | (UserGroup.kind == GroupKind.EVERYONE))
    return list(db.scalars(q))


def members_of(db: Session, group: UserGroup) -> list[tuple[User, GroupMember]]:
    return [(u, m) for u, m in db.execute(
        select(User, GroupMember).join(GroupMember, GroupMember.user_id == User.id)
        .where(GroupMember.group_id == group.id).order_by(GroupMember.is_owner.desc(), User.lan_id)
    )]


def member_counts(db: Session) -> dict[int, int]:
    return dict(db.execute(select(GroupMember.group_id, func.count()).group_by(GroupMember.group_id)).all())


def create_group(db: Session, by: User, *, name: str, code: str | None, description: str, owners: list[str]) -> UserGroup:
    """Administrators only (the endpoint checks). The owners become members."""
    name = name.strip()
    code = _code_from(code or name)
    if not name or not code:
        raise InvalidRequest("Enter a group name.")
    if code in (catalog.EVERYONE, catalog.ADMINS) or get_group(db, code) is not None:
        raise Conflict(f"A group with code {code} already exists.")
    owner_users = [require_user(db, lan) for lan in dict.fromkeys(o.strip().lower() for o in owners if o.strip())]
    if not owner_users:
        raise InvalidRequest("A group needs at least one owner.")
    inactive = [u.lan_id for u in owner_users if not u.active]
    if inactive:
        raise Conflict(f"Inactive users can't own a group: {', '.join(inactive)}.")
    group = UserGroup(code=code, name=name, kind=GroupKind.MANAGED, description=description.strip(), created_by_id=by.id)
    db.add(group)
    db.flush()
    audit.record(db, "group.created", actor_id=by.id, target_type="group", target_id=code, group=code, group_name=name)
    for u in owner_users:
        db.add(GroupMember(group_id=group.id, user_id=u.id, is_owner=True, added_by_id=by.id))
        audit.record(db, "group.member.added", actor_id=by.id, target_type="group", target_id=code, group=code,
                     group_name=name, user=u.lan_id, is_owner=True)
    db.commit()
    return group


def update_group(db: Session, by: User, group: UserGroup, *, name: str | None, description: str | None) -> UserGroup:
    require_manager(db, by, group)
    if _built_in(group):
        raise Conflict(f"{group.name} is built in and can't be renamed.")
    before = {"name": group.name, "description": group.description}
    if name is not None:
        if not name.strip():
            raise InvalidRequest("Enter a group name.")
        group.name = name.strip()
    if description is not None:
        group.description = description.strip()
    after = {"name": group.name, "description": group.description}
    if before != after:
        audit.record(db, "group.updated", actor_id=by.id, target_type="group", target_id=group.code, group=group.code,
                     before=before, after=after)
    db.commit()
    return group


def delete_group(db: Session, by: User, group: UserGroup) -> None:
    """Administrators only. Its members and every grant to it go with it."""
    if _built_in(group):
        raise Conflict(f"{group.name} is built in and can't be deleted.")
    grants = list(db.scalars(select(NodeGrant).where(NodeGrant.group_id == group.id)))
    for g in grants:
        audit.record(db, "grant.removed", actor_id=by.id, system_code=g.system_code, node_id=g.node_id, target_type="grant",
                     target_id=g.id, role=g.role_code, source=g.source, group=group.code, group_name=group.name,
                     reason="group_deleted")
    db.delete(group)
    access.enforce_admin_remains(db)
    audit.record(db, "group.deleted", actor_id=by.id, target_type="group", target_id=group.code, group=group.code,
                 group_name=group.name, grants_removed=len(grants))
    db.commit()


def _owner_count(db: Session, group: UserGroup) -> int:
    return db.scalar(select(func.count()).select_from(GroupMember)
                     .where(GroupMember.group_id == group.id, GroupMember.is_owner.is_(True))) or 0


def set_member(db: Session, by: User, group: UserGroup, lan_id: str, *, is_owner: bool) -> GroupMember:
    """Add the user to the group, or change whether they own it. The Admin group has no owners: any
    administrator manages it."""
    require_manager(db, by, group)
    if group.kind == GroupKind.ADMINS:
        is_owner = False
    user = require_user(db, lan_id)
    m = membership(db, group, user)
    if m is None:
        if not user.active:
            raise Conflict(f"{user.lan_id} is inactive.")
        m = GroupMember(group_id=group.id, user_id=user.id, is_owner=is_owner, added_by_id=by.id)
        db.add(m)
        audit.record(db, "group.member.added", actor_id=by.id, target_type="group", target_id=group.code, group=group.code,
                     group_name=group.name, user=user.lan_id, is_owner=is_owner)
    elif m.is_owner != is_owner:
        if is_owner and not user.active:
            raise Conflict(f"Inactive users can't own a group: {user.lan_id}.")
        m.is_owner = is_owner
        db.flush()
        if _owner_count(db, group) == 0:
            raise Conflict("A group needs at least one owner.")
        audit.record(db, "group.member.updated", actor_id=by.id, target_type="group", target_id=group.code,
                     group=group.code, group_name=group.name, user=user.lan_id, is_owner=is_owner)
    db.commit()
    return m


def member_candidates(db: Session, by: User, group: UserGroup) -> list[User]:
    """Active users who could be added to the group (not in it yet)."""
    require_manager(db, by, group)
    inside = select(GroupMember.user_id).where(GroupMember.group_id == group.id)
    return list(db.scalars(select(User).where(User.status == UserStatus.ACTIVE, User.id.not_in(inside))))


def add_members(db: Session, by: User, group: UserGroup, lan_ids: list[str]) -> None:
    """Add several users as members: all of them, or none if one can't be added (unknown, inactive,
    or already in the group)."""
    require_manager(db, by, group)
    lan_ids = list(dict.fromkeys(i.strip().lower() for i in lan_ids if i.strip()))
    if not lan_ids:
        raise InvalidRequest("Choose at least one user.")
    people = [require_user(db, i) for i in lan_ids]
    for user in people:
        if not user.active:
            raise Conflict(f"{user.lan_id} is inactive.")
        if membership(db, group, user) is not None:
            raise Conflict(f"{user.lan_id} is already in {group.name}.")
    for user in people:
        db.add(GroupMember(group_id=group.id, user_id=user.id, is_owner=False, added_by_id=by.id))
        audit.record(db, "group.member.added", actor_id=by.id, target_type="group", target_id=group.code, group=group.code,
                     group_name=group.name, user=user.lan_id, is_owner=False)
    db.commit()


def remove_member(db: Session, by: User, group: UserGroup, lan_id: str) -> None:
    require_manager(db, by, group)
    user = require_user(db, lan_id)
    m = membership(db, group, user)
    if m is None:
        raise NotFound(f"{user.lan_id} isn't in {group.code}.")
    db.delete(m)
    db.flush()
    if group.kind == GroupKind.ADMINS:
        if not db.scalar(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id)
                         .where(GroupMember.group_id == group.id, User.status == UserStatus.ACTIVE).limit(1)):
            raise Conflict("The Admin group needs at least one active member.")
    elif _owner_count(db, group) == 0:
        raise Conflict("A group needs at least one owner: make someone else an owner first.")
    access.enforce_admin_remains(db)
    audit.record(db, "group.member.removed", actor_id=by.id, target_type="group", target_id=group.code, group=group.code,
                 group_name=group.name, user=user.lan_id)
    db.commit()
