"""The v1 hosts `feid_quality.entrypoints.web.execution.history`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.execution import history_host as _host

from .. import core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1HistoryHost:
    STATUS_LABEL = _v1(common.STATUS_LABEL)
    fmt_time = _v1(common.fmt_time)
    frame = _v1(common.frame)
    get = _v1(core.get)
    get_active_project_id = _v1(core.get_active_project_id)
    list_items = _v1(core.list_items)
    purge_evidence = _v1(core.purge_evidence)
    show_run = _v1(common.show_run)
    user_display_name = _v1(core.user_display_name)


_host.set_host(V1HistoryHost())
from feid_quality.entrypoints.web.execution import history  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/runs')(history.runs_page)
