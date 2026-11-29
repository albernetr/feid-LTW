"""The v1 hosts `feid_quality.entrypoints.web.projects.features`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.projects import features_host as _host

from .. import core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1FeaturesHost:
    create_feature = _v1(core.create_feature)
    delete_feature = _v1(core.delete_feature)
    feature_health = _v1(core.feature_health)
    fmt_time = _v1(common.fmt_time)
    frame = _v1(common.frame)
    get = _v1(core.get)
    get_active_project_id = _v1(core.get_active_project_id)
    list_project_items = _v1(core.list_project_items)
    require_project = _v1(common.require_project)
    status_badge = _v1(common.status_badge)
    update_feature = _v1(core.update_feature)


_host.set_host(V1FeaturesHost())
from feid_quality.entrypoints.web.projects import features  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/features')(features.features_list)
protected_page('/features/edit')(features.feature_detail)
