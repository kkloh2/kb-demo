"""The access check, and changing who holds what.

    May user X do permission P at node N?
        Yes when X is active and holds, on N itself, a role carrying P: granted to X, to a group
        X is a member of, or to EVERYONE. Nothing is inherited from parent nodes. Expired grants
        and deleted nodes count for nothing.
        Administrators: an active member of the built-in Admin group also holds, at each system's
        root, that system's admin_permissions (catalog.py). There is no ADMIN role to grant.

    Which systems appear in X's navigation panel?
        Those where X has "<system>.use" at the system's root.

Rules kept here, whatever the caller:
    - Granting a node below a system's root also grants USER at that root, if the user (or group)
      lacks it (source AUTO, audited as system.user.auto_granted). Removing the node grant later
      leaves the USER grant in place.
    - The Admin group must always keep an active member (enforce_admin_remains()).

Roles' permissions come from catalog.py (in memory); the database is read for grants and group
membership on every check, so a change applies to the very next request.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.db.base import utcnow
from app.users import catalog
from app.users.models import (
    GrantSource,
    GroupKind,
    GroupMember,
    HierarchyNode,
    NodeGrant,
    SourceSystem,
    User,
    UserGroup,
    UserStatus,
)

# --------------------------------------------------------------------------- lookups


def everyone_group(db: Session) -> UserGroup:
    group = db.scalar(select(UserGroup).where(UserGroup.kind == GroupKind.EVERYONE))
    if group is None:  # created by sync at start-up
        raise RuntimeError("The EVERYONE group is missing; was the catalogue synced?")
    return group


def admins_group(db: Session) -> UserGroup:
    group = db.scalar(select(UserGroup).where(UserGroup.kind == GroupKind.ADMINS))
    if group is None:  # created by sync at start-up
        raise RuntimeError("The Admin group is missing; was the catalogue synced?")
    return group


def root_node(db: Session, system_code: str) -> HierarchyNode:
    node = db.scalar(
        select(HierarchyNode).where(HierarchyNode.system_code == system_code, HierarchyNode.node_type == catalog.ROOT)
    )
    if node is None:
        raise NotFound(f"No system {system_code!r}.")
    return node


def require_node(db: Session, node_id: int) -> HierarchyNode:
    node = db.get(HierarchyNode, node_id)
    if node is None or node.deleted_at is not None:
        raise NotFound(f"No node {node_id}.")
    return node


def group_ids_of(db: Session, user: User) -> list[int]:
    """The groups whose grants count for the user: their MANAGED groups, and EVERYONE."""
    if not user.active:
        return []
    ids = list(db.scalars(select(GroupMember.group_id).where(GroupMember.user_id == user.id)))
    return [*ids, everyone_group(db).id]


def _live_grants(db: Session, user: User, node_ids: Iterable[int] | None = None) -> list[NodeGrant]:
    """Unexpired grants to the user, their groups or EVERYONE, on live nodes (optionally only these)."""
    if not user.active:
        return []
    q = (
        select(NodeGrant)
        .join(HierarchyNode, HierarchyNode.id == NodeGrant.node_id)
        .where(
            or_(NodeGrant.user_id == user.id, NodeGrant.group_id.in_(group_ids_of(db, user))),
            or_(NodeGrant.expires_at.is_(None), NodeGrant.expires_at > utcnow()),
            HierarchyNode.deleted_at.is_(None),
        )
    )
    if node_ids is not None:
        q = q.where(NodeGrant.node_id.in_(list(node_ids)))
    return list(db.scalars(q))


def _permissions(grants: Iterable[NodeGrant]) -> frozenset[str]:
    out: set[str] = set()
    for g in grants:
        out |= catalog.role_permissions(g.system_code, g.node_type, g.role_code)
    return frozenset(out)


# --------------------------------------------------------------------------- the check


def is_admin(db: Session, user: User) -> bool:
    """An active member of the built-in Admin group."""
    if not user.active:
        return False
    return db.get(GroupMember, (admins_group(db).id, user.id)) is not None


def _admin_roots(db: Session, user: User) -> dict[int, frozenset[str]]:
    """For an administrator: each system's root node -> what they hold there. Otherwise empty."""
    if not is_admin(db, user):
        return {}
    roots = db.scalars(select(HierarchyNode).where(HierarchyNode.node_type == catalog.ROOT)).all()
    return {n.id: catalog.admin_permissions(n.system_code) for n in roots if catalog.admin_permissions(n.system_code)}


def permissions_at(db: Session, user: User, node_id: int) -> frozenset[str]:
    return _permissions(_live_grants(db, user, [node_id])) | _admin_roots(db, user).get(node_id, frozenset())


def can(db: Session, user: User, permission: str, node_id: int) -> bool:
    return permission in permissions_at(db, user, node_id)


@dataclass(frozen=True)
class NodeAccess:
    node: HierarchyNode
    roles: frozenset[str]
    permissions: frozenset[str]


def nodes_of(db: Session, user: User) -> list[NodeAccess]:
    """Every node where the user holds a role, with the roles and permissions there (for an
    administrator, each system's root too, with its admin permissions)."""
    by_node: dict[int, list[NodeGrant]] = {}
    for g in _live_grants(db, user):
        by_node.setdefault(g.node_id, []).append(g)
    admin = _admin_roots(db, user)
    ids = set(by_node) | set(admin)
    nodes = {n.id: n for n in db.scalars(select(HierarchyNode).where(HierarchyNode.id.in_(ids)))}
    return [
        NodeAccess(nodes[nid], frozenset(g.role_code for g in by_node.get(nid, [])),
                   _permissions(by_node.get(nid, [])) | admin.get(nid, frozenset()))
        for nid in sorted(ids)
    ]


@dataclass(frozen=True)
class Module:
    code: str
    name: str
    icon: str
    node_id: int


# system code -> (db, user) -> bool: a module that is shown only when this says so as well (e.g.
# Approvals, only to people who can decide something). Registered in app.main.
_shown_when: dict[str, Callable[[Session, User], bool]] = {}


def show_module_when(system_code: str, test: Callable[[Session, User], bool]) -> None:
    _shown_when[system_code] = test


def modules_of(db: Session, user: User) -> list[Module]:
    """The systems for the user's navigation panel, in order."""
    systems = db.scalars(select(SourceSystem).where(SourceSystem.in_nav.is_(True))).all()
    roots = {n.system_code: n for n in db.scalars(select(HierarchyNode).where(HierarchyNode.node_type == catalog.ROOT))}
    held = {a.node.id: a.permissions for a in nodes_of(db, user)}
    out = [
        Module(s.code, s.name, s.icon, roots[s.code].id)
        for s in systems
        if s.code in roots and catalog.use_permission(s.code) in held.get(roots[s.code].id, frozenset())
        and (s.code not in _shown_when or _shown_when[s.code](db, user))
    ]
    order = {s.code: s.nav_order for s in systems}
    return sorted(out, key=lambda m: (order[m.code], m.code))


# --------------------------------------------------------------------------- the last-admin rule


def active_admin_ids(db: Session) -> set[int]:
    """The administrators: active members of the built-in Admin group."""
    return set(db.scalars(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id)
                          .where(GroupMember.group_id == admins_group(db).id, User.status == UserStatus.ACTIVE)))


def enforce_admin_remains(db: Session) -> None:
    """Call after a change (before committing): refuse it if the Admin group would have no active member."""
    db.flush()
    if not active_admin_ids(db):
        raise Conflict("Someone active must stay an administrator: this change would leave none.")


# --------------------------------------------------------------------------- granting


@dataclass(frozen=True)
class Principal:
    """Who a grant is to: exactly one of user / group."""

    user: User | None = None
    group: UserGroup | None = None

    def __post_init__(self) -> None:
        if (self.user is None) == (self.group is None):
            raise ValueError("A principal is a user or a group.")

    @property
    def label(self) -> str:
        return self.user.lan_id if self.user else self.group.code  # type: ignore[union-attr]

    def match(self):
        return NodeGrant.user_id == self.user.id if self.user else NodeGrant.group_id == self.group.id  # type: ignore[union-attr]

    def audit_details(self) -> dict:
        if self.user:
            return {"user": self.user.lan_id}
        return {"group": self.group.code, "group_name": self.group.name}  # type: ignore[union-attr]


def _existing(db: Session, node: HierarchyNode, who: Principal, role: str) -> NodeGrant | None:
    return db.scalar(select(NodeGrant).where(NodeGrant.node_id == node.id, NodeGrant.role_code == role, who.match()))


def _add(db: Session, node: HierarchyNode, who: Principal, role: str, source: str, actor: User | None) -> NodeGrant:
    g = NodeGrant(
        node_id=node.id, system_code=node.system_code, node_type=node.node_type,
        user_id=who.user.id if who.user else None, group_id=who.group.id if who.group else None,
        role_code=role, source=source, granted_by_id=actor.id if actor else None,
    )
    db.add(g)
    db.flush()
    return g


def _holds_use(db: Session, root: HierarchyNode, who: Principal) -> bool:
    """Does `who` itself (not through other groups) hold a role at the root that lets it open the system?"""
    use = catalog.use_permission(root.system_code)
    return any(use in catalog.role_permissions(g.system_code, g.node_type, g.role_code)
               for g in db.scalars(select(NodeGrant).where(NodeGrant.node_id == root.id, who.match())))


def roles_at_level(system_code: str, node_type: str) -> list[catalog.RoleDef]:
    s = catalog.system(system_code)
    return list(s.roles.get(node_type, ())) if s else []


def grant(
    db: Session, actor: User | None, node: HierarchyNode, who: Principal, role: str, *, source: str = GrantSource.MANUAL
) -> NodeGrant:
    """Give `who` the role on the node (and USER at the system's root when needed). The caller commits."""
    role = role.strip().upper()
    if role not in {r.code for r in roles_at_level(node.system_code, node.node_type)}:
        allowed = ", ".join(r.code for r in roles_at_level(node.system_code, node.node_type)) or "none"
        raise InvalidRequest(f"{role} isn't a role on a {node.system_code} {node.node_type} (roles there: {allowed}).")
    if who.user is not None and not who.user.active:
        raise Conflict(f"{who.user.lan_id} is inactive.")
    if _existing(db, node, who, role) is not None:
        raise Conflict(f"{who.label} already holds {role} here.")
    g = _add(db, node, who, role, source, actor)
    audit.record(db, "grant.added", actor_id=actor.id if actor else None, system_code=node.system_code, node_id=node.id,
                 target_type="grant", target_id=g.id, role=role, node_name=node.name, source=source,
                 **who.audit_details())

    if node.node_type != catalog.ROOT:  # option a: make sure they can open the system
        root = root_node(db, node.system_code)
        if not _holds_use(db, root, who):
            auto = _add(db, root, who, catalog.USER_ROLE, GrantSource.AUTO, actor)
            audit.record(db, "system.user.auto_granted", actor_id=actor.id if actor else None, system_code=node.system_code, node_id=root.id,
                         target_type="grant", target_id=auto.id, because_of_node=node.id, node_name=node.name,
                         **who.audit_details())
    return g


def revoke(db: Session, actor: User, g: NodeGrant) -> None:
    """Remove a grant (an AUTO grant too). Refused if nobody active would be an administrator. The caller commits."""
    node = db.get(HierarchyNode, g.node_id)
    who = Principal(user=db.get(User, g.user_id)) if g.user_id else Principal(group=db.get(UserGroup, g.group_id))
    db.delete(g)
    enforce_admin_remains(db)
    audit.record(db, "grant.removed", actor_id=actor.id if actor else None, system_code=g.system_code, node_id=g.node_id,
                 target_type="grant", target_id=g.id, role=g.role_code, source=g.source,
                 node_name=node.name if node else None, **who.audit_details())


def grants_on(db: Session, node: HierarchyNode) -> list[NodeGrant]:
    return list(db.scalars(select(NodeGrant).where(NodeGrant.node_id == node.id).order_by(NodeGrant.role_code, NodeGrant.id)))
