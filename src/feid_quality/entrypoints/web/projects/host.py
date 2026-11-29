"""What Proyectos needs from whoever mounts it (CR-4): the page frame and, until each piece moves, the v1
engines it still calls — this Protocol is their exact inventory. Today the host is the v1
(`app/pages/projects_host.py`); a method disappears from here when its engine moves to a capability."""
from __future__ import annotations

from typing import Any, ContextManager, Protocol


class ProjectsHost(Protocol):
    __test__ = False

    def adopt_unassigned(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def component_kind_label(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def create_project(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def delete_project(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def delete_project_cascade(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def describe_schedule(self, *args, **kwargs) -> Any: ...     # v1 `automation`
    def fmt_time(self, *args, **kwargs) -> Any: ...     # v1 `common`
    def frame(self, title: str, route: str, **options) -> ContextManager: ...
    def get_active_project_id(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def get_id_prefix(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def get_project(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def list_items(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def list_project_items(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def list_projects(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def project_stats(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def set_active_project(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def set_id_prefix(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def set_project_enabled(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def suite_steps(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def update_project(self, *args, **kwargs) -> Any: ...     # v1 `core`


_host: ProjectsHost | None = None


def set_host(value: ProjectsHost) -> None:
    global _host
    _host = value


def host() -> ProjectsHost:
    if _host is None:
        raise RuntimeError('Proyectos: la pantalla no tiene anfitrión; móntala desde quien la aloja (hoy, la v1)')
    return _host
