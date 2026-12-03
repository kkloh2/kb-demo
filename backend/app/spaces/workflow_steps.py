"""Spaces' workflow step types, built from what approvals offers. The workflow engine runs them;
which flow a space uses is chosen in its Settings (the default below until then).

    SPACE_DOCUMENT_SUBMIT   the maker's step: whoever submits must hold role.role on the space (and
                            be in role.group, if named). PASSED / FAILED. When the flow comes back
                            to it (changes were requested) it waits; the resubmission checks again.
    SPACE_DOCUMENT_REVIEW   a review: a task for whoever holds role.role on the space (and is in
                            role.group, if named). APPROVED / REJECTED / CHANGES_REQUESTED.

A flow may have several review steps (e.g. a checker, then a compliance group); nobody decides two
steps of the same round, and nobody decides what they uploaded or submitted.
"""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.approvals import service as approvals
from app.spaces.members import ROLES
from app.users.catalog import SystemCode
from app.workflows.flow import Step, StepContext, StepType, register_default_flow, register_step_type

KIND = "SPACE_DOCUMENT"  # the approval kind, and what these steps work on
DEFAULT_WORKFLOW = json.loads((Path(__file__).parent / "document_approval.workflow.json").read_text())


def _needs_role(step: Step) -> None:
    if step.role is None:
        raise ValueError(f'step {step.id}: needs "role": {{"role": "{"|".join(ROLES)}"}}')
    if step.role.role not in ROLES:
        raise ValueError(f"step {step.id}: {step.role.role!r} isn't a space role ({', '.join(ROLES)})")


def _check_submitter(db: Session, ctx: StepContext) -> str:
    why = approvals.holds(db, ctx.actor, ctx.instance.node_id, ctx.step.role.role, ctx.step.role.group)
    ctx.step_instance.detail = {"reason": why} if why else {}
    return "FAILED" if why else "PASSED"


def _submit_enter(db: Session, ctx: StepContext) -> str | None:
    if ctx.reentry:  # back for changes: wait for the maker to resubmit
        return None
    return _check_submitter(db, ctx)


def _review_enter(db: Session, ctx: StepContext) -> None:
    approvals.open_review(db, approvals.request_of(db, ctx.instance), ctx.step_instance, ctx.step.name,
                          ctx.step.role.role, ctx.step.role.group)
    return None  # waits for the decision


register_step_type(StepType(
    code="SPACE_DOCUMENT_SUBMIT", kind=KIND, kind_label="Document", outcomes=("PASSED", "FAILED"),
    enter=_submit_enter, signal=_check_submitter, validate=_needs_role,
    description="Whoever submits must hold the role on the space (and be in the group, if named). "
                "After changes are requested it waits for the resubmission."))
register_step_type(StepType(
    code="SPACE_DOCUMENT_REVIEW", kind=KIND, kind_label="Document",
    outcomes=("APPROVED", "REJECTED", "CHANGES_REQUESTED"), enter=_review_enter, validate=_needs_role,
    description="Anyone holding the role on the space (and in the group, if named) decides, except "
                "whoever uploaded or submitted it, or decided an earlier step of the round."))
register_default_flow(KIND, DEFAULT_WORKFLOW, place=(SystemCode.SPACES, "SPACE"))
