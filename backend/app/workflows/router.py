"""Workflow endpoints (Administration admins: workflows.manage). Shown in Administration > Workflows.

    GET  /api/workflows                   a page of the flows (?q= name or code)
    POST /api/workflows                   {definition}: a new flow, published as version 1
    GET  /api/workflows/step-types        what steps can do (registered by features)
    POST /api/workflows/validate          {definition}: check a flow without saving it
    GET  /api/workflows/{id}              one flow, with every version's JSON and where it's used
    POST /api/workflows/{id}/versions     {definition}: publish the next version (code and kind stay)

The JSON format is described in app.workflows.flow. Which flow a node uses is chosen by its
feature (e.g. a space's owner, in its Settings).
"""

import uuid

from fastapi import APIRouter, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import CurrentUser
from app.core.paging import Col, Page, Paging, contains, page_list, page_of
from app.db.session import Db
from app.users import service as users
from app.users.authorization import Can, Root
from app.users.catalog import P, SystemCode
from app.users.models import User
from app.workflows import engine
from app.workflows import flow as flows
from app.workflows.models import WorkflowDefinition
from app.workflows.schemas import (
    FlowCheckOut,
    FlowIn,
    StepBriefOut,
    StepTypeOut,
    WorkflowOut,
    WorkflowSummaryOut,
    WorkflowVersionOut,
)

router = APIRouter(prefix="/workflows", tags=["workflows"])
ADMIN = Root(SystemCode.ADMINISTRATION)
DENIED = {403: {"description": "Workflow managers only"}}


def steps_of(definition: dict) -> list[StepBriefOut]:
    return [StepBriefOut(id=s["id"], name=s["name"], type=s["type"], role=(s.get("role") or {}).get("role"),
                         group=(s.get("role") or {}).get("group")) for s in definition.get("steps", [])]


def summary(db: Session, wf: WorkflowDefinition) -> WorkflowSummaryOut:
    latest = engine.latest_version(db, wf.id)
    count = len(engine.used_by(db, wf))
    return WorkflowSummaryOut(id=wf.id, code=wf.code, name=wf.name, kind=wf.kind, kind_label=flows.kind_label(wf.kind),
                              is_default=engine.is_default(wf), latest_version=latest.version,
                              last_published_at=latest.published_at, used_by=count, steps=steps_of(latest.definition))


def _detail(db: Session, wf: WorkflowDefinition) -> WorkflowOut:
    versions = engine.versions_of(db, wf.id)
    who = {u.id: u.lan_id for u in db.scalars(select(User).where(User.id.in_({v.published_by_id for v in versions})))}
    nodes = engine.used_by(db, wf)
    return WorkflowOut(**summary(db, wf).model_dump(), used_by_names=[n.name for n in nodes],
                       versions=[WorkflowVersionOut(version=v.version, published_at=v.published_at,
                                                    published_by=who.get(v.published_by_id), definition=v.definition)
                                 for v in versions])


WORKFLOW_SORT = {"name": Col(lambda w: w.name), "kind": Col(lambda w: w.kind_label), "steps": Col(lambda w: len(w.steps)),
                 "version": Col(lambda w: w.latest_version, desc=True), "used": Col(lambda w: w.used_by, desc=True),
                 "published": Col(lambda w: w.last_published_at, desc=True)}


@router.get("", response_model=Page[WorkflowSummaryOut], responses=DENIED)
@Can(P.WORKFLOWS_MANAGE, at=ADMIN)
def list_workflows(db: Db, p: Paging) -> Page[WorkflowSummaryOut]:
    """A page of the flows; ?q= name or code."""
    items = engine.definitions(db)
    db.commit()  # a default flow may have been created just now
    rows, total = page_list([summary(db, wf) for wf in items], p, WORKFLOW_SORT, "name",
                            lambda w, q: contains(q, w.name, w.code))
    return Page[WorkflowSummaryOut](**page_of(rows, total, p))


@router.get("/step-types", response_model=list[StepTypeOut], responses=DENIED)
@Can(P.WORKFLOWS_MANAGE, at=ADMIN)
def list_step_types() -> list[StepTypeOut]:
    return [StepTypeOut(code=t.code, kind=t.kind, kind_label=t.kind_label, outcomes=list(t.outcomes),
                        description=t.description) for t in flows.step_types()]


@router.post("/validate", response_model=FlowCheckOut, responses=DENIED)
@Can(P.WORKFLOWS_MANAGE, at=ADMIN)
def validate(body: FlowIn, db: Db) -> FlowCheckOut:
    flow = engine.check(db, body.definition)
    return FlowCheckOut(ok=True, kind=flow.kind, steps=steps_of(body.definition))


@router.post("", status_code=status.HTTP_201_CREATED, response_model=WorkflowOut,
             responses={**DENIED, 409: {"description": "A workflow with this code exists"}})
@Can(P.WORKFLOWS_MANAGE, at=ADMIN)
def create_workflow(body: FlowIn, db: Db, p: CurrentUser, response: Response) -> WorkflowOut:
    v = engine.create_definition(db, body.definition, users.actor(db, p.lan_id))
    db.commit()
    response.headers["Location"] = f"/api/workflows/{v.workflow_definition_id}"
    return _detail(db, engine.get_definition(db, v.workflow_definition_id))


@router.get("/{workflow_id}", response_model=WorkflowOut, responses={**DENIED, 404: {"description": "No such workflow"}})
@Can(P.WORKFLOWS_MANAGE, at=ADMIN)
def get_workflow(workflow_id: uuid.UUID, db: Db) -> WorkflowOut:
    return _detail(db, engine.get_definition(db, workflow_id))


@router.post("/{workflow_id}/versions", response_model=WorkflowOut,
             responses={**DENIED, 404: {"description": "No such workflow"}, 409: {"description": "Nothing changed"}})
@Can(P.WORKFLOWS_MANAGE, at=ADMIN)
def publish(workflow_id: uuid.UUID, body: FlowIn, db: Db, p: CurrentUser) -> WorkflowOut:
    """The next version. New submissions use it; ones already running keep their version."""
    engine.publish_version(db, workflow_id, body.definition, users.actor(db, p.lan_id))
    db.commit()
    return _detail(db, engine.get_definition(db, workflow_id))
