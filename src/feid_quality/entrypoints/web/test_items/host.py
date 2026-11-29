"""What Módulos y Componentes needs from whoever mounts it (CR-5/CR-6): the page frame and, until each piece moves, the v1
engines it still calls — this Protocol is their exact inventory. Today the host is the v1
(`app/pages/test_items_host.py`); a method disappears from here when its engine moves to a capability."""
from __future__ import annotations

from typing import Any, ContextManager, Protocol


class TestItemsHost(Protocol):
    __test__ = False

    COMPONENT_STATUS_LABELS: Any                     # from the v1 `core`
    GENERATED_TAG: Any                     # from the v1 `explorer`
    HTTP_METHODS: Any                     # from the v1 `core`
    MAX_SPEC_BYTES: Any                     # from the v1 `core`
    RAG: Any                     # from the v1 `reporting`

    def add_component_view(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def add_manual_operation(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def attach_contract(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def check_connectivity(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def check_view(self, *args, **kwargs) -> Any: ...     # v1 `automation`
    def component_environment(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def component_environments(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def component_features(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def component_flags(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def component_kind_label(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def component_maturity(self, *args, **kwargs) -> Any: ...     # v1 `reporting`
    def component_module_group_ids(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def component_tags(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def contract_tags(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def create_component(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def create_module_group(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def delete(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def delete_module_group(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def discover(self, *args, **kwargs) -> Any: ...     # v1 `explorer`
    def discover_views(self, *args, **kwargs) -> Any: ...     # v1 `automation`
    def ensure_environment_for_module(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def ensure_environment_for_url(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def environment_flags(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def environment_kind_label(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def fetch_openapi(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def frame(self, title: str, route: str, **options) -> ContextManager: ...
    def get(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def get_active_project_id(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def get_project(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def link_component_environment(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def list_items(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def list_project_items(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def list_projects(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def module_base_url(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def move_component_to_project(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def narrate(self, *args, **kwargs) -> Any: ...     # v1 `explorer`
    def new_cancel_token(self, *args, **kwargs) -> Any: ...     # v1 `automation`
    def remove_component_view(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def remove_operation(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def remove_operations(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def require_project(self, *args, **kwargs) -> Any: ...     # v1 `common`
    def run_plan(self, *args, **kwargs) -> Any: ...     # v1 `explorer`
    def save_generated_cases(self, *args, **kwargs) -> Any: ...     # v1 `explorer`
    def set_component_classification(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def set_component_environments(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def update_component(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def update_module_group(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def update_operation(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def validate_base_url(self, *args, **kwargs) -> Any: ...     # v1 `core`


_host: TestItemsHost | None = None


def set_host(value: TestItemsHost) -> None:
    global _host
    _host = value


def host() -> TestItemsHost:
    if _host is None:
        raise RuntimeError('Módulos y Componentes: la pantalla no tiene anfitrión; móntala desde quien la aloja (hoy, la v1)')
    return _host
