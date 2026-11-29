"""What the screen `observer` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/observer_page_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class ObserverHost(Protocol):
    __test__ = False

    compare_with_contract: Any     # v1 `observer.compare_with_contract`
    create_case_from_sample: Any     # v1 `observer.create_case_from_sample`
    delete: Any     # v1 `core.delete`
    find_unresolved: Any     # v1 `core.find_unresolved`
    fmt_time: Any     # v1 `common.fmt_time`
    frame: Any     # v1 `common.frame`
    get: Any     # v1 `core.get`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    interface_state: Any     # v1 `observer.interface_state`
    list_interfaces: Any     # v1 `observer.list_interfaces`
    list_items: Any     # v1 `core.list_items`
    list_project_items: Any     # v1 `core.list_project_items`
    module_summaries: Any     # v1 `observer.module_summaries`
    normalize_url: Any     # v1 `core.normalize_url`
    observe_runs: Any     # v1 `observer.observe_runs`
    observed_schema: Any     # v1 `observer.observed_schema`
    parent_path: Any     # v1 `observer.parent_path`
    require_project: Any     # v1 `common.require_project`
    required_paths: Any     # v1 `observer.required_paths`
    save: Any     # v1 `core.save`
    set_baseline: Any     # v1 `observer.set_baseline`
    start_tap: Any     # v1 `observer.start_tap`
    stop_tap: Any     # v1 `observer.stop_tap`
    tap_calls: Any     # v1 `observer.tap_calls`
    tap_running: Any     # v1 `observer.tap_running`
    validate_tap: Any     # v1 `observer.validate_tap`


_host: ObserverHost | None = None


def set_host(value: ObserverHost) -> None:
    global _host
    _host = value


def host() -> ObserverHost:
    if _host is None:
        raise RuntimeError('La pantalla observer no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
