"""What the requirements screen needs from whoever mounts it (E5.5): capabilities, the page frame and active
project, plus what still lives in other modules — functionalities, people, test cases, coverage, the assistant,
import and export. Today the host is the v1 (`app/pages/requirements_host.py`); each piece moves to its own
module's capabilities as E6 brings them."""
from __future__ import annotations

import dataclasses
from typing import Callable, ContextManager, Protocol


@dataclasses.dataclass
class FormHandle:
    """The live, unsaved state of the requirement being edited, for an extension (e.g. the assistant)."""
    values: Callable[[], dict]           # {title, description, priority, feature_id, attributes, criteria}
    apply: Callable[[dict], None]        # puts a draft's keys into the form (never saves)
    refresh: Callable[[], None]
    set_attribute: Callable[[str, object], None]   # one schema field, without redrawing the form


@dataclasses.dataclass
class ExtensionContext:
    project_id: str
    requirement: dict | None             # the stored requirement (capability output); None while new
    form: FormHandle


@dataclasses.dataclass
class Extension:
    """A panel the host adds to the requirement screen: `side` (next to the form) or `bottom` (under it)."""
    id: str
    label: str
    icon: str
    render: Callable[[ExtensionContext], None]
    placement: str = 'side'
    unless_placed: str | None = None     # skipped when the schema's layout already places this FIELD key


@dataclasses.dataclass
class ListAction:
    label: str
    icon: str
    run: Callable[[str], None]           # receives the project id
    mark: str = ''


class RequirementsHost(Protocol):
    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        """Runs a capability as the person using the screen; raises ValueError with a message to show."""

    def active_project_id(self) -> str | None: ...

    def frame(self, title: str, route: str, **options) -> ContextManager: ...

    def require_project(self) -> bool: ...

    def features(self, project_id: str) -> list[dict]:
        """[{id, name}] the requirement can belong to."""

    def people(self) -> list[dict]:
        """[{id, name}] a requirement can be assigned to."""

    def actor_name(self, actor_id: str) -> str: ...

    def field_keys(self) -> tuple[str, ...]:
        """The FIELD keys the host draws itself (e.g. `linked_test_cases`, `assigned_to`)."""

    def render_field(self, key: str, context: ExtensionContext, attributes: dict) -> None:
        """Draws one of `field_keys()`; a schema field is written back with `context.form.set_attribute`."""

    def delete_blocker(self, requirement_id: str) -> str | None:
        """Why the requirement cannot be deleted yet because of something the host keeps (e.g. its test cases)."""

    def extensions(self, project_id: str) -> list[Extension]: ...

    def list_actions(self) -> list[ListAction]: ...


_host: RequirementsHost | None = None


def set_host(host: RequirementsHost) -> None:
    global _host
    _host = host


def host() -> RequirementsHost:
    if _host is None:
        raise RuntimeError('La pantalla de requisitos no tiene anfitrión: falta llamar a set_host')
    return _host
