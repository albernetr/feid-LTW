"""The v1 hosts `feid_quality.entrypoints.web.shell.login`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.shell import login_host as _host

from .. import core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1LoginHost:
    authenticate_password = _v1(core.authenticate_password)
    create_user = _v1(core.create_user)
    current_user = _v1(common.current_user)
    get_user_by_windows_username = _v1(core.get_user_by_windows_username)
    list_items = _v1(core.list_items)
    login = _v1(common.login)


_host.set_host(V1LoginHost())
from feid_quality.entrypoints.web.shell import login  # noqa: E402  (after the host: it may read it at import)

