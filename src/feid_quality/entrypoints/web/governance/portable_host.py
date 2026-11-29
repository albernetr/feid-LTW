"""What the screen `portable` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/portable_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class PortableHost(Protocol):
    __test__ = False

    confirm_with_phrase: Any     # v1 `common.confirm_with_phrase`
    diagnostic_package: Any     # v1 `logs.diagnostic_package`
    export_workspace: Any     # v1 `core.export_workspace`
    frame: Any     # v1 `common.frame`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    import_workspace: Any     # v1 `core.import_workspace`
    list_project_items: Any     # v1 `core.list_project_items`
    preview_import: Any     # v1 `core.preview_import`
    reset_workspace: Any     # v1 `core.reset_workspace`


_host: PortableHost | None = None


def set_host(value: PortableHost) -> None:
    global _host
    _host = value


def host() -> PortableHost:
    if _host is None:
        raise RuntimeError('La pantalla portable no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
