import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.core.limits import TEXT_MAX as DESCRIPTION_MAX
from app.core.paging import Page


class ResolveIn(BaseModel):
    url: str = Field(min_length=1, max_length=2048, description="Link to a SharePoint document library")


class LibraryOut(BaseModel):
    drive_id: str
    root_item_id: str
    library_name: str
    site_name: str
    web_url: str


class PreviewOut(LibraryOut):
    """A library's top level, shown when its link is validated."""

    folders: int
    files: int


class EntryOut(BaseModel):
    """A folder or file in SharePoint (for picking what to sync)."""

    item_id: str
    name: str
    kind: Literal["FOLDER", "FILE"]
    size: int | None
    modified_at: datetime | None
    child_count: int | None


class BrowsePageOut(BaseModel):
    """One page of a folder; pass `next` back as ?cursor= for the next page (None: that was all)."""

    items: list[EntryOut]
    next: str | None


class ScopeIn(BaseModel):
    item_id: str = Field(min_length=1, max_length=256)
    kind: Literal["FOLDER", "FILE"]
    mode: Literal["INCLUDE", "EXCLUDE"] = "INCLUDE"
    path: str = Field(max_length=2048, description='In the library, e.g. "/Policies/Credit"; "" = the whole library (its root)')


Schedule = Literal["MANUAL", "DAILY"]
SyncTime = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description='"HH:MM", for DAILY')]
SyncDays = Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1, description="0 = Monday … 6 = Sunday")]


class NewKbOut(BaseModel):
    """The id a new knowledge base will have (shown while creating it), and its default paths."""

    id: uuid.UUID
    staging_path: str
    storage_base: str


class KbIn(BaseModel):
    id: uuid.UUID = Field(description="From GET /knowledge-bases/new-id: the knowledge base gets this id")
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=DESCRIPTION_MAX)
    library_url: str = Field(min_length=1, max_length=2048)
    sync_schedule: Schedule = "MANUAL"
    sync_time: SyncTime = "02:00"
    sync_days: SyncDays = [0, 1, 2, 3, 4, 5, 6]
    max_file_mb: int = Field(default=100, ge=1, le=10240)
    scope: list[ScopeIn] = Field(min_length=1)
    staging_path: str | None = Field(default=None, max_length=1024, description="Local folder the sync writes to; empty = default")
    storage_base: str | None = Field(default=None, max_length=1024, description="Final place: folder, s3:// or hdfs://; empty = default")


class KbPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)
    sync_schedule: Schedule | None = None
    sync_time: SyncTime | None = None
    sync_days: SyncDays | None = None
    max_file_mb: int | None = Field(default=None, ge=1, le=10240)
    scope: list[ScopeIn] | None = Field(default=None, min_length=1)
    staging_path: str | None = Field(default=None, max_length=1024, description="Local folder the sync writes to; empty = default")
    storage_base: str | None = Field(default=None, max_length=1024, description="Final place: folder, s3:// or hdfs://; empty = default")


class KbOut(BaseModel):
    id: uuid.UUID
    node_id: int = Field(description="Its access node, for /api/nodes/{node_id}/grants")
    name: str
    staging_path: str = Field(description="Local folder the sync writes to")
    storage_base: str = Field(description="Final place (folder, s3:// or hdfs://); a file is at storage_base + its path")
    description: str
    library_url: str
    library_name: str
    site_name: str
    sync_schedule: str
    sync_time: str
    sync_days: list[int]
    timezone: str = Field(description="The clock sync_time and sync_days are read on")
    max_file_mb: int
    sync_status: str = Field(description='"SYNCING", "READY", "PARTIAL" or "FAILED"')
    running: bool
    last_sync_at: datetime | None
    last_changed_at: datetime | None = Field(description="When a sync last added, changed or removed a file")
    next_sync_at: datetime | None
    created_by: str | None
    created_at: datetime
    updated_by: str | None
    updated_at: datetime = Field(description="When the settings last changed (not syncs)")
    files: dict[str, int] = Field(description="Files per status")
    permissions: list[str]


class KbStatsOut(BaseModel):
    """Across every knowledge base the person sees (not just this page)."""

    total: int
    changed_24h: int = Field(description="A sync added, changed or removed a file in the last 24 hours")
    synced_24h: int
    up_to_date: int = Field(description="Not running, and the last sync completed")
    running: int = Field(description="Syncing now (the page polls while this is above 0)")


class KbListOut(Page[KbOut]):
    can_create: bool
    mock: bool = Field(description="A local folder stands in for SharePoint (development)")
    timezone: str = Field(description="The clock daily syncs run on")
    stats: KbStatsOut
    staging_roots: list[str] = Field(description="Where staging paths may go; the first is the default root")
    storage_roots: list[str] = Field(description="Where storage bases may go; the first is the default root")
    copy_mode: str = Field(description='"manual" or "after_sync"')
    view_from: str = Field(description='Where the file viewer reads: "staging" or "storage"')


class ScopeOut(ScopeIn):
    pass


class KbDetailOut(KbOut):
    drive_id: str
    root_item_id: str
    scope: list[ScopeOut]


class ItemOut(BaseModel):
    item_id: str
    kind: str
    name: str
    path: str
    size: int | None
    modified_at: datetime | None
    status: str
    error: str | None
    synced_at: datetime | None
    location: str = Field(description="Where it is in storage: storage_base + path")
    has_local_copy: bool  # a copy is on disk: it can be viewed and is in the knowledge base


class RunOut(BaseModel):
    id: uuid.UUID
    trigger: str
    started_by: str | None
    started_at: datetime
    finished_at: datetime | None
    status: str
    error: str | None
    added: int
    modified: int
    unmodified: int
    deleted: int
    failed: int
    skipped: int
    blocked: int


class RunItemOut(BaseModel):
    """One file in a sync's report (a report is always about files)."""

    item_id: str
    path: str
    location: str = Field(description="Where it is in storage: storage_base + path")
    size: int | None
    status: str
    error: str | None


class RunDetailOut(RunOut):
    """The sync, and a page of its report's files (?q= path, ?status=, sorted)."""

    items: list[RunItemOut]
    total: int
    page: int
    page_size: int


class ApprovalFileOut(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    size: int
    sha256: str
    uploaded_by: str | None
    uploaded_at: datetime


class MemberPageOut(BaseModel):
    """A page of members, and how many owners there are in all (the last one can't be removed)."""

    items: list["MemberOut"]
    total: int
    page: int
    page_size: int
    owners: int


class MemberOut(BaseModel):
    id: int  # the grant
    principal_type: str  # USER or GROUP
    principal: str  # LAN ID or group code
    principal_name: str
    role: str  # OWNER or VIEWER
    granted_by: str | None
    granted_at: datetime


class PersonIn(BaseModel):
    """Exactly one of lan_id / group."""

    lan_id: str | None = Field(default=None, max_length=64)
    group: str | None = Field(default=None, max_length=64)


class MembersAddIn(BaseModel):
    """Share with these users and groups, each with this role: all of them, or none."""

    people: list[PersonIn] = Field(min_length=1, max_length=500)
    role: str = Field(description="OWNER or VIEWER")


class MemberPatch(BaseModel):
    role: str = Field(description="OWNER or VIEWER")


class CandidateOut(BaseModel):
    type: str  # USER or GROUP
    id: str  # LAN ID or group code
    name: str
    detail: str  # a user's department; a group's member count
    size: int | None = None  # a group's member count (None for a user)


MemberPageOut.model_rebuild()
