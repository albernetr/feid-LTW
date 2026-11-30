"""The v1 hosts `feid_quality.entrypoints.web.representation.spec_viewer`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.representation import spec_viewer_host as _host

from .. import core, spec_report
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1SpecViewerHost:
    build_story_report_data = staticmethod(lambda story, template: spec_report.report('story', story, template))
    build_test_case_report_data = staticmethod(lambda spec, template: spec_report.report('test_case', spec, template))
    frame = _v1(common.frame)
    get_active_project_id = _v1(core.get_active_project_id)
    get_output_template = _v1(core.get_output_template)
    get_story = _v1(core.get_story)
    get_test_case_spec = _v1(core.get_test_case_spec)
    render_sections_html = _v1(spec_report.render_sections_html)
    require_project = _v1(common.require_project)
    tabbed_split_view = _v1(common.tabbed_split_view)
    visible_templates = _v1(core.visible_templates)


_host.set_host(V1SpecViewerHost())
from feid_quality.entrypoints.web.representation import spec_viewer  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/stories/view')(spec_viewer.story_viewer)
protected_page('/test-specs/view')(spec_viewer.test_spec_viewer)
