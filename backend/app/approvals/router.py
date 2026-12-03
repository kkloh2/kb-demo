"""Approval endpoints (the inbox).

    GET  /api/approvals                     a page of what waits for my decision (?q=, ?kind=), oldest first
    GET  /api/approvals/{task_id}           one of them (404 when it isn't waiting for me)
    POST /api/approvals/{task_id}/decision  {decision: approve | reject | request_changes, comment}
    POST /api/approvals/decisions           {task_ids, decision, comment}: the same for each, all or
                                            none (409: nothing decided)

Anyone signed in may call these; each only ever shows what the caller may decide (they hold the
task's permission at its node, and it isn't theirs). The navigation shows Approvals to people who
can decide something.
"""

import uuid

from fastapi import APIRouter, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approvals import hooks, service
from app.approvals.models import ApprovalRequest, ApprovalTask, Decision
from app.approvals.schemas import (
    ApprovalOut,
    ApprovalPageOut,
    BulkDecisionIn,
    BulkDecisionOut,
    DecisionIn,
    DecisionOut,
    KindOut,
    PersonRef,
    RequestHistoryOut,
    RoundOut,
)
from app.auth.dependencies import CurrentUser
from app.core.errors import InvalidRequest
from app.core.paging import Col, Paging, contains, page_list, page_of
from app.db.session import Db
from app.users import service as users
from app.users.models import User

router = APIRouter(prefix="/approvals", tags=["approvals"])

_DECISIONS = {"approve": Decision.APPROVED, "reject": Decision.REJECTED, "request_changes": Decision.CHANGES_REQUESTED}
MISSING = {404: {"description": "Not waiting for your decision"}}


def people(db: Session, ids: set[int | None]) -> dict[int, User]:
    ids = {i for i in ids if i is not None}
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def ref(u: User | None) -> PersonRef | None:
    return PersonRef(lan_id=u.lan_id, name=u.display_name or u.lan_id) if u else None


def _outs(db: Session, rows: list[tuple[ApprovalTask, ApprovalRequest]]) -> list[ApprovalOut]:
    who = people(db, {t.submitted_by_id for t, _ in rows} | {r.maker_id for _, r in rows})
    return [
        ApprovalOut(id=t.id, request_id=r.id, kind=r.kind, kind_label=hooks.kind(r.kind).label, title=r.title,
                    step=t.name, round=t.round, subject_id=r.subject_id, subject_version=r.subject_version,
                    maker=ref(who.get(r.maker_id)), submitted_by=ref(who.get(t.submitted_by_id)),
                    submitted_at=r.last_submitted_at or t.created_at, details=r.details or {})
        for t, r in rows
    ]


# The same columns for every kind: what a feature stores in `details` is its own business.
APPROVAL_SORT = {"title": Col(lambda a: a.title), "kind": Col(lambda a: a.kind_label),
                 "by": Col(lambda a: a.submitted_by.name if a.submitted_by else None), "at": Col(lambda a: a.submitted_at)}


@router.get("", response_model=ApprovalPageOut)
def list_approvals(db: Db, p: CurrentUser, pg: Paging, kind: str | None = None) -> ApprovalPageOut:
    """A page of what waits for my decision (oldest first by default). ?q= searches the title and who
    submitted it; ?kind= one registered approval kind. `kinds` lists every registered kind, for the filter."""
    every = _outs(db, service.inbox(db, users.actor(db, p.lan_id)))
    shown = [a for a in every if not kind or a.kind == kind]
    items, total = page_list(shown, pg, APPROVAL_SORT, "at", lambda a, q: contains(
        q, a.title, a.submitted_by.name if a.submitted_by else None))
    kinds = sorted((KindOut(code=k.code, label=k.label) for k in hooks.kinds()), key=lambda k: k.label.casefold())
    return ApprovalPageOut(**page_of(items, total, pg), kinds=kinds)


@router.get("/{task_id}", response_model=ApprovalOut, responses=MISSING)
def get_approval(task_id: uuid.UUID, db: Db, p: CurrentUser) -> ApprovalOut:
    return _outs(db, [service.inbox_item(db, users.actor(db, p.lan_id), task_id)])[0]


def _decision(text: str) -> Decision:
    decision = _DECISIONS.get(text.strip().lower())
    if decision is None:
        raise InvalidRequest("decision is approve, reject or request_changes.")
    return decision


@router.post("/decisions", response_model=BulkDecisionOut,
             responses={409: {"description": "One is no longer waiting for you: nothing decided"}})
def decide_many(body: BulkDecisionIn, db: Db, p: CurrentUser) -> BulkDecisionOut:
    done = service.decide_many(db, users.actor(db, p.lan_id), body.task_ids, _decision(body.decision), body.comment)
    return BulkDecisionOut(decided=len(done))


@router.post("/{task_id}/decision", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
             responses={**MISSING, 409: {"description": "Already decided"}})
def decide(task_id: uuid.UUID, body: DecisionIn, db: Db, p: CurrentUser) -> Response:
    service.decide(db, users.actor(db, p.lan_id), task_id, _decision(body.decision), body.comment)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def history_out(db: Session, items: list[service.History]) -> list[RequestHistoryOut]:
    """For features that show a subject's approval history (e.g. a document's)."""
    rounds = [x for h in items for x in h.rounds]
    who = people(db, {x.task.submitted_by_id for x in rounds} | {x.decision.decided_by_id for x in rounds if x.decision})
    return [
        RequestHistoryOut(
            id=h.request.id, status=h.request.status, subject_version=h.request.subject_version,
            submitted_at=h.request.submitted_at, completed_at=h.request.completed_at,
            rounds=[RoundOut(round=x.task.round, step=x.task.name, status=x.task.status, outcome=x.task.outcome,
                             submitted_by=ref(who.get(x.task.submitted_by_id)), submitted_at=x.task.created_at,
                             decision=DecisionOut(decision=x.decision.decision, comment=x.decision.comment,
                                                  decided_by=ref(who.get(x.decision.decided_by_id)),
                                                  decided_at=x.decision.decided_at) if x.decision else None)
                    for x in h.rounds],
        )
        for h in items
    ]
