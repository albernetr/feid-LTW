"""The v1 hosts `feid_quality.entrypoints.web.representation.reports`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.representation import reports_host as _host

from .. import core, report_catalog, v2_bridge, v2_render
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401
from feid_quality.modules.representation.domain import document_blocks
from feid_quality.modules.representation.infrastructure.renderers import render


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1ReportsHost:
    ARTIFACTS = _v1(core.ARTIFACTS)
    CONTENT_TYPES = _v1(common.CONTENT_TYPES)
    REPORT_TYPES = _v1(report_catalog.REPORT_TYPES)
    frame = _v1(common.frame)
    get_active_project_id = _v1(core.get_active_project_id)
    get_input_template = _v1(core.get_input_template)
    get_output_template = _v1(core.get_output_template)
    invoke = _v1(v2_bridge.invoke)
    open_evidence_in_new_tab = _v1(common.open_evidence_in_new_tab)
    rd = _v1(document_blocks)
    report_render = _v1(render)
    require_project = _v1(common.require_project)
    snapshot = _v1(v2_render.snapshot)
    uid = _v1(core.uid)
    visible_templates = _v1(core.visible_templates)


_host.set_host(V1ReportsHost())
from feid_quality.entrypoints.web.representation import reports  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
for _page in reports.report_type_pages():
    protected_page(_page.route)(_page)
