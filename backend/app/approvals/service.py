"""Approvals: submitting, the inbox, deciding, cancelling, and a subject's history.

    submit(...)               a feature asks for a decision (or the next round after changes)
    open_review(...)          a review step was reached (called by a feature's review step type)
    holds(...)                does someone hold a role at a node (and belong to a group)? for steps
    can_decide(db, user)      may decide something (the Approvals page is shown)
    inbox(db, user)           tasks waiting for the person's decision, oldest first
    inbox_item(db, user, id)  one of them (404 when it isn't waiting for them)
    decide / decide_many      record decisions (all or none); the workflow moves on
    cancel_subject(...)       the subject went away: close its open request
    history(db, kind, id)     every request for a subject, with its rounds, steps and decisions

Every request runs on a workflow (app.workflows): the flow its node uses for the kind (the kind's
default unless the node chose one). The flow ends at END:APPROVED or END:REJECTED, and the feature
hears about it through its kind's on_decided; a flow that comes back to the maker's step means
changes were requested. Any other END while submitting (e.g. END:UNAUTHORIZED) refuses the
submission. Deciders are worked out live from app.users grants.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.approvals import hooks
from app.approvals.models import (
    OPEN_REQUEST,
    ApprovalDecision,
    ApprovalRequest,
    ApprovalTask,
    Decision,
    RequestStatus,
    TaskStatus,
)
from app.audit import service as audit
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.db.base import utcnow
from app.users import access
from app.users.models import HierarchyNode, User, UserGroup
from app.workflows import engine
from app.workflows.models import InstanceStatus, StepInstance, WorkflowInstance

COMMENT_MAX = 4000
SUBJECT = "APPROVAL_REQUEST"  # what approvals' workflow instances run for
R = RequestStatus


class Refused(Conflict):
    """The workflow refused the submission (e.g. the submitter doesn't hold the role it needs)."""


def _audit(db: Session, action: str, request: ApprovalRequest, actor: User | None, **details) -> None:
    k = hooks.kind(request.kind)
    audit.record(db, action, actor_id=actor.id if actor else None, system_code=k.system_code, node_id=request.node_id,
                 target_type=request.kind.lower(), target_id=request.subject_id, request=str(request.id),
                 title=request.title, round=request.round, **details)


# --------------------------------------------------------------------------- who holds what


def holds(db: Session, user: User | None, node_id: int, role: str, group_code: str | None = None) -> str | None:
    """None when the person holds `role` at the node (directly or through a group) and, if given, is
    an active member of the group `group_code`; else why not, in words."""
    if user is None or not user.active:
        return "Nobody active did this."
    node = db.get(HierarchyNode, node_id)
    held = next((a.roles for a in access.nodes_of(db, user) if a.node.id == node_id), frozenset())
    where = node.name if node else "here"
    if role not in held:
        article = "an" if role[:1] in "AEIOU" else "a"
        return f"{user.display_name or user.lan_id} isn't {article} {role.lower()} of {where}."
    if group_code:
        group = db.scalar(select(UserGroup).where(UserGroup.code == group_code))
        if group is None or group.id not in access.group_ids_of(db, user):
            return f"{user.display_name or user.lan_id} isn't in the group {group.name if group else group_code}."
    return None


# --------------------------------------------------------------------------- submitting


def open_request(db: Session, kind: str, subject_id: str) -> ApprovalRequest | None:
    return db.scalar(select(ApprovalRequest).where(ApprovalRequest.kind == kind, ApprovalRequest.subject_id == subject_id,
                                                   ApprovalRequest.status.in_(OPEN_REQUEST)))


def request_of(db: Session, instance: WorkflowInstance) -> ApprovalRequest:
    request = db.get(ApprovalRequest, uuid.UUID(instance.subject_id))
    if request is None:
        raise NotFound("No such approval request.")
    return request


def _instance(db: Session, request: ApprovalRequest) -> WorkflowInstance | None:
    return db.get(WorkflowInstance, request.workflow_instance_id) if request.workflow_instance_id else None


def submit(db: Session, kind_code: str, *, subject_id: str, subject_version: int | None, node_id: int, title: str,
           maker_id: int | None, submitter: User, details: dict) -> ApprovalRequest:
    """Ask for a decision. If changes were requested on the subject's open request, this is that
    request's next round (the flow's waiting maker step is signalled); otherwise a new request on
    the flow the node uses. Raises Refused when the flow refuses it. The caller commits (or rolls
    back on an error)."""
    k = hooks.kind(kind_code)
    request = open_request(db, k.code, subject_id)
    if request is not None and request.status == R.PENDING.value:
        raise Conflict(f"{title} is already waiting for approval.")
    now = utcnow()
    if request is None:
        request = ApprovalRequest(kind=k.code, subject_id=subject_id, subject_version=subject_version, node_id=node_id,
                                  title=title, maker_id=maker_id, submitted_by_id=submitter.id, submitted_at=now,
                                  last_submitted_by_id=submitter.id, last_submitted_at=now, details=details)
        db.add(request)
        db.flush()
        _audit(db, "approval.submitted", request, submitter)
        instance = engine.start(db, node_id, k.code, SUBJECT, str(request.id), submitter)
        request.workflow_instance_id = instance.id
    else:
        request.round += 1
        request.status = R.PENDING.value
        request.subject_version, request.title, request.maker_id, request.details = subject_version, title, maker_id, details
        request.last_submitted_by_id, request.last_submitted_at = submitter.id, now
        _audit(db, "approval.resubmitted", request, submitter)
        instance = _instance(db, request)
        if instance is None or instance.status != InstanceStatus.RUNNING.value:
            raise Conflict(f"{title} can't be resubmitted: its approval isn't running.")
        engine.signal(db, instance, submitter)
    request.updated_at = now
    db.flush()
    return request


def open_review(db: Session, request: ApprovalRequest, si: StepInstance, step_name: str, role: str,
                group_code: str | None) -> ApprovalTask:
    """A review step was reached: a task for whoever holds `role` at the request's node (and is in
    the group, if named). Called by a feature's review step type."""
    group_id = db.scalar(select(UserGroup.id).where(UserGroup.code == group_code)) if group_code else None
    if group_code and group_id is None:
        raise Conflict(f"{step_name}: there's no user group {group_code!r} any more. Ask an administrator.")
    task = ApprovalTask(request_id=request.id, round=request.round, name=step_name, step_instance_id=si.id,
                        node_id=request.node_id, role_code=role, group_id=group_id,
                        submitted_by_id=request.last_submitted_by_id)
    db.add(task)
    request.status, request.updated_at = R.PENDING.value, utcnow()
    db.flush()
    return task


def _on_flow_end(db: Session, instance: WorkflowInstance, outcome: str, actor: Any, data: dict[str, Any]) -> None:
    """The request's flow reached END:<outcome> (registered with the engine in app.main)."""
    request = request_of(db, instance)
    if outcome not in (R.APPROVED.value, R.REJECTED.value):
        reason = data.get("reason") or f"the workflow ended with {outcome}"
        raise Refused(f"{request.title} can't be submitted: {reason}")
    now = utcnow()
    request.status, request.completed_at, request.updated_at = outcome, now, now
    hooks.kind(request.kind).on_decided(db, request, Decision(outcome), actor, data.get("comment"))


engine.on_end(SUBJECT, _on_flow_end)


# --------------------------------------------------------------------------- who decides


def _roles_by_node(db: Session, user: User) -> dict[str, set[int]]:
    """role code -> the (live) nodes where the person holds it."""
    out: dict[str, set[int]] = defaultdict(set)
    if not user.active:
        return out
    for a in access.nodes_of(db, user):
        if a.node.deleted_at is None:
            for r in a.roles:
                out[r].add(a.node.id)
    return out


def _waiting_for(db: Session, user: User):
    """Open tasks the person may decide now: theirs by role, node and group; not their own (unless
    the kind allows self-approval); not a later step of a round they already decided."""
    roles = _roles_by_node(db, user)
    if not roles:
        return None
    by_role = or_(*[(ApprovalTask.role_code == r) & ApprovalTask.node_id.in_(ids) for r, ids in roles.items()])
    groups = access.group_ids_of(db, user)
    submitted_a_round = select(ApprovalTask.request_id).where(ApprovalTask.submitted_by_id == user.id)
    self_ok = [k.code for k in hooks.kinds() if k.self_approval]
    decided = (select(ApprovalDecision.id).where(ApprovalDecision.request_id == ApprovalTask.request_id,
                                                 ApprovalDecision.round == ApprovalTask.round,
                                                 ApprovalDecision.decided_by_id == user.id).exists())
    return (
        select(ApprovalTask, ApprovalRequest)
        .join(ApprovalRequest, ApprovalRequest.id == ApprovalTask.request_id)
        .join(HierarchyNode, HierarchyNode.id == ApprovalTask.node_id)
        .where(ApprovalTask.status == TaskStatus.OPEN.value, by_role, HierarchyNode.deleted_at.is_(None),
               ApprovalTask.group_id.is_(None) | ApprovalTask.group_id.in_(groups),
               ApprovalRequest.kind.in_(self_ok) | ((ApprovalRequest.maker_id.is_(None) | (ApprovalRequest.maker_id != user.id))
                                                    & ApprovalRequest.id.not_in(submitted_a_round)), ~decided)
    )


def inbox(db: Session, user: User) -> list[tuple[ApprovalTask, ApprovalRequest]]:
    q = _waiting_for(db, user)
    return [] if q is None else [(t, r) for t, r in db.execute(q.order_by(ApprovalTask.created_at))]


def can_decide(db: Session, user: User) -> bool:
    """Holds a kind's deciding permission somewhere (e.g. a checker of a space), or something is
    waiting for them now (e.g. a workflow step for owners)."""
    wanted = {k.permission for k in hooks.kinds() if k.permission}
    if user.active and any(a.permissions & wanted for a in access.nodes_of(db, user) if a.node.deleted_at is None):
        return True
    q = _waiting_for(db, user)
    return q is not None and db.execute(q.limit(1)).first() is not None


def is_waiting_for(db: Session, user: User, kind: str, subject_id: str) -> bool:
    """Is a decision on this subject waiting for the person? (Then they may look at it, even if
    their role wouldn't otherwise show it, e.g. an owner's sign-off step.)"""
    q = _waiting_for(db, user)
    return q is not None and db.execute(
        q.where(ApprovalRequest.kind == kind, ApprovalRequest.subject_id == subject_id).limit(1)).first() is not None


def inbox_item(db: Session, user: User, task_id: uuid.UUID) -> tuple[ApprovalTask, ApprovalRequest]:
    q = _waiting_for(db, user)
    row = db.execute(q.where(ApprovalTask.id == task_id)).first() if q is not None else None
    if row is None:
        raise NotFound("That approval isn't waiting for your decision.")
    return row[0], row[1]


# --------------------------------------------------------------------------- deciding


def clean_comment(decision: Decision, comment: str | None) -> str | None:
    comment = (comment or "").strip()
    if len(comment) > COMMENT_MAX:
        raise InvalidRequest(f"Keep the comment under {COMMENT_MAX} characters.")
    if not comment and decision != Decision.APPROVED:
        raise InvalidRequest("Say why: a comment is needed to reject or request changes.")
    return comment or None


def _record(db: Session, user: User, task: ApprovalTask, request: ApprovalRequest, decision: Decision,
            comment: str | None) -> None:
    """Claim the task (a guarded update, so two deciders can't both decide it), record the
    decision, and move the workflow on. The caller commits."""
    now = utcnow()
    claimed = db.execute(update(ApprovalTask).where(ApprovalTask.id == task.id, ApprovalTask.status == TaskStatus.OPEN.value)
                         .values(status=TaskStatus.CLOSED.value, outcome=decision.value, completed_at=now)
                         .execution_options(synchronize_session=False)).rowcount
    if claimed != 1:
        raise Conflict(f"{request.title} has already been decided.")
    db.add(ApprovalDecision(task_id=task.id, request_id=request.id, round=task.round, decision=decision.value,
                            comment=comment, decided_by_id=user.id, decided_at=now))
    db.flush()
    _audit(db, f"approval.{decision.value.lower()}", request, user, step=task.name, comment=comment)
    instance = engine.complete(db, task.step_instance_id, decision.value, user, {"comment": comment})
    if instance.status == InstanceStatus.RUNNING.value:
        waiting = db.scalar(select(ApprovalTask.id).where(ApprovalTask.request_id == request.id,
                                                          ApprovalTask.status == TaskStatus.OPEN.value))
        if waiting is None:  # back at the maker's step: changes requested
            request.status, request.updated_at = R.CHANGES_REQUESTED.value, now
            hooks.kind(request.kind).on_decided(db, request, Decision.CHANGES_REQUESTED, user, comment)
        # else: another review step is waiting (the next level); the feature hears at the end
    db.flush()


def decide(db: Session, user: User, task_id: uuid.UUID, decision: Decision, comment: str | None) -> ApprovalRequest:
    comment = clean_comment(decision, comment)
    task, request = inbox_item(db, user, task_id)
    try:
        _record(db, user, task, request, decision, comment)
    except Exception:
        db.rollback()
        raise
    db.commit()
    return request


def decide_many(db: Session, user: User, task_ids: list[uuid.UUID], decision: Decision,
                comment: str | None) -> list[ApprovalRequest]:
    """The same decision and comment for each task, possibly from different places. All or none:
    if one is no longer waiting for the person, nothing is decided."""
    comment = clean_comment(decision, comment)
    ids = list(dict.fromkeys(task_ids))
    q = _waiting_for(db, user)
    rows = {t.id: (t, r) for t, r in db.execute(q.where(ApprovalTask.id.in_(ids)))} if q is not None else {}
    missing = [i for i in ids if i not in rows]
    if missing:
        raise Conflict(f"{len(missing)} of them {'is' if len(missing) == 1 else 'are'} no longer waiting for your "
                       "decision (someone else may have decided). Nothing was decided.")
    try:
        for i in ids:
            _record(db, user, *rows[i], decision, comment)
    except Exception:
        db.rollback()
        raise
    db.commit()
    return [r for _, r in rows.values()]


# --------------------------------------------------------------------------- cancelling


def cancel_subject(db: Session, kind: str, subject_id: str, actor: User | None, reason: str) -> bool:
    """Close the subject's open request and its workflow, if any (e.g. its space was deleted). The
    caller commits."""
    request = open_request(db, kind, subject_id)
    if request is None:
        return False
    now = utcnow()
    db.execute(update(ApprovalTask).where(ApprovalTask.request_id == request.id, ApprovalTask.status == TaskStatus.OPEN.value)
               .values(status=TaskStatus.CLOSED.value, outcome="CANCELLED", completed_at=now)
               .execution_options(synchronize_session=False))
    instance = _instance(db, request)
    if instance is not None and instance.status == InstanceStatus.RUNNING.value:
        engine.cancel(db, instance)
    request.status, request.completed_at, request.updated_at = R.CANCELLED.value, now, now
    _audit(db, "approval.cancelled", request, actor, reason=reason)
    return True


# --------------------------------------------------------------------------- history


@dataclass
class Round:
    task: ApprovalTask
    decision: ApprovalDecision | None


@dataclass
class History:
    request: ApprovalRequest
    rounds: list[Round]  # one per task (review step reached), newest first


def history(db: Session, kind: str, subject_id: str) -> list[History]:
    """Every request for the subject, newest first, each with its tasks (newest first)."""
    requests = db.scalars(select(ApprovalRequest).where(ApprovalRequest.kind == kind, ApprovalRequest.subject_id == subject_id)
                          .order_by(ApprovalRequest.submitted_at.desc())).all()
    if not requests:
        return []
    ids = [r.id for r in requests]
    tasks = db.scalars(select(ApprovalTask).where(ApprovalTask.request_id.in_(ids))
                       .order_by(ApprovalTask.round.desc(), ApprovalTask.created_at.desc())).all()
    decisions = {d.task_id: d for d in db.scalars(select(ApprovalDecision).where(ApprovalDecision.request_id.in_(ids)))}
    by_request: dict[uuid.UUID, list[Round]] = defaultdict(list)
    for t in tasks:
        by_request[t.request_id].append(Round(t, decisions.get(t.id)))
    return [History(r, by_request[r.id]) for r in requests]


def latest_decisions(db: Session, request_ids: set[uuid.UUID]) -> dict[uuid.UUID, ApprovalDecision]:
    """Each request's most recent decision."""
    out: dict[uuid.UUID, ApprovalDecision] = {}
    if request_ids:
        for d in db.scalars(select(ApprovalDecision).where(ApprovalDecision.request_id.in_(request_ids))
                            .order_by(ApprovalDecision.decided_at)):
            out[d.request_id] = d
    return out
