import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.core.paging import Page

from app.spaces.service import DESCRIPTION_MAX


class MetadataPair(BaseModel):
    label: str = Field(min_length=1, max_length=64, description='e.g. "Country"')
    value: str = Field(default="", max_length=512, description='e.g. "Singapore"')


class SpaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=DESCRIPTION_MAX)
    metadata: list[MetadataPair] = Field(default_factory=list, description="The space's metadata fields and values")


class SpacePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)


class SpaceAccessOut(BaseModel):
    """What the caller may do here, for the UI. The server checks again on every request."""

    roles: list[str]
    manage: bool = Field(description="Change it, its metadata fields and sharing; delete it")
    upload: bool = Field(description="Upload documents and edit their metadata")
    in_progress: bool = Field(description="Sees documents that aren't approved yet")
    versions: bool = Field(description="Sees every version of a document")


class SpaceOut(BaseModel):
    id: uuid.UUID
    node_id: int
    name: str
    description: str
    created_by: str | None
    created_at: datetime
    updated_by: str | None
    updated_at: datetime
    published: int = Field(description="Published documents")
    in_progress: int = Field(description="Documents in progress the caller can see")
    access: SpaceAccessOut


class SpaceDetailOut(SpaceOut):
    metadata: list[MetadataPair]


class SpaceStatsOut(BaseModel):
    """Across every space the person sees (not just this page)."""

    spaces: int
    published: int
    in_progress: int
    updated_24h: int


class SpaceListOut(Page[SpaceOut]):
    can_create: bool = Field(description="A platform administrator: may create spaces and manage any of them")
    stats: SpaceStatsOut


# --------------------------------------------------------------------------- sharing


class SpaceMemberOut(BaseModel):
    principal_type: str  # USER or GROUP
    principal: str  # LAN ID or group code
    principal_name: str
    roles: list[str]
    granted_by: str | None
    granted_at: datetime


class MemberPageOut(Page[SpaceMemberOut]):
    owners: int = Field(description="How many owners it has (the last one can't be removed)")


class SpaceMemberIn(BaseModel):
    """Exactly one of lan_id / group. roles: exactly these ([] stops sharing with them)."""

    lan_id: str | None = Field(default=None, max_length=64)
    group: str | None = Field(default=None, max_length=64)
    roles: list[str] = Field(description="OWNER, MAKER, CHECKER, VIEWER")


class PersonIn(BaseModel):
    """Exactly one of lan_id / group."""

    lan_id: str | None = Field(default=None, max_length=64)
    group: str | None = Field(default=None, max_length=64)


class SpaceMembersAddIn(BaseModel):
    """Add these users and groups, each with these roles: all of them, or none."""

    people: list[PersonIn] = Field(min_length=1, max_length=500)
    roles: list[str] = Field(min_length=1, description="OWNER, MAKER, CHECKER, VIEWER")


class CandidateOut(BaseModel):
    type: str  # USER or GROUP
    id: str  # LAN ID or group code
    name: str
    detail: str  # a user's department; a group's member count
    size: int | None = None  # a group's member count (Everyone: every active user); None for a user


# --------------------------------------------------------------------------- documents


class MetadataEntryOut(BaseModel):
    field_id: uuid.UUID
    label: str
    value: str | None = Field(description="null when the maker removed the field")
    state: str = Field(description="inherited, overridden, removed, own (the document's own field) or suggested")
    space_value: str | None = Field(description="For overridden or removed: the space's current value")
    space_field: bool
    overridable: bool


class DocumentActionsOut(BaseModel):
    submit: bool = Field(description="Send it for approval")
    edit: bool
    delete: bool
    discard: bool = Field(description="Throw away the latest version and go back to the one before")
    new_version: bool
    versions: bool = Field(description="May see every version")


class DocumentOut(BaseModel):
    id: uuid.UUID
    space_id: uuid.UUID
    folder: str
    filename: str
    content_type: str | None
    size_bytes: int
    status: str = Field(description="draft, pending_approval, changes_requested, approved or rejected")
    maker: str | None = Field(description="Who uploaded the version shown (LAN ID)")
    maker_name: str | None
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    metadata: list[MetadataEntryOut]
    actions: DocumentActionsOut
    version: int = Field(description="The version shown: the latest, or for viewers the latest approved one")
    uploaded_at: datetime = Field(description="When the shown version's file was uploaded")
    latest: bool = Field(description="False when an earlier, approved version is shown")
    approved_version: int | None
    outcome: str | None = Field(default=None, description="After an upload: new, replaced or version")
    last_decision: "LastDecisionOut | None" = Field(default=None, description="The latest request's latest decision")
    check: "DocumentCheckOut | None" = Field(default=None, description="The document check of the version shown "
                                             "(PDF and PowerPoint files only); its report is at .../check")


class DocumentCheckOut(BaseModel):
    """How the document checker scored the version shown, without its report."""

    status: str = Field(description="PENDING, RUNNING, DONE or FAILED")
    score: int | None
    grade: str | None
    finished_at: datetime | None


class LastDecisionOut(BaseModel):
    decision: str = Field(description="APPROVED, REJECTED or CHANGES_REQUESTED")
    comment: str | None
    decided_by: str | None = Field(description="Their name")
    decided_at: datetime


class FacetValueOut(BaseModel):
    value: str
    count: int = Field(description="Matching documents with this value, given the other filters")


class FacetOut(BaseModel):
    label: str
    values: list[FacetValueOut]


class DocumentPageOut(Page[DocumentOut]):
    subfolders: list[str] = Field(description="Browsing a folder (Published, no search or metadata filter): its "
                                              "subfolders' names; otherwise empty")
    facets: list[FacetOut] = Field(description="Published: metadata fields to filter by (the first few the documents carry)")
    folders: list[str] = Field(description="Every folder path in this list (e.g. for uploading into one)")


class VersionOut(BaseModel):
    number: int
    filename: str
    content_type: str | None
    size_bytes: int
    status: str
    uploaded_by: str | None
    uploaded_by_name: str | None
    created_at: datetime
    superseded_at: datetime | None
    discarded_at: datetime | None
    restored_from: int | None
    latest: bool
    approved: bool = Field(description="The latest approved version: what viewers see")
    can_restore: bool


class InheritedChange(BaseModel):
    field_id: uuid.UUID
    state: str = Field(description="inherit, override or remove")
    value: str | None = Field(default=None, max_length=512)


class MetadataUpdate(BaseModel):
    inherited: list[InheritedChange] = Field(default_factory=list)
    own: list[MetadataPair] = Field(default_factory=list)


class DocumentIds(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class SubmitIn(DocumentIds):
    expected: dict[uuid.UUID, str] = Field(default_factory=dict,
                                           description="id -> the status you saw; if one changed, nothing is submitted")


DocumentOut.model_rebuild()


class ConnectedKbOut(BaseModel):
    """A knowledge base connected to the space (read-only there)."""

    kb_id: uuid.UUID
    name: str
    site_name: str
    library_name: str
    files: int = Field(description="Files in it now (deleted ones not counted)")
    sync_status: str
    running: bool
    last_sync_at: datetime | None
    connected_by: str | None
    connected_at: datetime
    can_open: bool = Field(description="The caller can view the knowledge base itself (needed to open its files)")


class KbCandidateOut(BaseModel):
    kb_id: uuid.UUID
    name: str
    site_name: str
    library_name: str
    updated_at: datetime
    last_sync_at: datetime | None


class ConnectKbIn(BaseModel):
    kb_ids: list[uuid.UUID] = Field(min_length=1, max_length=500, description="All or none")
