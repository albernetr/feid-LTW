"""What the screen `features` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/features_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class FeaturesHost(Protocol):
    __test__ = False

    create_feature: Any     # v1 `core.create_feature`
    delete_feature: Any     # v1 `core.delete_feature`
    feature_health: Any     # v1 `core.feature_health`
    fmt_time: Any     # v1 `common.fmt_time`
    frame: Any     # v1 `common.frame`
    get: Any     # v1 `core.get`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    list_project_items: Any     # v1 `core.list_project_items`
    require_project: Any     # v1 `common.require_project`
    status_badge: Any     # v1 `common.status_badge`
    update_feature: Any     # v1 `core.update_feature`


_host: FeaturesHost | None = None


def set_host(value: FeaturesHost) -> None:
    global _host
    _host = value


def host() -> FeaturesHost:
    if _host is None:
        raise RuntimeError('La pantalla features no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
