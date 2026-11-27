"""What the test case screen needs from whoever mounts it (E6.1): capabilities, the page frame and active project,
and what still lives in other modules. The *how* of each step (its type, technical part and a trial run), the
linked automated case and materializing a flow belong to `materialization` and `execution`; until E6.2-E6.3 bring
them, the host supplies them (option A). Today the host is the v1 (`app/pages/test_design_host.py`)."""
from __future__ import annotations

import dataclasses
from typing import Callable, ContextManager, Protocol


@dataclasses.dataclass
class FormHandle:
    """The live, unsaved state of the specification being edited, for an extension (e.g. the assistant)."""
    values: Callable[[], dict]       # {title, preconditions, priority, test_type, feature_id, attributes, steps, verifies}
    apply: Callable[[dict], None]    # puts a draft's keys into the form (never saves)
    refresh: Callable[[], None]


@dataclasses.dataclass
class SpecContext:
    project_id: str
    specification: dict | None       # the stored specification (capability output); None while new
    form: FormHandle | None = None
    automation: dict = dataclasses.field(default_factory=dict)   # the host's own state for this specification


@dataclasses.dataclass
class Extension:
    """A panel the host adds to the screen: `side` (next to the form) or `bottom` (under it)."""
    id: str
    label: str
    icon: str
    render: Callable[[SpecContext], None]
    placement: str = 'side'


class TestDesignHost(Protocol):
    __test__ = False

    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        """Runs a capability as the person using the screen; raises ValueError with a message to show."""

    def active_project_id(self) -> str | None: ...

    def frame(self, title: str, route: str, **options) -> ContextManager: ...

    def require_project(self) -> bool: ...

    def features(self, project_id: str) -> list[dict]:
        """[{id, name}] a specification can belong to."""

    def actor_name(self, actor_id: str) -> str: ...

    def load_automation(self, project_id: str, specification_id: str | None) -> dict:
        """The host's state for a specification (e.g. its linked case and the how of each step)."""

    def field_keys(self) -> tuple[str, ...]:
        """The FIELD keys of a capture layout the host draws itself (e.g. `linked_case_id`)."""

    def render_field(self, key: str, context: SpecContext, attributes: dict) -> None: ...

    def render_step_how(self, context: SpecContext, step: dict) -> None:
        """Inside a step's dialog: how the step is carried out (its type, technical part, a trial run)."""

    def step_badge(self, context: SpecContext, step_id: str) -> str | None:
        """A short label for a step's row (e.g. «API»), or None."""

    def after_save(self, context: SpecContext, saved: dict) -> str:
        """Persists the host's state for the saved specification; answers a note for the confirmation."""

    def after_delete(self, project_id: str, specification_id: str) -> None: ...

    def automated(self, project_id: str) -> set[str]:
        """Ids of the specifications that are automated (derived: a linked case or a materialized flow)."""

    def extensions(self, project_id: str) -> list[Extension]: ...


_host: TestDesignHost | None = None


def set_host(host: TestDesignHost) -> None:
    global _host
    _host = host


def host() -> TestDesignHost:
    if _host is None:
        raise RuntimeError('La pantalla de casos de prueba no tiene anfitrión: falta llamar a set_host')
    return _host
