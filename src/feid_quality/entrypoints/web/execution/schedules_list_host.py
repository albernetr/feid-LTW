"""What the screen `schedules_list` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/schedules_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class SchedulesListHost(Protocol):
    __test__ = False

    FREQUENCIES: Any     # v1 `automation.FREQUENCIES`
    MISSED_POLICIES: Any     # v1 `automation.MISSED_POLICIES`
    create_schedule: Any     # v1 `automation.create_schedule`
    current_user_id: Any     # v1 `common.current_user_id`
    delete: Any     # v1 `core.delete`
    describe_schedule: Any     # v1 `automation.describe_schedule`
    execute_suite: Any     # v1 `automation.execute_suite`
    fmt_time: Any     # v1 `common.fmt_time`
    frame: Any     # v1 `common.frame`
    get: Any     # v1 `core.get`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    list_project_items: Any     # v1 `core.list_project_items`
    next_due: Any     # v1 `automation.next_due`
    require_project: Any     # v1 `common.require_project`
    save: Any     # v1 `core.save`
    scheduler_active: Any     # v1 `automation.scheduler_active`
    show_run: Any     # v1 `common.show_run`


_host: SchedulesListHost | None = None


def set_host(value: SchedulesListHost) -> None:
    global _host
    _host = value


def host() -> SchedulesListHost:
    if _host is None:
        raise RuntimeError('La pantalla schedules_list no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
