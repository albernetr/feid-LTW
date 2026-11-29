"""The v1 hosts `feid_quality.entrypoints.web.materialization.widgets`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.materialization import widgets_host as _host

from .. import core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1WidgetsHost:
    ASSERTION_TYPES = _v1(core.ASSERTION_TYPES)
    JSON_TYPES = _v1(core.JSON_TYPES)
    parse_value = _v1(common.parse_value)
    show_value = _v1(common.show_value)


_host.set_host(V1WidgetsHost())
from feid_quality.entrypoints.web.materialization import widgets  # noqa: E402  (after the host: it may read it at import)

