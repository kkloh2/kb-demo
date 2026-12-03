"""Running flows, and managing their definitions and bindings. Callers commit.

    start(...)        a new instance for a subject, at a node, on the flow the node uses; runs the start step
    signal(...)       someone acts on the active step (e.g. resubmits after changes were requested)
    complete(...)     a waiting step has its outcome (e.g. a review was decided)
    cancel(...)       stop an instance

A step's outcome follows its "on": to another step (going back to one already run starts a new
round) or to END:<WORD>, which completes the instance and tells the listener for its subject type.
"""

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.db.base import utcnow
from app.users.models import HierarchyNode, User, UserGroup
from app.workflows import flow as flows
from app.workflows.models import (
    InstanceStatus,
    StepInstance,
    StepStatus,
    WorkflowBinding,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
)

# (db, instance, the END word e.g. "APPROVED", actor, data). Registered per subject type.
EndListener = Callable[[Session, WorkflowInstance, str, Any, dict[str, Any]], None]
_end_listeners: dict[str, EndListener] = {}


def on_end(subject_type: str, listener: EndListener) -> EndListener:
    _end_listeners[subject_type] = listener
    return listener


def steps_changed(before: dict[str, Any] | None, after: dict[str, Any]) -> dict[str, Any]:
    """Which steps a new version adds, removes or changes (by step id), for the audit trail."""
    old = {s["id"]: s for s in (before or {}).get("steps", [])}
    new = {s["id"]: s for s in after.get("steps", [])}
    return {"added": sorted(set(new) - set(old)), "removed": sorted(set(old) - set(new)),
            "changed": sorted(k for k in set(old) & set(new) if old[k] != new[k])}


# --------------------------------------------------------------------------- definitions


def flow_of(version: WorkflowVersion) -> flows.Flow:
    return flows.Flow.model_validate(version.definition)


def check(db: Session, definition: Any) -> flows.Flow:
    """Parse and validate a flow, including what needs the database (user groups exist)."""
    flow = flows.parse(definition)
    for s in flow.steps:
        if s.role and s.role.group and db.scalar(select(UserGroup.id).where(UserGroup.code == s.role.group)) is None:
            raise InvalidRequest(f"The flow isn't valid: step {s.id}: there's no user group {s.role.group!r}.")
    return flow


def latest_version(db: Session, definition_id: uuid.UUID) -> WorkflowVersion | None:
    return db.scalars(select(WorkflowVersion).where(WorkflowVersion.workflow_definition_id == definition_id)
                      .order_by(WorkflowVersion.version.desc())).first()


def versions_of(db: Session, definition_id: uuid.UUID) -> list[WorkflowVersion]:
    return list(db.scalars(select(WorkflowVersion).where(WorkflowVersion.workflow_definition_id == definition_id)
                           .order_by(WorkflowVersion.version.desc())))


def get_definition(db: Session, definition_id: uuid.UUID) -> WorkflowDefinition:
    wf = db.get(WorkflowDefinition, definition_id)
    if wf is None:
        raise NotFound("No such workflow.")
    return wf


def _publish(db: Session, wf: WorkflowDefinition, definition: dict[str, Any], by: User | None) -> WorkflowVersion:
    latest = db.scalar(select(func.max(WorkflowVersion.version)).where(WorkflowVersion.workflow_definition_id == wf.id))
    version = WorkflowVersion(workflow_definition_id=wf.id, version=(latest or 0) + 1, definition=definition,
                              published_by_id=by.id if by else None)
    db.add(version)
    db.flush()
    return version


def create_definition(db: Session, definition: dict[str, Any], by: User | None) -> WorkflowVersion:
    """A new flow, published as version 1."""
    flow = check(db, definition)
    if db.scalar(select(WorkflowDefinition.id).where(WorkflowDefinition.code == flow.code)):
        raise Conflict(f"There's already a workflow {flow.code}.")
    wf = WorkflowDefinition(code=flow.code, name=flow.name or flow.code, kind=flow.kind, created_by_id=by.id if by else None)
    db.add(wf)
    db.flush()
    v = _publish(db, wf, definition, by)
    audit.record(db, "workflow.created", actor_id=by.id if by else None, target_type="workflow", target_id=wf.code,
                 name=wf.name, kind=wf.kind, version=v.version, steps=[s.id for s in flow.steps])
    return v


def publish_version(db: Session, definition_id: uuid.UUID, definition: dict[str, Any], by: User) -> WorkflowVersion:
    """The flow's next version. Its code and kind can't change. Running instances keep theirs."""
    wf = get_definition(db, definition_id)
    flow = check(db, definition)
    if flow.code != wf.code:
        raise InvalidRequest(f'The flow\'s "code" must stay {wf.code}.')
    if flow.kind != wf.kind:
        raise InvalidRequest(f"The flow's steps must stay of kind {wf.kind}.")
    before = latest_version(db, wf.id)
    if before is not None and before.definition == definition:
        raise Conflict("Nothing changed since the latest version.")
    wf.name = flow.name or wf.name
    wf.updated_at = utcnow()
    v = _publish(db, wf, definition, by)
    audit.record(db, "workflow.published", actor_id=by.id, target_type="workflow", target_id=wf.code, name=wf.name,
                 version=v.version, **steps_changed(before.definition if before else None, definition))
    return v


def ensure_default(db: Session, kind: str) -> WorkflowDefinition | None:
    """The kind's shipped flow; created (as version 1) the first time. Never changes an existing one."""
    definition = flows.default_flow(kind)
    if definition is None:
        return None
    wf = db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == definition["code"]))
    if wf is None:
        wf = create_definition(db, definition, None).workflow
    return wf


def ensure_defaults(db: Session) -> None:
    for kind in flows.default_flows():
        ensure_default(db, kind)


def definitions(db: Session, kind: str | None = None) -> list[WorkflowDefinition]:
    ensure_defaults(db)
    query = select(WorkflowDefinition).order_by(WorkflowDefinition.name)
    return list(db.scalars(query.where(WorkflowDefinition.kind == kind) if kind else query))


def is_default(wf: WorkflowDefinition) -> bool:
    d = flows.default_flow(wf.kind)
    return d is not None and d["code"] == wf.code


# --------------------------------------------------------------------------- bindings


def binding(db: Session, node_id: int, kind: str) -> WorkflowBinding | None:
    return db.scalar(select(WorkflowBinding).where(WorkflowBinding.node_id == node_id, WorkflowBinding.kind == kind))


def used_by(db: Session, wf: WorkflowDefinition) -> list[HierarchyNode]:
    """The live nodes using this flow: those that chose it, plus, for the default, those that chose nothing."""
    chosen = WorkflowBinding.workflow_definition_id == wf.id
    place = flows.place_of(wf.kind) if is_default(wf) else None
    if place:
        bound = select(WorkflowBinding.node_id).where(WorkflowBinding.kind == wf.kind)
        chosen = or_(chosen, and_(HierarchyNode.system_code == place[0], HierarchyNode.node_type == place[1],
                                  HierarchyNode.id.not_in(bound)))
    query = (select(HierarchyNode).outerjoin(WorkflowBinding, and_(WorkflowBinding.node_id == HierarchyNode.id,
                                                                  WorkflowBinding.kind == wf.kind))
             .where(chosen, HierarchyNode.deleted_at.is_(None)).order_by(HierarchyNode.name))
    return list(db.scalars(query))


def flow_for(db: Session, node_id: int, kind: str) -> WorkflowDefinition:
    """The flow the node uses for the kind: its own choice, else the kind's default."""
    b = binding(db, node_id, kind)
    wf = db.get(WorkflowDefinition, b.workflow_definition_id) if b else ensure_default(db, kind)
    if wf is None:
        raise Conflict("No workflow is set up here.")
    return wf


def bind(db: Session, node: HierarchyNode, kind: str, definition_id: uuid.UUID, by: User) -> WorkflowDefinition:
    """Make the node use this flow for its kind (running instances keep theirs). The caller commits."""
    wf = get_definition(db, definition_id)
    if wf.kind != kind:
        raise InvalidRequest(f"{wf.name} isn't a workflow for {flows.kind_label(kind).lower()}s.")
    before = flow_for(db, node.id, kind)
    b = binding(db, node.id, kind)
    if b is None:
        db.add(WorkflowBinding(node_id=node.id, kind=kind, workflow_definition_id=wf.id, bound_by_id=by.id))
    else:
        b.workflow_definition_id, b.bound_by_id, b.bound_at = wf.id, by.id, utcnow()
    db.flush()
    if before.id != wf.id:
        audit.record(db, "workflow.bound", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                     target_type="workflow", target_id=wf.code, node_name=node.name, kind=kind,
                     before=before.code, after=wf.code)
    return wf


# --------------------------------------------------------------------------- running


def start(db: Session, node_id: int, kind: str, subject_type: str, subject_id: str, actor: Any,
          data: dict[str, Any] | None = None) -> WorkflowInstance:
    """Start the node's flow for this kind, on its latest version, and run its start step."""
    wf = flow_for(db, node_id, kind)
    version = latest_version(db, wf.id)
    instance = WorkflowInstance(workflow_version_id=version.id, subject_type=subject_type, subject_id=subject_id,
                                node_id=node_id)
    db.add(instance)
    db.flush()
    _enter(db, instance, flow_of(version).start, actor, data or {})
    return instance


def active_step(db: Session, instance: WorkflowInstance) -> StepInstance | None:
    return db.scalar(select(StepInstance).where(StepInstance.workflow_instance_id == instance.id,
                                                StepInstance.status == StepStatus.ACTIVE.value))


def signal(db: Session, instance: WorkflowInstance, actor: Any, data: dict[str, Any] | None = None) -> None:
    """Someone acts on the active step (its step type decides what that means)."""
    si = active_step(db, instance)
    if si is None or instance.status != InstanceStatus.RUNNING.value:
        raise Conflict("Nothing is waiting here.")
    step = flow_of(instance.version).step(si.step_id)
    st = flows.step_type(step.type)
    if st.signal is None:
        raise Conflict(f"{step.name} is waiting for someone else.")
    outcome = st.signal(db, flows.StepContext(instance, step, si, actor, data or {}))
    if outcome is not None:
        _done(db, instance, step, si, outcome, actor, data or {})


def complete(db: Session, step_instance_id: uuid.UUID, outcome: str, actor: Any,
             data: dict[str, Any] | None = None) -> WorkflowInstance:
    """The waiting step has its outcome (e.g. a review was decided): follow the flow on."""
    si = db.get(StepInstance, step_instance_id)
    if si is None or si.status != StepStatus.ACTIVE.value:
        raise Conflict("That step isn't waiting.")
    instance = si.instance
    step = flow_of(instance.version).step(si.step_id)
    if outcome not in step.on:
        raise InvalidRequest(f"{step.name} can't end with {outcome}.")
    _done(db, instance, step, si, outcome, actor, data or {})
    return instance


def cancel(db: Session, instance: WorkflowInstance) -> None:
    now = utcnow()
    for si in db.scalars(select(StepInstance).where(StepInstance.workflow_instance_id == instance.id,
                                                    StepInstance.status == StepStatus.ACTIVE.value)):
        si.status, si.completed_at = StepStatus.CANCELLED.value, now
    instance.status, instance.current_step, instance.updated_at = InstanceStatus.CANCELLED.value, None, now


def _enter(db: Session, instance: WorkflowInstance, step_id: str, actor: Any, data: dict[str, Any]) -> None:
    step = flow_of(instance.version).step(step_id)
    reentry = db.scalar(select(StepInstance.id).where(
        StepInstance.workflow_instance_id == instance.id, StepInstance.round == instance.round,
        StepInstance.step_id == step_id)) is not None
    if reentry:
        instance.round += 1
    si = StepInstance(workflow_instance_id=instance.id, round=instance.round, step_id=step.id, step_type=step.type)
    db.add(si)
    db.flush()
    instance.current_step, instance.updated_at = step.id, utcnow()
    outcome = flows.step_type(step.type).enter(db, flows.StepContext(instance, step, si, actor, data, reentry))
    if outcome is not None:
        _done(db, instance, step, si, outcome, actor, data)


def _done(db: Session, instance: WorkflowInstance, step: flows.Step, si: StepInstance, outcome: str, actor: Any,
          data: dict[str, Any]) -> None:
    si.status, si.outcome, si.completed_at = StepStatus.COMPLETED.value, outcome, utcnow()
    target = step.on[outcome]
    if flows.END.match(target):
        instance.status, instance.current_step = InstanceStatus.COMPLETED.value, None
        instance.outcome, instance.updated_at = target.removeprefix("END:"), utcnow()
        listener = _end_listeners.get(instance.subject_type)
        if listener:
            listener(db, instance, instance.outcome, actor, {**data, "reason": (si.detail or {}).get("reason", "")})
        return
    _enter(db, instance, target, actor, data)
