"""The v1 hosts `feid_quality.entrypoints.web.materialization.workflows_list`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.materialization import workflows_list_host as _host

from .. import automation, core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1WorkflowsListHost:
    ENRICH_ACTIONS = _v1(core.ENRICH_ACTIONS)
    ENRICH_TARGETS = _v1(core.ENRICH_TARGETS)
    SOURCE_TYPES = _v1(core.SOURCE_TYPES)
    current_user_id = _v1(common.current_user_id)
    delete = _v1(core.delete)
    execute_suite = _v1(automation.execute_suite)
    execute_suite_many = _v1(automation.execute_suite_many)
    execute_suites = _v1(automation.execute_suites)
    frame = _v1(common.frame)
    get = _v1(core.get)
    get_active_project_id = _v1(core.get_active_project_id)
    last_run_for_suite = _v1(core.last_run_for_suite)
    list_items = _v1(core.list_items)
    list_project_items = _v1(core.list_project_items)
    materialize_suite_variants = _v1(core.materialize_suite_variants)
    new_cancel_token = _v1(automation.new_cancel_token)
    parse_value = _v1(common.parse_value)
    preview_step = _v1(core.preview_step)
    require_project = _v1(common.require_project)
    save = _v1(core.save)
    show_run = _v1(common.show_run)
    show_value = _v1(common.show_value)
    status_badge = _v1(common.status_badge)
    suite_steps = _v1(core.suite_steps)
    user_display_name = _v1(core.user_display_name)
    validate_enrichment = _v1(core.validate_enrichment)


_host.set_host(V1WorkflowsListHost())
from feid_quality.entrypoints.web.materialization import workflows_list  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/suites')(workflows_list.suites_list)
