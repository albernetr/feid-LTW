"""What the executive summary needs from whoever mounts it (CR-2): capabilities, the page frame and active project,
and what still lives in the v1 — the observed interfaces (until CR-16 moves the observer), whether the scheduler
runs and opening a run's detail. Today the host is the v1 (`app/pages/summary_host.py`)."""
from __future__ import annotations

from typing import Callable, ContextManager, Protocol


class SummaryHost(Protocol):
    __test__ = False

    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        """Runs a capability as the person using the screen; raises ValueError with a message to show."""

    def run_blocking(self, capability_id: str, payload: dict | None = None, *,
                     project_id: str | None = None) -> Callable[[], dict]:
        """A capability as a callable to run outside the event loop (a PDF is rendered by a browser)."""

    def active_project_id(self) -> str | None: ...

    def frame(self, title: str, route: str, **options) -> ContextManager: ...

    def require_project(self) -> bool: ...

    def observed_modules(self, project_id: str) -> list[dict]:
        """One row per observed module: {module, drift, unbaselined, company, owner}."""

    def scheduler_active(self) -> bool: ...

    def show_run(self, run_id: str) -> None:
        """Opens the detail of an execution or of a flow/suite run."""


_host: SummaryHost | None = None


def set_host(value: SummaryHost) -> None:
    global _host
    _host = value


def host() -> SummaryHost:
    if _host is None:
        raise RuntimeError('El resumen ejecutivo no tiene anfitrión: móntalo desde quien lo aloja (hoy, la v1)')
    return _host
