"""The access catalogue: systems, their hierarchy levels, permissions and roles. Defined here in code
and synced into the database at every start-up (see sync.py); nobody edits them at run time.

    system       a module in the navigation panel, e.g. ADMINISTRATION. Each has one ROOT node.
    level        a node type a system allows, and the type of its parent (ROOT has none)
    permission   one action, named "<system>.<object>.<action>" or "<system>.use"
    role         a named set of permissions, given at one level of one system

Rules the code relies on:
    - "<system>.use" at the system's root puts the system in the navigation panel.
    - A system that has nodes below its root has a USER role at ROOT carrying "<system>.use".
      Granting someone a node below the root also grants them USER at the root if they lack it
      ("auto" grants, see access.grant).
    - System roles carry no permissions on content; content permissions are granted on content nodes.
"""

from dataclasses import dataclass, field
from enum import StrEnum

ROOT = "ROOT"
USER_ROLE = "USER"
EVERYONE = "EVERYONE"  # the built-in group every active user belongs to


class SystemCode(StrEnum):
    ADMINISTRATION = "ADMINISTRATION"
    KNOWLEDGE_BASES = "KNOWLEDGE_BASES"
    DOC_CHECKER = "DOC_CHECKER"


class P(StrEnum):
    """Permission codes."""

    ADMINISTRATION_USE = "administration.use"
    USERS_MANAGE = "users.manage"
    GROUPS_MANAGE = "groups.manage"
    SYSTEMS_MANAGE = "systems.manage"
    AUDIT_VIEW = "audit.view"

    KB_USE = "knowledge_bases.use"
    KB_CREATE = "knowledge_bases.create"
    KB_VIEW = "knowledge_bases.view"
    KB_MANAGE = "knowledge_bases.manage"

    DOC_CHECK_USE = "doc_checker.use"


@dataclass(frozen=True)
class RoleDef:
    code: str
    name: str
    description: str
    permissions: tuple[str, ...]


@dataclass(frozen=True)
class SystemDef:
    code: str
    name: str
    icon: str
    nav_order: int
    levels: dict[str, str | None]  # node type -> parent node type (None for ROOT)
    permissions: dict[str, str]  # code -> name
    roles: dict[str, tuple[RoleDef, ...]]  # node type -> roles given there
    in_nav: bool = True
    root_name: str = field(default="")  # defaults to the system's name
    # A ROOT role given at start-up to settings.bootstrap_admins when nobody active holds it, so a
    # new system can be used straight away (e.g. ADMIN of Administration, ADMIN of Knowledge bases).
    bootstrap_role: str | None = None
    # A ROOT role the EVERYONE group always holds (given again at start-up if removed), for a system
    # every signed-in user may use (e.g. USER of Document checker).
    everyone_role: str | None = None


SYSTEMS: list[SystemDef] = [
    SystemDef(
        code=SystemCode.ADMINISTRATION,
        name="Administration",
        icon="settings",
        nav_order=90,
        levels={ROOT: None},
        permissions={
            P.ADMINISTRATION_USE: "Open Administration",
            P.USERS_MANAGE: "Manage users",
            P.GROUPS_MANAGE: "Manage user groups",
            P.SYSTEMS_MANAGE: "Manage who has access to each system",
            P.AUDIT_VIEW: "View the audit trail",
        },
        roles={
            ROOT: (
                RoleDef(
                    "ADMIN",
                    "Administrator",
                    "Runs Data Hub: users, groups, access to every system, and the audit trail.",
                    (P.ADMINISTRATION_USE, P.USERS_MANAGE, P.GROUPS_MANAGE, P.SYSTEMS_MANAGE, P.AUDIT_VIEW),
                ),
            ),
        },
        bootstrap_role="ADMIN",
    ),
    SystemDef(
        code=SystemCode.KNOWLEDGE_BASES,
        name="Knowledge bases",
        icon="book",
        nav_order=20,
        levels={ROOT: None, "KNOWLEDGE_BASE": ROOT},
        permissions={
            P.KB_USE: "Open Knowledge bases",
            P.KB_CREATE: "Create knowledge bases",
            P.KB_VIEW: "View a knowledge base: its items and sync history",
            P.KB_MANAGE: "Change, sync and delete a knowledge base",
        },
        roles={
            ROOT: (
                RoleDef("USER", "User", "Can open Knowledge bases and see the ones shared with them.", (P.KB_USE,)),
                RoleDef("ADMIN", "Administrator", "Creates knowledge bases from SharePoint libraries.",
                        (P.KB_USE, P.KB_CREATE)),
            ),
            "KNOWLEDGE_BASE": (
                RoleDef("OWNER", "Owner", "Changes, syncs and deletes the knowledge base. Its creator is one.",
                        (P.KB_VIEW, P.KB_MANAGE)),
                RoleDef("VIEWER", "Viewer", "Sees the knowledge base's items and sync history.", (P.KB_VIEW,)),
            ),
        },
        bootstrap_role="ADMIN",
    ),
    SystemDef(
        code=SystemCode.DOC_CHECKER,
        name="Document checker",
        icon="doc-check",
        nav_order=30,
        levels={ROOT: None},
        permissions={P.DOC_CHECK_USE: "Check documents and see your own results"},
        roles={
            ROOT: (
                RoleDef("USER", "User", "Checks how AI-friendly their PDF and PowerPoint files are.", (P.DOC_CHECK_USE,)),
            ),
        },
        everyone_role="USER",
    ),
]

ADMIN_SYSTEM = SystemCode.ADMINISTRATION
ADMIN_ROLE = "ADMIN"


def systems() -> list[SystemDef]:
    """The catalogue, in navigation order."""
    return sorted(SYSTEMS, key=lambda s: (s.nav_order, s.code))


def system(code: str) -> SystemDef | None:
    return next((s for s in SYSTEMS if s.code == code), None)


def role_permissions(system_code: str, node_type: str, role_code: str) -> frozenset[str]:
    """The permissions a role carries (empty for an unknown role)."""
    s = system(system_code)
    if s is None:
        return frozenset()
    for role in s.roles.get(node_type, ()):
        if role.code == role_code:
            return frozenset(role.permissions)
    return frozenset()


def use_permission(system_code: str) -> str:
    return f"{system_code.lower()}.use"


def validate() -> None:
    """Catch catalogue mistakes at start-up rather than at the first request."""
    seen_permissions: set[str] = set()
    for s in SYSTEMS:
        if s.levels.get(ROOT, "missing") is not None:
            raise ValueError(f"{s.code}: needs a ROOT level with no parent")
        for node_type, parent in s.levels.items():
            if parent is not None and parent not in s.levels:
                raise ValueError(f"{s.code}: level {node_type} has unknown parent {parent}")
        if use_permission(s.code) not in s.permissions:
            raise ValueError(f"{s.code}: missing permission {use_permission(s.code)}")
        for code in s.permissions:
            if code in seen_permissions:
                raise ValueError(f"permission {code} is defined twice")
            seen_permissions.add(code)
        for node_type, roles in s.roles.items():
            if node_type not in s.levels:
                raise ValueError(f"{s.code}: roles given at unknown level {node_type}")
            codes = [r.code for r in roles]
            if len(codes) != len(set(codes)):
                raise ValueError(f"{s.code}/{node_type}: duplicate role codes")
            for r in roles:
                unknown = set(r.permissions) - set(s.permissions)
                if unknown:
                    raise ValueError(f"{s.code}/{r.code}: permissions of another system {sorted(unknown)}")
        if len(s.levels) > 1:  # has content below the root: needs the USER role for auto grants
            user = [r for r in s.roles.get(ROOT, ()) if r.code == USER_ROLE]
            if not user or use_permission(s.code) not in user[0].permissions:
                raise ValueError(f"{s.code}: needs a USER role at ROOT carrying {use_permission(s.code)}")
