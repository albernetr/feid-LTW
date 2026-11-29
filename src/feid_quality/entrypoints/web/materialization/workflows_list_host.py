"""What the screen `workflows_list` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/suites_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class WorkflowsListHost(Protocol):
    __test__ = False

    ENRICH_ACTIONS: Any     # v1 `core.ENRICH_ACTIONS`
    ENRICH_TARGETS: Any     # v1 `core.ENRICH_TARGETS`
    SOURCE_TYPES: Any     # v1 `core.SOURCE_TYPES`
    current_user_id: Any     # v1 `common.current_user_id`
    delete: Any     # v1 `core.delete`
    execute_suite: Any     # v1 `automation.execute_suite`
    execute_suite_many: Any     # v1 `automation.execute_suite_many`
    execute_suites: Any     # v1 `automation.execute_suites`
    frame: Any     # v1 `common.frame`
    get: Any     # v1 `core.get`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    last_run_for_suite: Any     # v1 `core.last_run_for_suite`
    list_items: Any     # v1 `core.list_items`
    list_project_items: Any     # v1 `core.list_project_items`
    materialize_suite_variants: Any     # v1 `core.materialize_suite_variants`
    new_cancel_token: Any     # v1 `automation.new_cancel_token`
    parse_value: Any     # v1 `common.parse_value`
    preview_step: Any     # v1 `core.preview_step`
    require_project: Any     # v1 `common.require_project`
    save: Any     # v1 `core.save`
    show_run: Any     # v1 `common.show_run`
    show_value: Any     # v1 `common.show_value`
    status_badge: Any     # v1 `common.status_badge`
    suite_steps: Any     # v1 `core.suite_steps`
    user_display_name: Any     # v1 `core.user_display_name`
    validate_enrichment: Any     # v1 `core.validate_enrichment`


_host: WorkflowsListHost | None = None


def set_host(value: WorkflowsListHost) -> None:
    global _host
    _host = value


def host() -> WorkflowsListHost:
    if _host is None:
        raise RuntimeError('La pantalla workflows_list no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
