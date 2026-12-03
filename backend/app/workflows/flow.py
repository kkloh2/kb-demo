"""The flow format, and the step types features register.

    {
      "code": "SPACES.DOCUMENT_APPROVAL",
      "name": "Document approval",                                  (optional)
      "start": "submit",
      "steps": [
        {"id": "submit", "type": "SPACE_DOCUMENT_SUBMIT", "name": "Submitted by a maker",
         "role": {"role": "MAKER"},
         "on": {"PASSED": "review", "FAILED": "END:UNAUTHORIZED"}},
        {"id": "review", "type": "SPACE_DOCUMENT_REVIEW", "name": "Checker review",
         "role": {"role": "CHECKER"},
         "on": {"APPROVED": "END:APPROVED", "REJECTED": "END:REJECTED", "CHANGES_REQUESTED": "submit"}}
      ]
    }

- "type" is a step type a feature registered (register_step_type). It says what the step does and
  which outcomes it has; "on" must map exactly those outcomes.
- "role" is who the step is for: a role held at the node the flow runs at (e.g. the space),
  directly or through a group, and optionally "group": a user group code they must also belong to.
- "on": outcome -> another step id, or END:<WORD> (e.g. END:APPROVED). Going back to a step already
  run in this round starts a new round.
- Every step type in a flow must work on the same kind of subject; that's the flow's kind.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.orm import Session

from app.core.errors import InvalidRequest

END = re.compile(r"^END:[A-Z][A-Z_]*$")


class RoleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = Field(min_length=1, max_length=32)
    group: str | None = Field(default=None, min_length=1, max_length=64)


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    type: str
    name: str = Field(min_length=1, max_length=128)
    role: RoleSpec | None = None
    on: dict[str, str]


class Flow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=128, pattern=r"^[A-Z][A-Z0-9_.]*$")
    name: str | None = Field(default=None, max_length=255)
    start: str
    steps: list[Step] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _check(self):
        ids = [s.id for s in self.steps]
        if len(set(ids)) != len(ids):
            raise ValueError("step ids must be unique")
        if self.start not in ids:
            raise ValueError(f'"start" {self.start!r} isn\'t a step')
        kinds = set()
        for s in self.steps:
            st = _types.get(s.type)
            if st is None:
                raise ValueError(f"step {s.id}: no step type {s.type!r} (known: {', '.join(sorted(_types)) or 'none'})")
            kinds.add(st.kind)
            if set(s.on) != set(st.outcomes):
                raise ValueError(f'step {s.id}: "on" needs exactly {", ".join(st.outcomes)}')
            for outcome, target in s.on.items():
                if target not in ids and not END.match(target):
                    raise ValueError(f"step {s.id}: {outcome} goes to {target!r}, which isn't a step or END:<WORD>")
            if st.validate:
                st.validate(s)
        if len(kinds) > 1:
            raise ValueError(f"the steps work on different kinds of subject: {', '.join(sorted(kinds))}")
        return self

    @property
    def kind(self) -> str:
        return _types[self.steps[0].type].kind

    def step(self, step_id: str) -> Step:
        return next(s for s in self.steps if s.id == step_id)


def parse(definition: Any) -> Flow:
    """Validate a flow (raises InvalidRequest saying what's wrong)."""
    if not isinstance(definition, dict):
        raise InvalidRequest("The flow must be a JSON object.")
    try:
        return Flow.model_validate(definition)
    except ValidationError as e:
        def where(err) -> str:
            loc = ".".join(str(x) for x in err["loc"])
            return f"{loc}: " if loc else ""
        raise InvalidRequest("The flow isn't valid: " + "; ".join(
            where(err) + err["msg"].removeprefix("Value error, ") for err in e.errors())) from None


# --------------------------------------------------------------------------- step types


@dataclass
class StepContext:
    """What a step type gets when its step runs."""

    instance: Any  # WorkflowInstance
    step: Step  # the step's definition
    step_instance: Any  # StepInstance (set `detail` to explain an outcome)
    actor: Any  # whoever made it happen (a User), or None
    data: dict[str, Any] = field(default_factory=dict)  # what the caller passed along
    reentry: bool = False  # the flow came back to this step (a new round), e.g. changes were requested


Handler = Callable[[Session, StepContext], str | None]  # an outcome now, or None to wait


@dataclass(frozen=True)
class StepType:
    code: str  # used as "type" in flows
    kind: str  # what it works on, e.g. SPACE_DOCUMENT
    kind_label: str  # e.g. "Document"
    outcomes: tuple[str, ...]
    enter: Handler  # the step is reached
    signal: Handler | None = None  # someone acts on the waiting step (e.g. resubmits)
    validate: Callable[[Step], None] | None = None  # raise ValueError when the step's settings are wrong
    description: str = ""


_types: dict[str, StepType] = {}


def register_step_type(step_type: StepType) -> StepType:
    _types[step_type.code] = step_type
    return step_type


def step_type(code: str) -> StepType:
    return _types[code]


def step_types() -> list[StepType]:
    return sorted(_types.values(), key=lambda t: (t.kind, t.code))


def kind_label(kind: str) -> str:
    return next((t.kind_label for t in _types.values() if t.kind == kind), kind)


# The flow each kind uses when a node has none of its own (registered by features; created as
# version 1 the first time it's needed).
_defaults: dict[str, dict[str, Any]] = {}
# Where each kind's flows run, as (system code, node type), e.g. ("SPACES", "SPACE"): the default is used
# by every such node that chose nothing.
_places: dict[str, tuple[str, str]] = {}


def register_default_flow(kind: str, definition: dict[str, Any], place: tuple[str, str]) -> None:
    _defaults[kind] = definition
    _places[kind] = place


def place_of(kind: str) -> tuple[str, str] | None:
    return _places.get(kind)


def default_flow(kind: str) -> dict[str, Any] | None:
    return _defaults.get(kind)


def default_flows() -> dict[str, dict[str, Any]]:
    return dict(_defaults)
