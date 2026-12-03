from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.core.limits import TEXT_MAX

# --------------------------------------------------------------------------- users


class DirectoryEntryOut(BaseModel):
    display_name: str
    email: str
    department: str
    title: str


class UserLookupOut(BaseModel):
    """Adding a user: are they one already, and what does the directory say about them?"""

    lan_id: str
    user: "UserOut | None" = Field(description="Already a user: their record (nothing to add)")
    directory: DirectoryEntryOut | None = Field(description="Their directory entry, when it could be read")


class UserOut(BaseModel):
    lan_id: str
    display_name: str
    email: str | None
    department: str
    title: str
    status: str = Field(description='"ACTIVE" or "INACTIVE"')
    deactivated_at: datetime | None
    last_login_at: datetime | None
    created_at: datetime


# --------------------------------------------------------------------------- groups


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str | None = Field(default=None, max_length=64, description="Defaults to the name, upper-case")
    description: str = Field(default="", max_length=TEXT_MAX)
    owners: list[str] = Field(min_length=1, description="LAN IDs; they become members")


class GroupPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=TEXT_MAX)


class MemberIn(BaseModel):
    is_owner: bool = False


class MembersAddIn(BaseModel):
    lan_ids: list[str] = Field(min_length=1, max_length=500, description="All of them, or none")


class MemberCandidateOut(BaseModel):
    lan_id: str
    display_name: str
    department: str


class MemberOut(BaseModel):
    lan_id: str
    display_name: str
    status: str
    is_owner: bool
    added_at: datetime


class GroupOut(BaseModel):
    code: str
    name: str
    kind: str = Field(description='"MANAGED" or "EVERYONE"')
    description: str
    member_count: int | None = Field(description="None for EVERYONE (every active user)")
    can_manage: bool = Field(description="Whether the caller may change it")


class GroupDetailOut(GroupOut):
    members: list[MemberOut]


# --------------------------------------------------------------------------- systems, roles, grants


class RoleOut(BaseModel):
    system: str
    node_type: str
    code: str
    name: str
    description: str
    permissions: list[str]


class PermissionOut(BaseModel):
    system: str
    code: str
    name: str


class CatalogOut(BaseModel):
    roles: list[RoleOut]
    permissions: list[PermissionOut]


class SystemOut(BaseModel):
    code: str
    name: str
    icon: str
    nav_order: int
    in_nav: bool
    root_node_id: int
    levels: dict[str, str | None] = Field(description="Node type -> parent type")


class GrantIn(BaseModel):
    """Exactly one of lan_id / group."""

    lan_id: str | None = None
    group: str | None = Field(default=None, description='A group code, e.g. "EVERYONE"')
    role: str

    @model_validator(mode="after")
    def _one_principal(self) -> "GrantIn":
        if (self.lan_id is None) == (self.group is None):
            raise ValueError("Give exactly one of lan_id and group.")
        return self


class GrantOut(BaseModel):
    id: int
    node_id: int
    system: str
    node_type: str
    node_name: str
    role: str
    principal_type: str = Field(description='"USER" or "GROUP"')
    principal: str = Field(description="LAN ID or group code")
    principal_name: str
    source: str = Field(description='"MANUAL", "AUTO" or "BOOTSTRAP"')
    granted_by: str | None
    granted_at: datetime
    expires_at: datetime | None


class UserGrantOut(GrantOut):
    via: str = Field(description='"direct", or the code of the group it comes through')
    via_name: str
    active: bool = Field(description="False when expired or the user is inactive")


class UserAccessOut(BaseModel):
    user: UserOut
    modules: list[str]
    groups: list[dict[str, Any]]
    grants: list[UserGrantOut]


# --------------------------------------------------------------------------- me


class ModuleOut(BaseModel):
    code: str
    name: str
    icon: str
    node_id: int


class NodeAccessOut(BaseModel):
    node_id: int
    system: str
    node_type: str
    name: str
    roles: list[str]
    permissions: list[str]


class MyAccessOut(BaseModel):
    lan_id: str
    modules: list[ModuleOut] = Field(description="The navigation panel, in order")
    nodes: list[NodeAccessOut] = Field(description="Every node where the caller holds a role")

