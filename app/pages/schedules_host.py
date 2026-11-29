"""The v1 hosts `feid_quality.entrypoints.web.execution.schedules_list`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.execution import schedules_list_host as _host

from .. import automation, core, v2_bridge
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1SchedulesListHost:
    FREQUENCIES = _v1(automation.FREQUENCIES)
    MISSED_POLICIES = _v1(automation.MISSED_POLICIES)
    create_schedule = _v1(automation.create_schedule)
    current_user_id = _v1(common.current_user_id)
    delete = _v1(core.delete)
    describe_schedule = _v1(automation.describe_schedule)
    execute_suite = _v1(automation.execute_suite)
    fmt_time = _v1(common.fmt_time)
    frame = _v1(common.frame)
    get = _v1(core.get)
    get_active_project_id = _v1(core.get_active_project_id)
    list_project_items = _v1(core.list_project_items)
    next_due = _v1(automation.next_due)
    require_project = _v1(common.require_project)
    save = _v1(core.save)
    scheduler_active = _v1(lambda: v2_bridge.invoke('execution.scheduler.status')['running'])
    show_run = _v1(common.show_run)


_host.set_host(V1SchedulesListHost())
from feid_quality.entrypoints.web.execution import schedules_list  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/schedules')(schedules_list.schedules)
