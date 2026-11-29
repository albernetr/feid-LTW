"""The v1 hosts `feid_quality.entrypoints.web.governance.portable`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.governance import portable_host as _host

from .. import core, logs
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1PortableHost:
    confirm_with_phrase = _v1(common.confirm_with_phrase)
    diagnostic_package = _v1(logs.diagnostic_package)
    export_workspace = _v1(core.export_workspace)
    frame = _v1(common.frame)
    get_active_project_id = _v1(core.get_active_project_id)
    import_workspace = _v1(core.import_workspace)
    list_project_items = _v1(core.list_project_items)
    preview_import = _v1(core.preview_import)
    reset_workspace = _v1(core.reset_workspace)


_host.set_host(V1PortableHost())
from feid_quality.entrypoints.web.governance import portable  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/portable')(portable.portable)
