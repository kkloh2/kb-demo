import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class StepBriefOut(BaseModel):
    id: str
    name: str
    type: str
    role: str | None = Field(description="The role the step is for, e.g. CHECKER")
    group: str | None = Field(description="The user group code it also needs, if any")


class WorkflowSummaryOut(BaseModel):
    id: uuid.UUID
    code: str = Field(description='e.g. "SPACES.DOCUMENT_APPROVAL"')
    name: str
    kind: str = Field(description='What it works on, e.g. "SPACE_DOCUMENT"')
    kind_label: str = Field(description='e.g. "Document"')
    is_default: bool = Field(description="Used wherever nothing else was chosen")
    latest_version: int
    last_published_at: datetime
    used_by: int = Field(description="How many live places use it (for the default, including those that chose nothing)")
    steps: list[StepBriefOut] = Field(description="The latest version's steps, in order")


class WorkflowVersionOut(BaseModel):
    version: int
    published_at: datetime
    published_by: str | None
    definition: dict[str, Any]


class WorkflowOut(WorkflowSummaryOut):
    used_by_names: list[str]
    versions: list[WorkflowVersionOut] = Field(description="Newest first")


class FlowIn(BaseModel):
    definition: dict[str, Any]


class FlowCheckOut(BaseModel):
    ok: bool
    kind: str
    steps: list[StepBriefOut]


class StepTypeOut(BaseModel):
    code: str
    kind: str
    kind_label: str
    outcomes: list[str]
    description: str


class NodeWorkflowOut(BaseModel):
    """What a node (e.g. a space) uses, and what it may choose from."""

    current: WorkflowSummaryOut
    chosen: bool = Field(description="False: the default, because nothing was chosen")
    choices: list[WorkflowSummaryOut]


class NodeWorkflowIn(BaseModel):
    workflow_id: uuid.UUID
