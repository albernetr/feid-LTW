"""What the screen `spec_viewer` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/spec_viewer_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class SpecViewerHost(Protocol):
    __test__ = False

    build_story_report_data: Any     # v1 `spec_report.build_story_report_data`
    build_test_case_report_data: Any     # v1 `spec_report.build_test_case_report_data`
    frame: Any     # v1 `common.frame`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    get_output_template: Any     # v1 `core.get_output_template`
    get_story: Any     # v1 `core.get_story`
    get_test_case_spec: Any     # v1 `core.get_test_case_spec`
    render_sections_html: Any     # v1 `spec_report.render_sections_html`
    require_project: Any     # v1 `common.require_project`
    tabbed_split_view: Any     # v1 `common.tabbed_split_view`
    visible_templates: Any     # v1 `core.visible_templates`


_host: SpecViewerHost | None = None


def set_host(value: SpecViewerHost) -> None:
    global _host
    _host = value


def host() -> SpecViewerHost:
    if _host is None:
        raise RuntimeError('La pantalla spec_viewer no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
