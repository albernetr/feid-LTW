"""The v1 hosts `feid_quality.entrypoints.web.execution.datasets`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.execution import datasets_host as _host

from .. import core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1DatasetsHost:
    MAX_DATASET_BYTES = _v1(core.MAX_DATASET_BYTES)
    delete = _v1(core.delete)
    frame = _v1(common.frame)
    get = _v1(core.get)
    get_active_project_id = _v1(core.get_active_project_id)
    list_project_items = _v1(core.list_project_items)
    parse_dataset_file = _v1(core.parse_dataset_file)
    require_project = _v1(common.require_project)
    save_dataset = _v1(core.save_dataset)


_host.set_host(V1DatasetsHost())
from feid_quality.entrypoints.web.execution import datasets  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/datasets')(datasets.datasets_page)
