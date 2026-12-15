"""The Marketplace's two approval kinds, their workflow step types and default flows (registered from
app.main by importing this module).

    MARKETPLACE_PUBLISH        a version an owner submitted: decided at the Marketplace root by whoever
                               holds USER there (everyone) and is in the Admin group, i.e. the Admin group.
                               Who decides may change: an administrator can give the root another flow.
    MARKETPLACE_SUBSCRIPTION   a subscription request: decided at the space or business domain by its
                               OWNERs.

Both allow self-approval for now, and show the Approvals page only while something waits for the
person. Changes requested go back to whoever submitted (they resubmit).
"""

from sqlalchemy.orm import Session

from app.approvals import hooks
from app.approvals import service as approvals
from app.marketplace import service
from app.users.catalog import SystemCode
from app.workflows.flow import Step, StepContext, StepType, register_default_flow, register_step_type

PUBLISH = service.PUBLISH_KIND
SUBSCRIBE = service.SUBSCRIBE_KIND

PUBLISH_KIND_DEF = hooks.ApprovalKind(code=PUBLISH, label="Marketplace publishing", system_code=SystemCode.MARKETPLACE,
                                      permission=None, on_decided=service.on_version_decided,
                                      self_approval=True)
SUBSCRIBE_KIND_DEF = hooks.ApprovalKind(code=SUBSCRIBE, label="Marketplace subscription", system_code=SystemCode.MARKETPLACE,
                                        permission=None, on_decided=service.on_subscription_decided,
                                        self_approval=True)


def _needs_role(step: Step) -> None:
    if step.role is None:
        raise ValueError(f'step {step.id}: needs "role": {{"role": "...", "group": "..."}}')


def _submit_enter(db: Session, ctx: StepContext) -> str | None:
    """Who may submit is checked by the service (owners publish; anyone subscribes). Back for changes:
    wait for the resubmission."""
    return None if ctx.reentry else "PASSED"


def _resubmitted(db: Session, ctx: StepContext) -> str:
    return "PASSED"


def _review_enter(db: Session, ctx: StepContext) -> None:
    approvals.open_review(db, approvals.request_of(db, ctx.instance), ctx.step_instance, ctx.step.name,
                          ctx.step.role.role, ctx.step.role.group)
    return None  # waits for the decision


for kind, label in ((PUBLISH, "Marketplace publishing"), (SUBSCRIBE, "Marketplace subscription")):
    register_step_type(StepType(
        code=f"{kind}_SUBMIT", kind=kind, kind_label=label, outcomes=("PASSED",), enter=_submit_enter, signal=_resubmitted,
        description="Submitted (owners publish; anyone subscribes). After changes are requested it waits for the "
                    "resubmission."))
    register_step_type(StepType(
        code=f"{kind}_REVIEW", kind=kind, kind_label=label, outcomes=("APPROVED", "REJECTED", "CHANGES_REQUESTED"),
        enter=_review_enter, validate=_needs_role,
        description="Anyone holding the role at the request's place (and in the group, if named) decides."))


def _flow(code: str, name: str, kind: str, review_name: str, role: dict) -> dict:
    return {"code": code, "name": name, "start": "submit", "steps": [
        {"id": "submit", "type": f"{kind}_SUBMIT", "name": "Submitted", "on": {"PASSED": "review"}},
        {"id": "review", "type": f"{kind}_REVIEW", "name": review_name, "role": role,
         "on": {"APPROVED": "END:APPROVED", "REJECTED": "END:REJECTED", "CHANGES_REQUESTED": "submit"}}]}


register_default_flow(PUBLISH, _flow("MARKETPLACE.PUBLISH_APPROVAL", "Marketplace publishing", PUBLISH, "Admin group review",
                                     {"role": "USER", "group": "ADMIN"}), place=(SystemCode.MARKETPLACE, "ROOT"))
register_default_flow(SUBSCRIBE, _flow("MARKETPLACE.SUBSCRIPTION_APPROVAL", "Marketplace subscription", SUBSCRIBE,
                                       "Owner review", {"role": "OWNER"}), place=(SystemCode.MARKETPLACE, "ROOT"))
