"""What the defects screen needs from whoever mounts it (E6.4a): capabilities, the page frame and active project, and
what still lives in the v1 — building the `ltw.failure/1` brief of a run, running a saved test again to verify a fix,
showing an execution's detail, and rendering a document. Today the host is the v1 (`app/pages/defects_host.py`)."""
from __future__ import annotations

from typing import ContextManager, Protocol


class DefectsHost(Protocol):
    __test__ = False

    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        """Runs a capability as the person using the screen; raises ValueError with a message to show."""

    def active_project_id(self) -> str | None: ...

    def actor_id(self) -> str: ...

    def actor_name(self, actor_id: str) -> str: ...

    def frame(self, title: str, route: str, **options) -> ContextManager: ...

    def require_project(self) -> bool: ...

    def brief_from_run(self, run: dict) -> dict:
        """The `ltw.failure/1` brief of a finished run (v1 shape)."""

    def brief_from_try(self, draft: dict, result: dict) -> dict:
        """A brief for a try that left no run (a response kept in the history): what was sent and what came back."""

    def rerun(self, implementation_id: str, environment_id: str | None, actor_id: str | None) -> dict:
        """Runs a saved test again (blocking; it counts): {execution_id, status}."""

    def show_execution(self, execution_id: str) -> None:
        """Opens an execution's detail and evidence."""

    def environments(self, project_id: str) -> dict[str, str]:
        """{id: name} of the project's environments."""

    def run_blocking(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None):
        """A capability that talks to an external tracker, as a callable to run outside the event loop (the person
        is taken when this is called, since a thread has no session)."""

    def export_document(self, defect: dict, fmt: str) -> dict:
        """The defect as a document (`fmt` html, pdf or docx), blocking: {filename, content_base64}."""


_host: DefectsHost | None = None


def set_host(value: DefectsHost) -> None:
    global _host
    _host = value


def host() -> DefectsHost:
    if _host is None:
        raise RuntimeError('La pantalla de defectos no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
