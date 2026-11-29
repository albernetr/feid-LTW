"""What Componentes needs from whoever mounts it (CR-6): the page frame and, until each piece moves, the v1
engines it still calls — this Protocol is their exact inventory. Today the host is the v1
(`app/pages/test_items_host.py`); a method disappears from here when its engine moves to a capability."""
from __future__ import annotations

from typing import Any, Protocol


class TestItemsHost(Protocol):
    __test__ = False

    GENERATED_TAG: Any                     # from the v1 `explorer`

    def check_view(self, *args, **kwargs) -> Any: ...     # v1 `automation`
    def discover(self, *args, **kwargs) -> Any: ...     # v1 `explorer`
    def discover_views(self, *args, **kwargs) -> Any: ...     # v1 `automation`
    def get(self, *args, **kwargs) -> Any: ...     # v1 `core` (the explored environment and component)
    def get_project(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def narrate(self, *args, **kwargs) -> Any: ...     # v1 `explorer`
    def new_cancel_token(self, *args, **kwargs) -> Any: ...     # v1 `automation`
    def run_plan(self, *args, **kwargs) -> Any: ...     # v1 `explorer`
    def save_generated_cases(self, *args, **kwargs) -> Any: ...     # v1 `explorer`


_host: TestItemsHost | None = None


def set_host(value: TestItemsHost) -> None:
    global _host
    _host = value


def host() -> TestItemsHost:
    if _host is None:
        raise RuntimeError('Componentes: la pantalla no tiene anfitrión; móntala desde quien la aloja (hoy, la v1)')
    return _host
