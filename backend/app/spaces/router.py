"""Spaces endpoints.

    GET    /api/spaces                                   spaces.use (root)          a page of the spaces you have a role on (?q=), with stats
    POST   /api/spaces                                   spaces.create (root)       create one; you become its owner
    GET    /api/spaces/{id}                              spaces.view, or admin      details, metadata fields, your access
    PATCH  /api/spaces/{id}                              spaces.manage, or admin    name, description
    PUT    /api/spaces/{id}/metadata                     spaces.manage, or admin    [{label, value}]: exactly these fields
    DELETE /api/spaces/{id}                              spaces.manage, or admin    soft delete
    GET    /api/spaces/{id}/members                      spaces.manage, or admin    a page of its users or groups (?q=, ?role=, ?type=)
    GET    /api/spaces/{id}/members/candidates           spaces.manage, or admin    a page of users and groups to add
    POST   /api/spaces/{id}/members                      spaces.manage, or admin    add {people: [{lan_id | group}], roles}, all or none
    PUT    /api/spaces/{id}/members                      spaces.manage, or admin    set roles {lan_id | group, roles}; [] stops sharing
    GET    /api/spaces/{id}/documents                    spaces.view, or admin      ?view=all|published|in_progress
    POST   /api/spaces/{id}/documents                    spaces.document.upload     upload files or a folder (multipart)
    GET    /api/spaces/{id}/documents/{doc}              spaces.view, or admin      ?published=true: its approved version
    GET    /api/spaces/{id}/documents/{doc}/file         spaces.view, or admin      the version you see (?published, ?download)
    PUT    /api/spaces/{id}/documents/{doc}/metadata     spaces.document.upload     not when pending or approved
    POST   /api/spaces/{id}/documents/delete             spaces.document.upload     {ids}: soft delete, all or nothing
    GET    /api/spaces/{id}/documents/{doc}/versions     makers and checkers        every version
    GET    /api/spaces/{id}/documents/{doc}/versions/{n}/file
    POST   /api/spaces/{id}/documents/{doc}/versions/{n}/restore   spaces.document.upload   as the latest, a draft
    POST   /api/spaces/{id}/documents/{doc}/discard-version        spaces.document.upload   back to the one before
    POST   /api/spaces/{id}/documents/submit             spaces.document.upload     {ids, expected}: for approval, all or none
    GET    /api/spaces/{id}/documents/{doc}/history      spaces.view, or admin      its approval requests and decisions
    GET    /api/spaces/{id}/workflow                     spaces.manage, or admin    its approval workflow, and the choices
    PUT    /api/spaces/{id}/workflow                     spaces.manage, or admin    {workflow_id}: use another one
    GET    /api/spaces/{id}/knowledge-bases              spaces.view, or admin      the connected ones (paged; can_open each)
    GET    /api/spaces/{id}/knowledge-bases/candidates   spaces.manage, or admin    a page of ones you can open, not connected yet
    POST   /api/spaces/{id}/knowledge-bases              spaces.manage, or admin    {kb_ids}: connect ones you can open, all or none
    DELETE /api/spaces/{id}/knowledge-bases/{kb_id}      spaces.manage, or admin    disconnect it

"Admin" is a platform administrator of Spaces (spaces.create at the root). Decisions are made on
the Approvals page (app/approvals), by checkers of the space.
"""

import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.auth.dependencies import CurrentUser
from app.core.config import get_settings
from app.core.errors import InvalidRequest
from app.core.paging import Col, Page, Paging, contains, page_list, page_of
from app.db.base import utcnow
from app.db.session import Db
from app.doc_checker import service as doc_checks
from app.spaces import documents as docs
from app.approvals.router import history_out
from app.approvals.schemas import RequestHistoryOut
from app.spaces import approvals as space_approvals
from app.knowledge_bases import sync as kb_sync
from app.spaces import knowledge_bases as space_kbs
from app.spaces import members, metadata, service, versions
from app.workflows import engine
from app.workflows.schemas import NodeWorkflowIn, NodeWorkflowOut
from app.spaces.models import Space, SpaceDocumentVersion
from app.spaces.schemas import (
    CandidateOut,
    ConnectedKbOut,
    ConnectKbIn,
    DocumentActionsOut,
    DocumentCheckOut,
    DocumentIds,
    DocumentOut,
    DocumentPageOut,
    FacetOut,
    FacetValueOut,
    KbCandidateOut,
    LastDecisionOut,
    MetadataEntryOut,
    MetadataPair,
    MetadataUpdate,
    SpaceAccessOut,
    MemberPageOut,
    SpaceDetailOut,
    SpaceIn,
    SpaceListOut,
    SpaceMemberIn,
    SpaceMembersAddIn,
    SpaceMemberOut,
    SpaceOut,
    SpacePatch,
    SpaceStatsOut,
    SubmitIn,
    VersionOut,
)
from app.users import access, sharing
from app.users import service as users
from app.users.authorization import Can, Param, Root
from app.users.catalog import P, SystemCode
from app.users.models import HierarchyNode, User

router = APIRouter(prefix="/spaces", tags=["spaces"])
ROOT = Root(SystemCode.SPACES)
SPACE = Param("space_id", to_node=service.node_of)
DENIED = {403: {"description": "Caller lacks the permission"}}
MISSING = {404: {"description": "No such space (or document)"}}


def _lan(db, user_id: int | None) -> str | None:
    u = db.get(User, user_id) if user_id else None
    return u.lan_id if u else None


def _space_fields(db, user: User, space: Space, node: HierarchyNode, a: service.SpaceAccess, published: int,
                 progress: int) -> dict:
    return dict(
        id=space.id, node_id=node.id, name=node.name, description=space.description,
        created_by=_lan(db, space.created_by_id), created_at=space.created_at,
        updated_by=_lan(db, space.updated_by_id), updated_at=space.updated_at,
        published=published, in_progress=progress,
        access=SpaceAccessOut(roles=_roles(db, user, node), manage=a.manage,
                              upload=a.upload, in_progress=a.sees_in_progress, versions=a.sees_versions),
    )


def _detail(db, user: User, space_id: uuid.UUID) -> SpaceDetailOut:
    space, node = service.require_space(db, space_id)
    a = service.access_to(db, user, node)
    published, progress = service.counts(db, [(space, a)])[space.id]
    return SpaceDetailOut(**_space_fields(db, user, space, node, a, published, progress),
                          metadata=[MetadataPair(label=e.field.label, value=e.value)
                                    for e in metadata.space_entries(db, space.id)])


def _roles(db, user: User, node: HierarchyNode) -> list[str]:
    """The roles the caller holds on the space, directly or through a group."""
    held = {g.role_code for g in access._live_grants(db, user, [node.id])}
    return [r for r in members.ROLES if r in held]


# --------------------------------------------------------------------------- spaces


SPACE_SORT = {"name": Col(lambda s: s.name), "updated": Col(lambda s: s.updated_at, desc=True)}


@router.get("", response_model=SpaceListOut, responses=DENIED)
@Can(P.SPACES_USE, at=ROOT)
def list_spaces(db: Db, p: CurrentUser, pg: Paging) -> SpaceListOut:
    """A page of the spaces the person has a role on (platform admins: every space); ?q= name or
    description. `stats` covers all of them."""
    me = users.actor(db, p.lan_id)
    rows = service.visible(db, me)
    counted = service.counts(db, [(s, a) for s, _, a in rows])
    every = [SpaceOut(**_space_fields(db, me, s, n, a, *counted[s.id])) for s, n, a in rows]
    since = utcnow() - timedelta(days=1)
    stats = SpaceStatsOut(spaces=len(every), published=sum(s.published for s in every),
                          in_progress=sum(s.in_progress for s in every if s.access.in_progress),
                          updated_24h=sum(1 for s in every if s.updated_at >= since))
    items, total = page_list(every, pg, SPACE_SORT, "name", lambda s, q: contains(q, s.name, s.description))
    return SpaceListOut(**page_of(items, total, pg), can_create=service.is_platform_admin(db, me), stats=stats)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=SpaceDetailOut,
             responses={**DENIED, 409: {"description": "A space with this name exists"}})
@Can(P.SPACE_CREATE, at=ROOT)
def create_space(body: SpaceIn, db: Db, p: CurrentUser, response: Response) -> SpaceDetailOut:
    me = users.actor(db, p.lan_id)
    space = service.create(db, me, name=body.name, description=body.description,
                           fields=[(m.label, m.value) for m in body.metadata])
    response.headers["Location"] = f"/api/spaces/{space.id}"
    return _detail(db, me, space.id)


@router.get("/{space_id}", response_model=SpaceDetailOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def get_space(space_id: uuid.UUID, db: Db, p: CurrentUser) -> SpaceDetailOut:
    return _detail(db, users.actor(db, p.lan_id), space_id)


@router.patch("/{space_id}", response_model=SpaceDetailOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def update_space(space_id: uuid.UUID, body: SpacePatch, db: Db, p: CurrentUser) -> SpaceDetailOut:
    me = users.actor(db, p.lan_id)
    service.update(db, me, space_id, name=body.name, description=body.description)
    return _detail(db, me, space_id)


@router.put("/{space_id}/metadata", response_model=SpaceDetailOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def set_space_metadata(space_id: uuid.UUID, body: list[MetadataPair], db: Db, p: CurrentUser) -> SpaceDetailOut:
    """Make the space's metadata fields exactly these, in this order. Documents not yet approved get
    the new values (unless a maker changed them); approved ones keep theirs."""
    me = users.actor(db, p.lan_id)
    service.set_metadata(db, me, space_id, [(m.label, m.value) for m in body])
    return _detail(db, me, space_id)


@router.delete("/{space_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
               responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def delete_space(space_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.delete(db, users.actor(db, p.lan_id), space_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- sharing


def _member_out(db, m: members.Member) -> SpaceMemberOut:
    who = m.principal
    if who.user is not None:
        principal = dict(principal_type="USER", principal=who.user.lan_id, principal_name=who.user.display_name or who.user.lan_id)
    else:
        principal = dict(principal_type="GROUP", principal=who.group.code, principal_name=who.group.name)
    return SpaceMemberOut(roles=m.roles, granted_by=_lan(db, m.granted_by_id), granted_at=m.granted_at, **principal)


MEMBER_SORT = {"name": Col(lambda m: m.principal_name), "id": Col(lambda m: m.principal),
               "type": Col(lambda m: m.principal_type), "roles": Col(lambda m: ",".join(str(members.ROLES.index(r)) for r in m.roles)),
               "by": Col(lambda m: m.granted_by), "at": Col(lambda m: m.granted_at, desc=True)}


@router.get("/{space_id}/members", response_model=MemberPageOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def list_members(space_id: uuid.UUID, db: Db, pg: Paging, role: str | None = None,
                 type: Annotated[Literal["USER", "GROUP"] | None, Query(description="Only users or only groups")] = None,
                 ) -> MemberPageOut:
    """A page of the users and groups added to it (owners only); ?q= name or LAN ID / group code, ?role= one role,
    ?type= USER or GROUP. `owners` counts every owner (the last one can't be removed)."""
    _, node = service.require_space(db, space_id)
    every = [_member_out(db, m) for m in members.listed(db, node)]
    shown = [m for m in every if (not role or role in m.roles) and (type is None or m.principal_type == type)]
    items, total = page_list(shown, pg, MEMBER_SORT, "name", lambda m, q: contains(q, m.principal_name, m.principal))
    return MemberPageOut(**page_of(items, total, pg), owners=sum(1 for m in every if "OWNER" in m.roles))


CANDIDATE_PEOPLE_SORT = {"name": Col(lambda c: c.name), "id": Col(lambda c: c.id), "type": Col(lambda c: c.type),
                         "detail": Col(lambda c: c.detail), "size": Col(lambda c: c.size, desc=True)}


@router.get("/{space_id}/members/candidates", response_model=Page[CandidateOut], responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def member_candidates(space_id: uuid.UUID, db: Db, pg: Paging,
                      type: Annotated[Literal["USER", "GROUP"] | None, Query(description="Only users or only groups")] = None,
                      ) -> Page[CandidateOut]:
    """A page of the users and groups that can be added (no access yet; ?q= name, LAN ID, group or department)."""
    _, node = service.require_space(db, space_id)
    every = [CandidateOut(type=t, id=i, name=n, detail=d, size=z) for t, i, n, d, z in sharing.all_candidates(db, node)
             if type is None or t == type]
    items, total = page_list(every, pg, CANDIDATE_PEOPLE_SORT, "name", lambda c, q: contains(q, c.name, c.id, c.detail))
    return Page[CandidateOut](**page_of(items, total, pg))


@router.post("/{space_id}/members", status_code=status.HTTP_201_CREATED, response_model=list[SpaceMemberOut],
             responses={**DENIED, **MISSING, 409: {"description": "Already has access"}})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def add_members(space_id: uuid.UUID, body: SpaceMembersAddIn, db: Db, p: CurrentUser) -> list[SpaceMemberOut]:
    """Add users and groups, each with the same roles: all of them, or none if one can't be added."""
    _, node = service.require_space(db, space_id)
    me = users.actor(db, p.lan_id)
    for person in body.people:  # an error rolls back the ones before it
        who = sharing.resolve(db, person.lan_id, person.group, "space")
        members.set_roles(db, me, node, who, body.roles, adding=True)
    db.commit()
    return [_member_out(db, m) for m in members.listed(db, node)]


@router.put("/{space_id}/members", response_model=list[SpaceMemberOut],
            responses={**DENIED, **MISSING, 409: {"description": "The last owner"}})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def set_member_roles(space_id: uuid.UUID, body: SpaceMemberIn, db: Db, p: CurrentUser) -> list[SpaceMemberOut]:
    _, node = service.require_space(db, space_id)
    who = sharing.resolve(db, body.lan_id, body.group, "space")
    members.set_roles(db, users.actor(db, p.lan_id), node, who, body.roles)
    db.commit()
    return [_member_out(db, m) for m in members.listed(db, node)]


# --------------------------------------------------------------------------- documents


def outs(db, space: Space, items: list[versions.View], a: service.SpaceAccess,
         outcomes: dict[uuid.UUID, str] | None = None) -> list[DocumentOut]:
    """Each document as the person sees it (the latest version, or the latest approved one)."""
    entries = metadata.entries(db, [v.doc for v in items if v.latest], space)
    people = docs.makers(db, {v.maker_id for v in items})
    rows = {(r.document_id, r.number): r for r in db.scalars(select(SpaceDocumentVersion).where(
        SpaceDocumentVersion.document_id.in_([v.doc.id for v in items])))} if items else {}
    uploaded = {k: r.created_at for k, r in rows.items()}
    checks = doc_checks.space_checks(db, [r.id for r in rows.values()])
    decided = space_approvals.last_decisions(db, [v.doc for v in items if v.latest])
    deciders = docs.makers(db, {x.decided_by_id for x in decided.values()})
    out = []
    for v in items:
        d = v.doc
        act = docs.actions_for(db, v, a)
        last = decided.get(d.id) if v.latest else None
        by = deciders.get(last.decided_by_id) if last else None
        shown = entries.get(d.id, []) if v.latest else versions.entries_from_snapshot(v.snapshot)
        maker = people.get(v.maker_id)
        row = rows.get((d.id, v.version))
        check = checks.get(row.id) if row is not None else None
        out.append(DocumentOut(
            id=d.id, space_id=d.space_id, folder=d.folder, filename=v.filename, content_type=v.content_type,
            size_bytes=v.size_bytes, status=v.status, maker=maker.lan_id if maker else None,
            maker_name=(maker.display_name or maker.lan_id) if maker else None, created_at=d.created_at,
            updated_at=v.updated_at, submitted_at=v.submitted_at,
            metadata=[MetadataEntryOut(**e.__dict__) for e in shown],
            actions=DocumentActionsOut(submit=act.submit, edit=act.edit, delete=act.delete, discard=act.discard,
                                       new_version=act.new_version, versions=act.versions),
            version=v.version, uploaded_at=uploaded.get((d.id, v.version), d.created_at), latest=v.latest,
            approved_version=d.approved_version, outcome=(outcomes or {}).get(d.id),
            last_decision=LastDecisionOut(decision=last.decision, comment=last.comment,
                                          decided_by=(by.display_name or by.lan_id) if by else None,
                                          decided_at=last.decided_at) if last else None,
            check=DocumentCheckOut(status=check.status, score=check.score, grade=check.grade,
                                   finished_at=check.finished_at) if check else None,
        ))
    return out


def _one(db, user: User, space_id: uuid.UUID, doc_id: uuid.UUID, published: bool = False) -> DocumentOut:
    space, _, view, a = docs.get_view(db, user, space_id, doc_id, published)
    return outs(db, space, [view], a)[0]


def _file(path, filename: str, content_type: str | None, download: bool) -> FileResponse:
    return FileResponse(path, filename=filename, media_type=content_type or "application/octet-stream",
                        content_disposition_type="attachment" if download else "inline",
                        headers={"X-Content-Type-Options": "nosniff"})


DOC_SORT = {"name": Col(lambda d: d.filename), "location": Col(lambda d: d.folder), "status": Col(lambda d: d.status),
            "version": Col(lambda d: d.version, desc=True), "size": Col(lambda d: d.size_bytes, desc=True),
            "maker": Col(lambda d: d.maker_name),
            "updated": Col(lambda d: d.updated_at, desc=True)}
MAX_FACETS = 3  # metadata fields offered as filters: the first ones the documents carry


def _all_folders(items: list[DocumentOut]) -> list[str]:
    """Every folder path, with each one's parents ("A", "A/B", ...), sorted."""
    out: set[str] = set()
    for d in items:
        parts = d.folder.split("/") if d.folder else []
        out.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
    return sorted(out, key=str.casefold)


def _has(d: DocumentOut, label: str, value: str) -> bool:
    return any(m.label == label and m.value == value for m in d.metadata)


@router.get("/{space_id}/documents", response_model=DocumentPageOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def list_documents(space_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging,
                   view: Annotated[str, Query(description="all, published or in_progress")] = "all",
                   folder: Annotated[str | None, Query(max_length=512, description="Browse this folder (\"\" = top level); "
                                                       "ignored while searching or filtering by metadata")] = None,
                   doc_status: Annotated[str | None, Query(alias="status", description="One status")] = None,
                   meta: Annotated[list[str], Query(description="Label=Value, repeatable: documents with all of them")] = [],
                   ) -> DocumentPageOut:
    """A page of the documents, as the person sees them. ?q= searches names and folders (paths)."""
    space, _, seen, a = docs.list_documents(db, users.actor(db, p.lan_id), space_id, view)
    every = outs(db, space, seen, a)
    wanted = [tuple(m.split("=", 1)) for m in meta if "=" in m]
    s = pg.search

    def matches(d: DocumentOut, except_label: str | None = None) -> bool:
        if s and not contains(s, d.filename, d.folder):
            return False
        if doc_status and d.status != doc_status:
            return False
        return all(_has(d, lbl, val) for lbl, val in wanted if lbl != except_label)

    facets: list[FacetOut] = []
    if view == "published":
        labels: list[str] = []
        for d in every:
            for m in d.metadata:
                if m.value and m.label not in labels:
                    labels.append(m.label)
        for label in labels[:MAX_FACETS]:
            counts: dict[str, int] = {}
            for d in every:
                if matches(d, except_label=label):
                    v = next((m.value for m in d.metadata if m.label == label), None)
                    if v:
                        counts[v] = counts.get(v, 0) + 1
            facets.append(FacetOut(label=label, values=[FacetValueOut(value=v, count=n)
                                                        for v, n in sorted(counts.items(), key=lambda x: x[0].casefold())]))

    browsing = view == "published" and folder is not None and not s and not wanted
    subfolders: list[str] = []
    if browsing:
        prefix = f"{folder}/" if folder else ""
        subfolders = sorted({d.folder[len(prefix):].split("/")[0] for d in every
                             if d.folder.startswith(prefix) and d.folder != folder}, key=str.casefold)
        shown = [d for d in every if d.folder == folder]
    else:
        shown = [d for d in every if matches(d)]
    items, total = page_list(shown, pg, DOC_SORT, "name")
    return DocumentPageOut(**page_of(items, total, pg), subfolders=subfolders, facets=facets, folders=_all_folders(every))


@router.post("/{space_id}/documents", response_model=list[DocumentOut], status_code=status.HTTP_201_CREATED,
             responses={**DENIED, **MISSING, 409: {"description": "One is waiting for approval"}})
@Can(P.DOC_UPLOAD, at=SPACE)
def upload_documents(space_id: uuid.UUID, db: Db, p: CurrentUser,
                     files: Annotated[list[UploadFile], File(description="The files")],
                     paths: Annotated[list[str] | None, Form(description="Each file's path, same order")] = None,
                     ) -> list[DocumentOut]:
    """Upload files, or a folder (its structure is kept). Each new one is a draft with the space's
    metadata; a name already in its folder gets a new version. All or nothing."""
    if paths is not None and len(paths) != len(files):
        raise InvalidRequest("Send one path per file, or none.")
    limit = get_settings().spaces_max_upload_mb * 1024 * 1024
    incoming = [docs.IncomingFile(relative_path=paths[i] if paths else (f.filename or ""), content_type=f.content_type,
                                  data=f.file.read(limit + 1)) for i, f in enumerate(files)]
    me = users.actor(db, p.lan_id)
    uploaded = docs.upload(db, me, space_id, incoming)
    space, node = service.require_space(db, space_id)
    a = service.access_to(db, me, node)
    return outs(db, space, versions.views(db, [u.doc for u in uploaded], a), a, {u.doc.id: u.outcome for u in uploaded})


@router.get("/{space_id}/documents/{document_id}", response_model=DocumentOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def get_document(space_id: uuid.UUID, document_id: uuid.UUID, db: Db, p: CurrentUser,
                 published: bool = False) -> DocumentOut:
    return _one(db, users.actor(db, p.lan_id), space_id, document_id, published)


@router.get("/{space_id}/documents/{document_id}/file", response_class=FileResponse, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def document_file(space_id: uuid.UUID, document_id: uuid.UUID, db: Db, p: CurrentUser,
                  published: bool = False, download: bool = False) -> FileResponse:
    """The version the person sees (the latest, or for viewers the latest approved one)."""
    me = users.actor(db, p.lan_id)
    _, _, view, _ = docs.get_view(db, me, space_id, document_id, published)
    path = docs.file_path(view)
    docs.downloaded(db, me, space_id, view.doc, view.filename, view.version)
    return _file(path, view.filename, view.content_type, download)


@router.put("/{space_id}/documents/{document_id}/metadata", response_model=DocumentOut,
            responses={**DENIED, **MISSING, 409: {"description": "Pending or approved: locked"}})
@Can(P.DOC_UPLOAD, at=SPACE)
def update_metadata(space_id: uuid.UUID, document_id: uuid.UUID, body: MetadataUpdate, db: Db,
                    p: CurrentUser) -> DocumentOut:
    """Keep, override or remove each of the space's fields, and set the document's own fields."""
    me = users.actor(db, p.lan_id)
    docs.update_metadata(db, me, space_id, document_id, {c.field_id: (c.state, c.value) for c in body.inherited},
                         [(m.label, m.value) for m in body.own])
    return _one(db, me, space_id, document_id)


@router.post("/{space_id}/documents/delete", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
             responses={**DENIED, **MISSING, 409: {"description": "One can't be deleted: nothing deleted"}})
@Can(P.DOC_UPLOAD, at=SPACE)
def delete_documents(space_id: uuid.UUID, body: DocumentIds, db: Db, p: CurrentUser) -> Response:
    docs.delete_documents(db, users.actor(db, p.lan_id), space_id, body.ids)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{space_id}/documents/{document_id}/versions", response_model=list[VersionOut],
            responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def list_versions(space_id: uuid.UUID, document_id: uuid.UUID, db: Db, p: CurrentUser) -> list[VersionOut]:
    """Every version, newest first (makers and checkers; 404 for others)."""
    _, _, doc, a = docs.with_versions(db, users.actor(db, p.lan_id), space_id, document_id)
    items = versions.list_versions(db, doc)
    people = docs.makers(db, {v.uploaded_by_id for v in items})
    can_upload = a.upload and doc.status != "pending_approval"
    return [VersionOut(
        number=v.number, filename=v.filename, content_type=v.content_type, size_bytes=v.size_bytes, status=v.status,
        uploaded_by=people[v.uploaded_by_id].lan_id if v.uploaded_by_id in people else None,
        uploaded_by_name=(people[v.uploaded_by_id].display_name or people[v.uploaded_by_id].lan_id)
        if v.uploaded_by_id in people else None,
        created_at=v.created_at, superseded_at=v.superseded_at, discarded_at=v.discarded_at,
        restored_from=v.restored_from, latest=v.number == doc.version, approved=v.number == doc.approved_version,
        can_restore=can_upload and v.number != doc.version and v.discarded_at is None,
    ) for v in items]


@router.get("/{space_id}/documents/{document_id}/versions/{number}/file", response_class=FileResponse,
            responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def version_file(space_id: uuid.UUID, document_id: uuid.UUID, number: int, db: Db, p: CurrentUser,
                 download: bool = False) -> FileResponse:
    me = users.actor(db, p.lan_id)
    _, _, doc, _ = docs.with_versions(db, me, space_id, document_id)
    v = versions.get_version(db, doc, number)
    path = docs.file_path(v)
    docs.downloaded(db, me, space_id, doc, v.filename, number)
    return _file(path, v.filename, v.content_type, download)


@router.post("/{space_id}/documents/{document_id}/versions/{number}/restore", response_model=DocumentOut,
             responses={**DENIED, **MISSING, 409: {"description": "Waiting for approval, discarded, or already the latest"}})
@Can(P.DOC_UPLOAD, at=SPACE)
def restore_version(space_id: uuid.UUID, document_id: uuid.UUID, number: int, db: Db, p: CurrentUser) -> DocumentOut:
    me = users.actor(db, p.lan_id)
    docs.restore_version(db, me, space_id, document_id, number)
    return _one(db, me, space_id, document_id)


@router.post("/{space_id}/documents/{document_id}/discard-version", response_model=DocumentOut,
             responses={**DENIED, **MISSING, 409: {"description": "Approved, waiting, or no earlier version"}})
@Can(P.DOC_UPLOAD, at=SPACE)
def discard_version(space_id: uuid.UUID, document_id: uuid.UUID, db: Db, p: CurrentUser) -> DocumentOut:
    me = users.actor(db, p.lan_id)
    docs.discard_version(db, me, space_id, document_id)
    return _one(db, me, space_id, document_id)



@router.post("/{space_id}/documents/submit", response_model=list[DocumentOut],
             responses={**DENIED, **MISSING, 409: {"description": "One can't be submitted: nothing submitted"}})
@Can(P.DOC_UPLOAD, at=SPACE)
def submit_documents(space_id: uuid.UUID, body: SubmitIn, db: Db, p: CurrentUser) -> list[DocumentOut]:
    """Send drafts, rejected documents and ones back for changes to the space's checkers. All or none."""
    me = users.actor(db, p.lan_id)
    sent = space_approvals.submit(db, me, space_id, body.ids, body.expected)
    space, node = service.require_space(db, space_id)
    a = service.access_to(db, me, node)
    return outs(db, space, versions.views(db, sent, a), a)


@router.get("/{space_id}/documents/{document_id}/history", response_model=list[RequestHistoryOut],
            responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def document_history(space_id: uuid.UUID, document_id: uuid.UUID, db: Db, p: CurrentUser) -> list[RequestHistoryOut]:
    """Its approval requests, newest first, each with its rounds and decisions. Viewers see only the
    request that approved the version they see."""
    _, _, view, a = docs.get_view(db, users.actor(db, p.lan_id), space_id, document_id)
    return history_out(db, space_approvals.history(db, view.doc, a))


# --------------------------------------------------------------------------- approval workflow


def _workflow_out(db, node) -> NodeWorkflowOut:
    from app.workflows.router import summary  # keeps workflows' router out of the import path otherwise

    current = engine.flow_for(db, node.id, space_approvals.KIND)
    choices = engine.definitions(db, space_approvals.KIND)
    db.commit()  # the default flow may have been created just now
    return NodeWorkflowOut(current=summary(db, current), chosen=engine.binding(db, node.id, space_approvals.KIND) is not None,
                           choices=[summary(db, wf) for wf in choices])


@router.get("/{space_id}/workflow", response_model=NodeWorkflowOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def get_workflow(space_id: uuid.UUID, db: Db) -> NodeWorkflowOut:
    """The flow its documents' approvals go through, and the ones it could use instead."""
    _, node = service.require_space(db, space_id)
    return _workflow_out(db, node)


@router.put("/{space_id}/workflow", response_model=NodeWorkflowOut, responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def set_workflow(space_id: uuid.UUID, body: NodeWorkflowIn, db: Db, p: CurrentUser) -> NodeWorkflowOut:
    """Use another flow for new submissions. Ones already waiting finish on the flow they started on."""
    _, node = service.require_space(db, space_id)
    engine.bind(db, node, space_approvals.KIND, body.workflow_id, users.actor(db, p.lan_id))
    db.commit()
    return _workflow_out(db, node)


# --------------------------------------------------------------------------- connected knowledge bases


CONNECTED_SORT = {"name": Col(lambda k: k.name), "library": Col(lambda k: f"{k.site_name} {k.library_name}"),
                  "status": Col(lambda k: k.sync_status), "files": Col(lambda k: k.files, desc=True),
                  "last": Col(lambda k: k.last_sync_at, desc=True), "connected": Col(lambda k: k.connected_at, desc=True)}
CANDIDATE_SORT = {"name": Col(lambda k: k.name), "updated": Col(lambda k: k.updated_at, desc=True),
                  "last": Col(lambda k: k.last_sync_at, desc=True)}


@router.get("/{space_id}/knowledge-bases", response_model=Page[ConnectedKbOut], responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def list_connected_kbs(space_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging) -> Page[ConnectedKbOut]:
    """A page of the knowledge bases connected to the space (?q= name, site or library). `can_open`:
    whether you can view that knowledge base yourself, which opening its files needs."""
    space, _ = service.require_space(db, space_id)
    every = [ConnectedKbOut(kb_id=c.kb.id, name=c.node.name, site_name=c.kb.site_name, library_name=c.kb.library_name,
                            files=c.files, sync_status=c.kb.sync_status, running=kb_sync.is_running(c.kb.id),
                            last_sync_at=c.kb.last_sync_at, connected_by=_lan(db, c.link.connected_by_id),
                            connected_at=c.link.connected_at, can_open=c.can_open)
             for c in space_kbs.connected(db, users.actor(db, p.lan_id), space)]
    items, total = page_list(every, pg, CONNECTED_SORT, "name",
                             lambda k, q: contains(q, k.name, k.site_name, k.library_name))
    return Page[ConnectedKbOut](**page_of(items, total, pg))


@router.get("/{space_id}/knowledge-bases/candidates", response_model=Page[KbCandidateOut],
            responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def kb_candidates(space_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging) -> Page[KbCandidateOut]:
    """A page of the knowledge bases you can open that aren't connected yet (?q= name, site or library)."""
    space, _ = service.require_space(db, space_id)
    every = [KbCandidateOut(kb_id=kb.id, name=node.name, site_name=kb.site_name, library_name=kb.library_name,
                            updated_at=kb.updated_at, last_sync_at=kb.last_sync_at)
             for kb, node in space_kbs.candidates(db, users.actor(db, p.lan_id), space)]
    items, total = page_list(every, pg, CANDIDATE_SORT, "name",
                             lambda k, q: contains(q, k.name, k.site_name, k.library_name))
    return Page[KbCandidateOut](**page_of(items, total, pg))


@router.post("/{space_id}/knowledge-bases", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
             responses={**DENIED, **MISSING, 409: {"description": "Already connected"}})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def connect_kb(space_id: uuid.UUID, body: ConnectKbIn, db: Db, p: CurrentUser) -> Response:
    """Connect knowledge bases you can open: all of them, or none if one can't be."""
    space, node = service.require_space(db, space_id)
    me = users.actor(db, p.lan_id)
    for kb_id in dict.fromkeys(body.kb_ids):  # an error rolls back the ones before it
        space_kbs.connect(db, me, space, node, kb_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{space_id}/knowledge-bases/{kb_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
               responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=ROOT)
@Can(P.SPACE_MANAGE, at=SPACE)
def disconnect_kb(space_id: uuid.UUID, kb_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    space, node = service.require_space(db, space_id)
    space_kbs.disconnect(db, users.actor(db, p.lan_id), space, node, kb_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
