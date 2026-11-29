"""The v1 hosts `feid_quality.entrypoints.web.governance.storage`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.governance import storage_host as _host

from .. import assistant_memory, assistant_memory_config, azure_sql_backend, core, storage_config, storage_sync
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1StorageHost:
    AzureSqlConfigError = _v1(azure_sql_backend.AzureSqlConfigError)
    _config = _v1(azure_sql_backend._config)
    active_backend = _v1(assistant_memory_config.active_backend)
    azure_sql_connection_config = _v1(storage_config.azure_sql_connection_config)
    confirm_with_phrase = _v1(common.confirm_with_phrase)
    describe_error = _v1(azure_sql_backend.describe_error)
    evidence_folder = _v1(core.evidence_folder)
    frame = _v1(common.frame)
    get_adapter = _v1(assistant_memory.get_adapter)
    preview_sync = _v1(storage_sync.preview_sync)
    set_active = _v1(assistant_memory_config.set_active)
    set_azure_sql = _v1(storage_config.set_azure_sql)
    set_evidence_folder = _v1(core.set_evidence_folder)
    sync = _v1(storage_sync.sync)
    team_config_card = _v1(common.team_config_card)
    test_connection = _v1(azure_sql_backend.test_connection)


_host.set_host(V1StorageHost())
from feid_quality.entrypoints.web.governance import storage  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/storage')(storage.storage_settings)
