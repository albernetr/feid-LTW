"""What Inicio needs from whoever mounts it (CR-1): capabilities, the page frame and active project, and what still
lives in the v1 — counting components and environments (until CR-6/CR-7 move them), whether the scheduler is
running, the data folder and opening an execution's detail. Today the host is the v1 (`app/pages/home_host.py`)."""
from __future__ import annotations

from typing import ContextManager, Protocol


class HomeHost(Protocol):
    __test__ = False

    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        """Runs a capability as the person using the screen; raises ValueError with a message to show."""

    def active_project_id(self) -> str | None: ...

    def frame(self, title: str, route: str, **options) -> ContextManager: ...

    def legacy_counts(self, project_id: str | None) -> dict[str, int]:
        """{'modules': n, 'environments': n} of the project, while those still live in the v1."""

    def scheduler_active(self) -> bool: ...

    def data_folder(self) -> str: ...

    def show_execution(self, execution_id: str) -> None:
        """Opens an execution's detail and evidence."""


_host: HomeHost | None = None


def set_host(value: HomeHost) -> None:
    global _host
    _host = value


def host() -> HomeHost:
    if _host is None:
        raise RuntimeError('Inicio no tiene anfitrión: móntalo desde quien lo aloja (hoy, la v1)')
    return _host
