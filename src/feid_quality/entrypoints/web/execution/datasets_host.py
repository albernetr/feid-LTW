"""What the screen `datasets` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/datasets_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class DatasetsHost(Protocol):
    __test__ = False

    MAX_DATASET_BYTES: Any     # v1 `core.MAX_DATASET_BYTES`
    delete: Any     # v1 `core.delete`
    frame: Any     # v1 `common.frame`
    get: Any     # v1 `core.get`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    list_project_items: Any     # v1 `core.list_project_items`
    parse_dataset_file: Any     # v1 `core.parse_dataset_file`
    require_project: Any     # v1 `common.require_project`
    save_dataset: Any     # v1 `core.save_dataset`


_host: DatasetsHost | None = None


def set_host(value: DatasetsHost) -> None:
    global _host
    _host = value


def host() -> DatasetsHost:
    if _host is None:
        raise RuntimeError('La pantalla datasets no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
