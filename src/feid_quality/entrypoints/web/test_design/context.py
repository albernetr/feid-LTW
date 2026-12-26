"""What the panels of a test case's page work with: the project, the stored specification, the form's live state and
how it is carried out."""
from __future__ import annotations

import dataclasses
from typing import Callable


@dataclasses.dataclass
class FormHandle:
    """The live, unsaved state of the specification being edited (e.g. for the assistant)."""
    values: Callable[[], dict]       # {title, preconditions, priority, test_type, feature_id, attributes, steps, verifies}
    apply: Callable[[dict], None]    # puts a draft's keys into the form (never saves)


@dataclasses.dataclass
class SpecContext:
    project_id: str
    specification: dict | None       # the stored specification (capability output); None while new
    form: FormHandle | None = None
    linked_id: str | None = None     # the standalone test that implements it
    how: dict = dataclasses.field(default_factory=dict)        # {step id: {kind, technical}}
    coverage: dict | None = None     # {automated, last_run} of the stored specification
    assistant: tuple | None = None       # (memory, thread) of what is talked about with the assistant
