"""The v1 hosts `feid_quality.entrypoints.web.test_design.suites_list`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.test_design import suites_list_host as _host

from .. import automation, core, reporting
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1SuitesListHost:
    build_suite_group_report_data = _v1(reporting.build_suite_group_report_data)
    current_user_id = _v1(common.current_user_id)
    delete = _v1(core.delete)
    download_health_report = _v1(common.download_health_report)
    execute_suite_group = _v1(automation.execute_suite_group)
    execute_suite_groups = _v1(automation.execute_suite_groups)
    frame = _v1(common.frame)
    get_active_project_id = _v1(core.get_active_project_id)
    last_run_for_suite_group = _v1(core.last_run_for_suite_group)
    list_project_items = _v1(core.list_project_items)
    new_cancel_token = _v1(automation.new_cancel_token)
    require_project = _v1(common.require_project)
    show_run = _v1(common.show_run)
    status_badge = _v1(common.status_badge)
    user_display_name = _v1(core.user_display_name)
    view_health_report_in_tab = _v1(common.view_health_report_in_tab)


_host.set_host(V1SuitesListHost())
from feid_quality.entrypoints.web.test_design import suites_list  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/suite-groups')(suites_list.suite_groups_list)
