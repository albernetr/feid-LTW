"""The v1 hosts `feid_quality.entrypoints.web.governance.users`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.governance import users_host as _host

from .. import core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1UsersHost:
    current_user_id = _v1(common.current_user_id)
    delete_user = _v1(core.delete_user)
    frame = _v1(common.frame)
    list_items = _v1(core.list_items)


_host.set_host(V1UsersHost())
from feid_quality.entrypoints.web.governance import users  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/users')(users.users_list)
