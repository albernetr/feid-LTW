"""The v1 hosts `feid_quality.entrypoints.web.exploration.observer`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.exploration import observer_host as _host

from .. import core, observer, v2_bridge
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1ObserverHost:
    compare_with_contract = _v1(observer.compare_with_contract)
    create_case_from_sample = _v1(observer.create_case_from_sample)
    delete = _v1(core.delete)
    find_unresolved = _v1(core.find_unresolved)
    fmt_time = _v1(common.fmt_time)
    frame = _v1(common.frame)
    get = _v1(core.get)
    get_active_project_id = _v1(core.get_active_project_id)
    interface_state = _v1(observer.interface_state)
    list_interfaces = _v1(observer.list_interfaces)
    list_items = _v1(core.list_items)
    list_project_items = _v1(core.list_project_items)
    module_summaries = _v1(lambda project_id: v2_bridge.invoke('exploration.observed_modules', project_id=project_id)['modules'])
    normalize_url = _v1(core.normalize_url)
    observe_runs = _v1(observer.observe_runs)
    observed_schema = _v1(observer.observed_schema)
    parent_path = _v1(observer.parent_path)
    require_project = _v1(common.require_project)
    required_paths = _v1(observer.required_paths)
    save = _v1(core.save)
    set_baseline = _v1(observer.set_baseline)
    start_tap = _v1(observer.start_tap)
    stop_tap = _v1(observer.stop_tap)
    tap_calls = _v1(observer.tap_calls)
    tap_running = _v1(observer.tap_running)
    validate_tap = _v1(observer.validate_tap)


_host.set_host(V1ObserverHost())
from feid_quality.entrypoints.web.exploration import observer  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/observer')(observer.observer_page)
protected_page('/observer/interface')(observer.interface_detail)
