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
ADMINS = "ADMIN"  # the built-in Admin group: its members hold each system's admin_permissions at its root


class SystemCode(StrEnum):
    ADMINISTRATION = "ADMINISTRATION"
    KNOWLEDGE_BASES = "KNOWLEDGE_BASES"
    DOC_CHECKER = "DOC_CHECKER"
    SPACES = "SPACES"
    APPROVALS = "APPROVALS"
    DATA_PRODUCTS = "DATA_PRODUCTS"
    MARKETPLACE = "MARKETPLACE"


class P(StrEnum):
    """Permission codes."""

    ADMINISTRATION_USE = "administration.use"
    USERS_MANAGE = "users.manage"
    GROUPS_MANAGE = "groups.manage"
    SYSTEMS_MANAGE = "systems.manage"
    AUDIT_VIEW = "audit.view"
    WORKFLOWS_MANAGE = "workflows.manage"

    KB_USE = "knowledge_bases.use"
    KB_CREATE = "knowledge_bases.create"
    KB_VIEW = "knowledge_bases.view"
    KB_MANAGE = "knowledge_bases.manage"

    DOC_CHECK_USE = "doc_checker.use"

    APPROVALS_USE = "approvals.use"

    DP_USE = "data_products.use"
    DP_CREATE = "data_products.create"
    DP_VIEW = "data_products.view"
    DP_MANAGE = "data_products.manage"

    MARKETPLACE_USE = "marketplace.use"

    SPACES_USE = "spaces.use"
    SPACE_CREATE = "spaces.create"
    SPACE_VIEW = "spaces.view"
    SPACE_MANAGE = "spaces.manage"
    DOC_UPLOAD = "spaces.document.upload"
    DOC_VIEW_ALL = "spaces.document.view_all"
    DOC_VIEW_SUBMITTED = "spaces.document.view_submitted"
    DOC_APPROVE = "spaces.document.approve"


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
    # What members of the built-in Admin group hold at the system's root (there's no ADMIN role to
    # grant: being an administrator is being in that group). E.g. Spaces: open it, create spaces.
    admin_permissions: tuple[str, ...] = ()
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
            P.WORKFLOWS_MANAGE: "Create and publish approval workflows",
        },
        roles={},  # only the Admin group's members use it
        admin_permissions=(P.ADMINISTRATION_USE, P.USERS_MANAGE, P.GROUPS_MANAGE, P.SYSTEMS_MANAGE, P.AUDIT_VIEW,
                           P.WORKFLOWS_MANAGE),
    ),
    SystemDef(
        code=SystemCode.KNOWLEDGE_BASES,
        name="Knowledge Bases",
        icon="book",
        nav_order=20,
        levels={ROOT: None, "KNOWLEDGE_BASE": ROOT},
        permissions={
            P.KB_USE: "Open Knowledge Bases",
            P.KB_CREATE: "Create knowledge bases",
            P.KB_VIEW: "View a knowledge base: its items and sync history",
            P.KB_MANAGE: "Change, sync and delete a knowledge base",
        },
        roles={
            ROOT: (
                RoleDef("USER", "User", "Can open Knowledge Bases and see the ones shared with them.", (P.KB_USE,)),
            ),
            "KNOWLEDGE_BASE": (
                RoleDef("OWNER", "Owner", "Changes, syncs and deletes the knowledge base. Its creator is one.",
                        (P.KB_VIEW, P.KB_MANAGE)),
                RoleDef("VIEWER", "Viewer", "Sees the knowledge base's items and sync history.", (P.KB_VIEW,)),
            ),
        },
        admin_permissions=(P.KB_USE, P.KB_CREATE),  # and so, like Spaces' admins, see and manage every one
        everyone_role="USER",  # everyone sees the module; each knowledge base is still shared by its owners
    ),
    SystemDef(
        code=SystemCode.SPACES,
        name="Spaces",
        icon="spaces",
        nav_order=10,
        levels={ROOT: None, "SPACE": ROOT},
        permissions={
            P.SPACES_USE: "Open Spaces",
            P.SPACE_CREATE: "Create spaces",
            P.SPACE_VIEW: "Open a space and see its published documents",
            P.SPACE_MANAGE: "Change a space's details, metadata fields and sharing; delete it",
            P.DOC_UPLOAD: "Upload documents, edit their metadata and submit them for approval",
            P.DOC_VIEW_ALL: "See documents in every status, drafts included",
            P.DOC_VIEW_SUBMITTED: "See submitted documents (pending, changes requested, approved, rejected)",
            P.DOC_APPROVE: "Approve, reject or request changes to submitted documents",
        },
        roles={
            ROOT: (
                RoleDef("USER", "User", "Can open Spaces and see the ones shared with them.", (P.SPACES_USE,)),
            ),
            "SPACE": (
                RoleDef("OWNER", "Owner", "Changes the space, its metadata fields and who it's shared with; deletes it. "
                        "Its creator is one.", (P.SPACE_VIEW, P.SPACE_MANAGE)),
                RoleDef("MAKER", "Maker", "Uploads documents, edits their metadata and submits them for approval.",
                        (P.SPACE_VIEW, P.DOC_UPLOAD, P.DOC_VIEW_ALL)),
                RoleDef("CHECKER", "Checker", "Approves, rejects or requests changes to what makers submit.",
                        (P.SPACE_VIEW, P.DOC_VIEW_SUBMITTED, P.DOC_APPROVE)),
                RoleDef("VIEWER", "Viewer", "Sees the space's published documents.", (P.SPACE_VIEW,)),
            ),
        },
        admin_permissions=(P.SPACES_USE, P.SPACE_CREATE),  # and so see, change and share every space
        everyone_role="USER",  # everyone sees the module; each space is still shared by its owners
    ),
    SystemDef(
        code=SystemCode.DATA_PRODUCTS,
        name="Product Dashboard",
        icon="database",
        nav_order=22,  # after Knowledge Bases: the Data Product Factory group sits between the two others
        levels={ROOT: None, "BUSINESS_DOMAIN": ROOT, "DATA_PRODUCT": ROOT},
        permissions={
            P.DP_USE: "Open the Product Dashboard",
            P.DP_CREATE: "Create business domains and data products",
            P.DP_VIEW: "View a data product: its tables, contracts and check results",
            P.DP_MANAGE: "Manage a business domain or a data product, and who it's shared with",
        },
        roles={
            ROOT: (
                RoleDef("USER", "User", "Can open the Product Dashboard and see the data products shared with them.",
                        (P.DP_USE,)),
            ),
            "BUSINESS_DOMAIN": (
                RoleDef("OWNER", "Owner", "Changes the business domain and who it's shared with; deletes it. Its data products "
                        "are shared on their own.", (P.DP_VIEW, P.DP_MANAGE)),
                RoleDef("VIEWER", "Viewer", "Sees the business domain.", (P.DP_VIEW,)),
            ),
            "DATA_PRODUCT": (
                RoleDef("OWNER", "Owner", "Manages the data product and who it's shared with. Its creator is one.",
                        (P.DP_VIEW, P.DP_MANAGE)),
                RoleDef("VIEWER", "Viewer", "Sees the data product's tables, contracts and check results.", (P.DP_VIEW,)),
            ),
        },
        admin_permissions=(P.DP_USE, P.DP_CREATE),  # and so see and manage every data product
        everyone_role="USER",  # everyone sees the module; each data product is still shared by its owners
    ),
    SystemDef(
        code=SystemCode.DOC_CHECKER,
        name="Document Checker",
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
    SystemDef(
        code=SystemCode.APPROVALS,
        name="Approvals",
        icon="approvals",
        nav_order=25,  # after Knowledge bases, before Document checker
        levels={ROOT: None},
        permissions={P.APPROVALS_USE: "Open Approvals: decide what is waiting for you"},
        roles={
            ROOT: (
                RoleDef("USER", "User", "Decides what is waiting for them. Shown only to people who can decide "
                        "something (e.g. checkers of a space).", (P.APPROVALS_USE,)),
            ),
        },
        everyone_role="USER",
    ),
    SystemDef(
        code=SystemCode.MARKETPLACE,
        name="Marketplace",
        icon="store",
        nav_order=23,  # after Data Product Factory (22), before Approvals (25): its group sits there
        levels={ROOT: None},
        permissions={P.MARKETPLACE_USE: "Open the Marketplace: the Data Product Catalog and Knowledge Product Catalog"},
        roles={
            ROOT: (
                RoleDef("USER", "User", "Browses the Data Product Catalog and Knowledge Product Catalog.", (P.MARKETPLACE_USE,)),
            ),
        },
        admin_permissions=(P.MARKETPLACE_USE,),  # the Admin group approves publishing (a workflow step: app.marketplace)
        everyone_role="USER",
    ),
]

ADMIN_SYSTEM = SystemCode.ADMINISTRATION
RETIRED_ROLE = "ADMIN"  # the ROOT role administrators held before the Admin group (grants removed at start-up)


def admin_permissions(system_code: str) -> frozenset[str]:
    """What the Admin group's members hold at this system's root."""
    s = system(system_code)
    return frozenset(s.admin_permissions) if s else frozenset()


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
        unknown = set(s.admin_permissions) - set(s.permissions)
        if unknown:
            raise ValueError(f"{s.code}: admin permissions of another system {sorted(unknown)}")
        if len(s.levels) > 1:  # has content below the root: needs the USER role for auto grants
            user = [r for r in s.roles.get(ROOT, ()) if r.code == USER_ROLE]
            if not user or use_permission(s.code) not in user[0].permissions:
                raise ValueError(f"{s.code}: needs a USER role at ROOT carrying {use_permission(s.code)}")
