"""What the screen `suites_list` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/suite_groups_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class SuitesListHost(Protocol):
    __test__ = False

    build_suite_group_report_data: Any     # v1 `reporting.build_suite_group_report_data`
    delete: Any     # v1 `core.delete`
    download_health_report: Any     # v1 `common.download_health_report`
    frame: Any     # v1 `common.frame`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    last_run_for_suite_group: Any     # v1 `core.last_run_for_suite_group`
    list_project_items: Any     # v1 `core.list_project_items`
    require_project: Any     # v1 `common.require_project`
    status_badge: Any     # v1 `common.status_badge`
    user_display_name: Any     # v1 `core.user_display_name`
    view_health_report_in_tab: Any     # v1 `common.view_health_report_in_tab`


_host: SuitesListHost | None = None


def set_host(value: SuitesListHost) -> None:
    global _host
    _host = value


def host() -> SuitesListHost:
    if _host is None:
        raise RuntimeError('La pantalla suites_list no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
