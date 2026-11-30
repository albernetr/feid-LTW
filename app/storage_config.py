"""Qué backend de almacenamiento está activo (SQLite local o Azure SQL) y los datos de conexión de Azure SQL.

Moved to feid_quality.platform.persistence.storage_config (ADR-0004, M3): the v1 only supplies its own values
(data folder `core.ROOT`, the LTW_BACKEND variable, the keyring through core and its export format). The names
below are the ones v1 callers and tests already use."""
from feid_quality.platform.persistence.storage_config import AZURE_SQL_SECRET_NAME, StorageConfig  # noqa: F401
from . import core

EXPORT_FORMAT = 'ltw-storage-config/1'


def _store_secret(name, value):
    from . import v2_bridge   # it reads this module to know the backend
    v2_bridge.invoke('governance.secrets.store', {'name': name, 'value': value})


_CONFIG = StorageConfig(lambda: core.ROOT, read_secret=lambda name: core.secret_get(name),
                        write_secret=lambda name, value: _store_secret(name, value),
                        backend_env='LTW_BACKEND', export_format=EXPORT_FORMAT)

load = _CONFIG.load
save = _CONFIG.save
active_backend = _CONFIG.active_backend
azure_sql_connection_config = _CONFIG.azure_sql_connection
set_azure_sql = _CONFIG.set_azure_sql
set_active = _CONFIG.set_active
export_encrypted = _CONFIG.export_sealed
import_encrypted = _CONFIG.import_sealed
