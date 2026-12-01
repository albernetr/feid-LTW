"""What the panels of a requirement's page work with: the project, the stored requirement and the form's live state."""
from __future__ import annotations

import dataclasses
from typing import Callable


@dataclasses.dataclass
class FormHandle:
    """The live, unsaved state of the requirement being edited (e.g. for the assistant)."""
    values: Callable[[], dict]           # {title, description, priority, feature_id, attributes, criteria}
    apply: Callable[[dict], None]        # puts a draft's keys into the form (never saves)
    set_attribute: Callable[[str, object], None]   # one schema field, without redrawing the form


@dataclasses.dataclass
class PageContext:
    project_id: str
    requirement: dict | None             # the stored requirement (capability output); None while new
    form: FormHandle | None = None
    assistant: tuple | None = None       # (memory, thread) of what is talked about with the assistant
