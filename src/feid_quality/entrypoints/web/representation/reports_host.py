"""What the screen `reports` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/reports_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class ReportsHost(Protocol):
    __test__ = False

    ARTIFACTS: Any     # v1 `core.ARTIFACTS`
    CONTENT_TYPES: Any     # v1 `common.CONTENT_TYPES`
    REPORT_TYPES: Any     # v1 `report_catalog.REPORT_TYPES`
    frame: Any     # v1 `common.frame`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    get_input_template: Any     # v1 `core.get_input_template`
    get_output_template: Any     # v1 `core.get_output_template`
    invoke: Any     # v1 `v2_bridge.invoke`
    open_evidence_in_new_tab: Any     # v1 `common.open_evidence_in_new_tab`
    rd: Any     # v1 `feid_quality.modules.representation.domain:document_blocks`
    report_render: Any     # v1 `feid_quality.modules.representation.infrastructure.renderers:render`
    require_project: Any     # v1 `common.require_project`
    snapshot: Any     # v1 `v2_render.snapshot`
    uid: Any     # v1 `core.uid`
    visible_templates: Any     # v1 `core.visible_templates`


_host: ReportsHost | None = None


def set_host(value: ReportsHost) -> None:
    global _host
    _host = value


def host() -> ReportsHost:
    if _host is None:
        raise RuntimeError('La pantalla reports no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
