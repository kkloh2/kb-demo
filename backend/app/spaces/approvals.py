"""Spaces and Approvals: submitting documents, and what a decision does to them.

    KIND                    the SPACE_DOCUMENT approval kind (registered in app.main)
    submit(...)             send documents for approval, all or none
    on_decided(...)         approved: published (metadata frozen); rejected or changes requested:
                            back with the makers
    cancel(...)             a document or space went away: close its open request
    history(...)            a document's requests, rounds and decisions

Who decides: anyone holding spaces.document.approve (the Checker role) on the space, directly or
through a group, except whoever uploaded the version and whoever submitted a round.
"""

import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.approvals import hooks as approval_hooks
from app.approvals import service as approvals
from app.approvals.models import ApprovalDecision, ApprovalRequest, Decision
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.db.base import utcnow
from app.spaces import metadata, service, versions
from app.spaces.documents import _audit, _query, label
from app.spaces.models import DocumentStatus, Space, SpaceDocument
from app.users.catalog import P, SystemCode
from app.users.models import HierarchyNode, User

S = DocumentStatus
KIND = "SPACE_DOCUMENT"
SUBMITTABLE = {S.DRAFT.value, S.CHANGES_REQUESTED.value, S.REJECTED.value}


def _path(doc: SpaceDocument) -> str:
    return "/".join(x for x in (doc.folder, doc.filename) if x)


def _details(space: Space, node: HierarchyNode, doc: SpaceDocument, maker: User | None) -> dict:
    """What the Approvals inbox lists, stored on the request."""
    return {"space_id": str(space.id), "space_name": node.name, "document_id": str(doc.id), "folder": doc.folder,
            "filename": doc.filename, "version": doc.version, "size_bytes": doc.size_bytes,
            "content_type": doc.content_type, "uploaded_by": (maker.display_name or maker.lan_id) if maker else None}


def submit(db: Session, user: User, space_id: uuid.UUID, ids: list[uuid.UUID],
           expected: dict[uuid.UUID, str] | None = None) -> list[SpaceDocument]:
    """Send documents for approval: drafts, rejected ones and ones back for changes (the next
    round of their request). All or none: if one can't go, or changed since the person looked
    (`expected`: id -> the status they saw), nothing is submitted. Commits."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise InvalidRequest("Choose at least one document.")
    space, node = service.require_space(db, space_id)
    a = service.access_to(db, user, node)
    found = {d.id: d for d in db.scalars(_query(space_id).where(SpaceDocument.id.in_(ids)))}
    missing = [str(i) for i in ids if i not in found or found[i].status not in a.visible_statuses()]
    if missing:
        raise NotFound(f"No document {', '.join(missing)} in this space.")
    docs = [found[i] for i in ids]
    blocked = [f"{d.filename} is {label(d.status)}" for d in docs if d.status not in SUBMITTABLE]
    changed = [d.filename for d in docs if expected and expected.get(d.id) not in (None, d.status)]
    if blocked or changed:
        why = blocked + [f"{n} changed since you looked" for n in changed]
        raise Conflict("Nothing was submitted: " + "; ".join(why[:10]) + ".")

    now = utcnow()
    makers = {u.id: u for u in db.scalars(select(User).where(User.id.in_({d.maker_id for d in docs if d.maker_id})))}
    try:
        for d in docs:
            seen = d.status
            # Claim it: if someone else submitted or changed it meanwhile, the whole batch stops.
            claimed = db.execute(update(SpaceDocument).where(SpaceDocument.id == d.id, SpaceDocument.status == seen)
                                 .values(status=S.PENDING.value, submitted_at=now, updated_at=now)
                                 .execution_options(synchronize_session=False)).rowcount
            if claimed != 1:
                raise Conflict(f"Nothing was submitted: {d.filename} changed meanwhile.")
            db.refresh(d)
            request = approvals.submit(db, KIND, subject_id=str(d.id), subject_version=d.version, node_id=node.id,
                                       title=_path(d), maker_id=d.maker_id, submitter=user,
                                       details=_details(space, node, d, makers.get(d.maker_id)))
            d.latest_approval_request_id = request.id
            versions.sync_head(db, d)
        _audit(db, "space.documents_submitted", user, node, space, "space", space.id,
               files=[{"name": _path(d), "version": d.version} for d in docs])
        db.commit()
    except Exception:
        db.rollback()
        raise
    return docs


def on_decided(db: Session, request: ApprovalRequest, decision: Decision, by: User, comment: str | None) -> None:
    """A checker decided on the Approvals page. Runs inside the decision's transaction."""
    doc = db.get(SpaceDocument, uuid.UUID(request.subject_id))
    if doc is None or doc.deleted_at is not None or doc.status != S.PENDING.value or doc.version != request.subject_version:
        raise Conflict(f"{request.title} isn't waiting for approval any more.")
    now = utcnow()
    if decision == Decision.APPROVED:
        doc.status, doc.approved_version = S.APPROVED.value, doc.version
        metadata.freeze(db, doc)
    elif decision == Decision.REJECTED:
        doc.status = S.REJECTED.value
    else:
        doc.status = S.CHANGES_REQUESTED.value
    doc.updated_at = now
    versions.sync_head(db, doc)


def cancel(db: Session, docs: list[SpaceDocument], by: User | None, reason: str) -> None:
    """Close the documents' open requests (deleted, discarded, or their space deleted). The caller commits."""
    for d in docs:
        approvals.cancel_subject(db, KIND, str(d.id), by, reason)


def cancel_space(db: Session, space: Space, by: User) -> None:
    cancel(db, list(db.scalars(_query(space.id))), by, "The space was deleted.")


def history(db: Session, doc: SpaceDocument, a: service.SpaceAccess) -> list[approvals.History]:
    """Makers and checkers see every request; viewers only the one that approved what they see."""
    items = approvals.history(db, KIND, str(doc.id))
    if a.sees_versions:
        return items
    return [h for h in items if h.request.status == "APPROVED" and h.request.subject_version == doc.approved_version]


def last_decisions(db: Session, docs: list[SpaceDocument]) -> dict[uuid.UUID, ApprovalDecision]:
    """Each document's latest request's most recent decision (for "changes requested: …")."""
    by_request = {d.latest_approval_request_id: d.id for d in docs if d.latest_approval_request_id}
    found = approvals.latest_decisions(db, set(by_request))
    return {by_request[rid]: dec for rid, dec in found.items()}


KIND_DEF = approval_hooks.ApprovalKind(code=KIND, label="Document", system_code=SystemCode.SPACES,
                                       permission=P.DOC_APPROVE, on_decided=on_decided)
