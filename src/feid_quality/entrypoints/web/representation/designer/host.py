"""What the Designer needs from whoever mounts it (E5.4): how to invoke capabilities, the page frame, the active
project, and the data photo for previews (option A). Today the host is the v1 (`app/pages/report_designer.py`);
when requirements and test design have their own capabilities, the photo comes from them."""
from __future__ import annotations

from typing import Any, Callable, ContextManager, Protocol


class DesignerHost(Protocol):
    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        """Runs a capability as the person using the screen; raises ValueError with a message to show."""

    def active_project_id(self) -> str | None: ...

    def frame(self, title: str, route: str, **options) -> ContextManager:
        """The product shell around the page."""

    def require_project(self) -> bool:
        """Shows a call to action and answers False when there is no active project."""

    def preview_records(self, target: str, project_id: str) -> list[dict]:
        """[{id, title}] of the records a document can be previewed with (empty when none apply)."""

    def preview_record(self, target: str, record_id: str) -> dict | None: ...

    def snapshot(self, record: dict | None, target: str, project_id: str) -> dict:
        """The data photo of `record` for `representation.documents.render`: {record, related, records}."""

    def input_preview_html(self, draft_template: dict) -> str:
        """A full HTML page previewing an input template (sections and fields) with sample values."""

    def serve_html(self, owner_id: str, name: str, html: str) -> str:
        """Stores a generated HTML page and answers the URL an iframe can show."""


_host: DesignerHost | None = None


def set_host(host: DesignerHost) -> None:
    global _host
    _host = host


def host() -> DesignerHost:
    if _host is None:
        raise RuntimeError('El Diseñador no tiene anfitrión: falta llamar a set_host')
    return _host


Invoke = Callable[..., dict]
Anything = Any
