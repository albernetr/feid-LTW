"""Public facade of `governance`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from .application import audit as _audit
from .application import connectors as _connectors
from .domain.actor import Actor, ActorKind, AutonomyLevel
from .domain.audit import AuditEvent, AuditOutcome
from .domain.autonomy import AutonomyDecision, Decision, decide as decide_autonomy
from .domain.connectivity import (
    EVIDENCE, PROVIDER_LABELS, TRACKER_PROVIDERS, Connector, ConnectorKind, ConnectivityPolicy, DataPolicy,
    EffectiveAccess, PolicyScope, effective_access)
from .infrastructure.persistence.audit_repository import SqlAuditRepository
from .infrastructure.persistence.connector_repository import SqlConnectorRepository

__all__ = [
    'Actor', 'ActorKind', 'AutonomyLevel', 'AuditEvent', 'AuditOutcome', 'AutonomyDecision', 'Decision',
    'decide_autonomy', 'Connector', 'ConnectorKind', 'ConnectivityPolicy', 'DataPolicy', 'EffectiveAccess',
    'PolicyScope', 'effective_access', 'record_audit_event', 'list_audit_events', 'EVIDENCE', 'PROVIDER_LABELS',
    'TRACKER_PROVIDERS', 'get_connector', 'find_connector', 'connectors', 'create_connector', 'update_connector',
    'delete_connector', 'connector_access', 'defect_destination',
    'delete_policies_for_project', 'migrate_connector', 'connections', 'connection', 'connection_access',
    'save_connection', 'delete_connection',
]


def record_audit_event(connection: Connection, **fields) -> AuditEvent:
    return _audit.record(SqlAuditRepository(connection), **fields)


def list_audit_events(connection: Connection, *, project_id: str | None = None, capability_id: str | None = None,
                      limit: int = 50) -> list[AuditEvent]:
    return _audit.recent(SqlAuditRepository(connection), project_id=project_id, capability_id=capability_id,
                         limit=limit)


# --------------------------------------------------------------------------- connectors (E6.4b)

def get_connector(connection: Connection, connector_id: str) -> Connector:
    return _connectors.get(SqlConnectorRepository(connection), connector_id)


def find_connector(connection: Connection, connector_id: str) -> Connector | None:
    return SqlConnectorRepository(connection).get(connector_id)


def connectors(connection: Connection, kind: ConnectorKind | None = None):
    return _connectors.listed(SqlConnectorRepository(connection), kind)


def create_connector(connection: Connection, **fields):
    return _connectors.create(SqlConnectorRepository(connection), **fields)


def update_connector(connection: Connection, connector_id: str, **fields):
    return _connectors.update(SqlConnectorRepository(connection), connector_id, **fields)


def delete_connector(connection: Connection, connector_id: str) -> Connector:
    return _connectors.delete(SqlConnectorRepository(connection), connector_id)


def connector_access(connection: Connection, connector: Connector, project_id: str | None) -> EffectiveAccess:
    return _connectors.access(SqlConnectorRepository(connection), connector, project_id)


def defect_destination(connection: Connection, project_id: str):
    return _connectors.destination(SqlConnectorRepository(connection), project_id)


def delete_policies_for_project(connection: Connection, project_id: str) -> int:
    return _connectors.delete_for_project(SqlConnectorRepository(connection), project_id)


def migrate_connector(connection: Connection, connector: Connector, policies: list[ConnectivityPolicy]) -> str:
    return _connectors.migrate(SqlConnectorRepository(connection), connector, policies)


def connections(connection: Connection, project_id: str | None = None) -> list[tuple[Connector, ConnectivityPolicy]]:
    """The connections of a project to the installation's trackers (of every project when None)."""
    return _connectors.connections(SqlConnectorRepository(connection), project_id)


def connection(connection: Connection, connection_id: str) -> tuple[Connector, ConnectivityPolicy] | None:
    return _connectors.connection(SqlConnectorRepository(connection), connection_id)


def connection_access(connection: Connection, connector: Connector, policy: ConnectivityPolicy) -> EffectiveAccess:
    return _connectors.connection_access(SqlConnectorRepository(connection), connector, policy)


def save_connection(connection: Connection, **fields) -> tuple[Connector, ConnectivityPolicy]:
    return _connectors.save_connection(SqlConnectorRepository(connection), **fields)


def delete_connection(connection: Connection, connection_id: str) -> None:
    _connectors.delete_connection(SqlConnectorRepository(connection), connection_id)


# --------------------------------------------------------------------------- records moved from the v1

from feid_quality.shared_kernel import records as _shared_records  # noqa: E402
from .domain.records import UserAccount, Setting  # noqa: E402,F401
from .infrastructure.persistence import record_repositories as _record_repos  # noqa: E402


def get_user(connection: Connection, record_id: str) -> UserAccount | None:
    return _record_repos.users(connection).get(record_id)


def list_users(connection: Connection, project_id: str | None = None) -> list[UserAccount]:
    """Newest first; without a project, all of them."""
    return _record_repos.users(connection).list(project_id)


def create_user(connection: Connection, **fields) -> UserAccount:
    return _shared_records.create(_record_repos.users(connection), UserAccount, **fields)


def update_user(connection: Connection, record_id: str, **fields) -> UserAccount:
    return _shared_records.change(_record_repos.users(connection), record_id, **fields)


def delete_user(connection: Connection, record_id: str) -> UserAccount:
    return _shared_records.remove(_record_repos.users(connection), record_id)


def delete_users_for_project(connection: Connection, project_id: str) -> int:
    return _record_repos.users(connection).delete_for_project(project_id)


def get_setting(connection: Connection, record_id: str) -> Setting | None:
    return _record_repos.settings(connection).get(record_id)


def list_settings(connection: Connection, project_id: str | None = None) -> list[Setting]:
    """Newest first; without a project, all of them."""
    return _record_repos.settings(connection).list(project_id)


def create_setting(connection: Connection, **fields) -> Setting:
    return _shared_records.create(_record_repos.settings(connection), Setting, **fields)


def update_setting(connection: Connection, record_id: str, **fields) -> Setting:
    return _shared_records.change(_record_repos.settings(connection), record_id, **fields)


def delete_setting(connection: Connection, record_id: str) -> Setting:
    return _shared_records.remove(_record_repos.settings(connection), record_id)


def delete_settings_for_project(connection: Connection, project_id: str) -> int:
    return _record_repos.settings(connection).delete_for_project(project_id)


# --------------------------------------------------------------------------- secrets (CR-1, CR-7)
from .application import secrets as _secrets  # noqa: E402
from .infrastructure.secrets import KeyringVault, SettingSecretRegistry  # noqa: E402

_vault = KeyringVault()

__all__ += ['secret_names', 'store_secret', 'forget_secret', 'read_secret']


def secret_names(connection: Connection) -> list[str]:
    return _secrets.names(SettingSecretRegistry(connection))


def store_secret(connection: Connection, name: str, value: str, *, by: str, at: dt.datetime) -> str:
    return _secrets.store(_vault, SettingSecretRegistry(connection), name, value, by=by, at=at)


def forget_secret(connection: Connection, name: str, *, by: str, at: dt.datetime) -> None:
    _secrets.forget(_vault, SettingSecretRegistry(connection), name, by=by, at=at)


def read_secret(name: str) -> str | None:
    """The value, for an engine that must use it (a token refresh, a request). Never for a screen or an output."""
    return _secrets.read(_vault, name)


# --------------------------------------------------------------------------- who is who
from .domain.actor import SYSTEM_ACTORS, ActorNames  # noqa: E402,F401


def actor_names(connection: Connection) -> ActorNames:
    """The names of the accounts and of what acts without one."""
    return ActorNames({u.id: _account_name(u) for u in list_users(connection)})


def _account_name(user: UserAccount) -> str:
    a = user.attributes
    return f'{a.get("first_name", "")} {a.get("last_name", "")}'.strip() or a.get('email', '') or user.id


# --------------------------------------------------------------------------- the AI models (CR-25)
from .application import models as _models  # noqa: E402
from .application.models import ModelUnavailable  # noqa: E402
from .domain.model import Model  # noqa: E402
from .domain.model import own_secret as own_model_secret  # noqa: E402
from .infrastructure.model_client import HttpModelClient  # noqa: E402
from feid_quality.platform.llm.transport import (  # noqa: E402
    AUTH_STYLES as MODEL_AUTH_STYLES, MAX_OUTPUT_TOKENS, PRESETS as MODEL_PRESETS, PROTOCOLS as MODEL_PROTOCOLS)

_model_client = HttpModelClient()
_ACTIVE_MODEL = 'active_model'      # the setting that says which one is in use

__all__ += ['Model', 'ModelUnavailable', 'MAX_OUTPUT_TOKENS', 'MODEL_AUTH_STYLES', 'MODEL_PRESETS', 'MODEL_PROTOCOLS', 'models',
            'get_model', 'find_model', 'save_model', 'delete_model', 'use_model', 'active_model_id', 'model_status', 'ask_model',
            'ping_model', 'own_model_secret', 'redact_secrets', 'put_setting']


def models(connection: Connection) -> list[Model]:
    return _models.listed(SqlConnectorRepository(connection))


def get_model(connection: Connection, model_id: str) -> Model:
    return _models.get(SqlConnectorRepository(connection), model_id)


def find_model(connection: Connection, model_id: str | None) -> Model | None:
    return _models.find(SqlConnectorRepository(connection), model_id)


def save_model(connection: Connection, **fields) -> Model:
    return _models.save(SqlConnectorRepository(connection), _model_client, **fields)


def delete_model(connection: Connection, model_id: str, *, by: str, at: dt.datetime) -> Model:
    """With its own key (one it shares with something else stays); if it was the one in use, none is."""
    gone = _models.delete(SqlConnectorRepository(connection), model_id)
    if gone.connector.secret_ref == own_model_secret(gone.id):
        forget_secret(connection, gone.connector.secret_ref, by=by, at=at)
    if active_model_id(connection) == gone.id:
        delete_setting(connection, _ACTIVE_MODEL)
    return gone


def use_model(connection: Connection, model_id: str, *, by: str, at: dt.datetime) -> None:
    put_setting(connection, _ACTIVE_MODEL, get_model(connection, model_id).id, by=by, at=at)


def active_model_id(connection: Connection) -> str | None:
    setting = get_setting(connection, _ACTIVE_MODEL)
    return setting.attributes.get('value') if setting else None


def _active_model(connection: Connection) -> Model | None:
    return find_model(connection, active_model_id(connection))


def model_status(connection: Connection) -> dict:
    return _models.status(_active_model(connection), read_secret)


def ask_model(connection: Connection, system: str, user: str, *, max_tokens: int = MAX_OUTPUT_TOKENS,
              image_b64: str | None = None, image_media_type: str = 'image/png') -> str:
    """One round trip (with an image, if given and the model sees); ModelUnavailable when it may not be used or does
    not answer."""
    return _models.ask(_active_model(connection), _model_client, read_secret, system, user, max_tokens=max_tokens,
                       image_b64=image_b64, image_media_type=image_media_type)


def ping_model(connection: Connection, *, model_id: str | None, key: str | None, by: str, at: dt.datetime,
               **fields) -> tuple[Model, str]:
    """(the model described, what it answered), saved or not."""
    saved = find_model(connection, model_id)
    tried = _models.built(_model_client, model_id=model_id or 'nuevo', by=by, at=at, **fields)
    return tried, _models.ping(tried, saved, _model_client, read_secret, key)


def redact_secrets(connection: Connection, text: str) -> str:
    keys = [m.connector.secret_ref for m in models(connection)]
    return _models.redact(text, secret_names(connection) + keys, read_secret)


def put_setting(connection: Connection, setting_id: str, value, *, by: str, at: dt.datetime) -> None:
    if get_setting(connection, setting_id) is None:
        create_setting(connection, id=setting_id, attributes={'value': value}, by=by, at=at)
    else:
        update_setting(connection, setting_id, attributes={'value': value}, by=by, at=at)


# --------------------------------------------------------------------------- where the installation keeps its data
from .application.storage import Storage  # noqa: E402

__all__ += ['Storage', 'configure_storage', 'storage']
_storage: list = [None]


def configure_storage(value: Storage) -> None:
    """The databases of the installation: which one it works on and how to reach the other."""
    _storage[0] = value


def storage() -> Storage:
    if _storage[0] is None:
        raise RuntimeError('Las bases de datos de la instalación no están configuradas (governance.configure_storage)')
    return _storage[0]


# --------------------------------------------------------------------------- the AI assistant's memory (CR-3)
from .infrastructure import assistant_memory as _assistant_memory  # noqa: E402

__all__ += ['configure_data_folder', 'assistant_memory', 'MEMORY_BACKENDS']
MEMORY_BACKENDS = _assistant_memory.BACKENDS
_data_folder: list = [None]


def configure_data_folder(provider) -> None:
    """`provider()`: the installation's folder of local files (where the assistant's memory is kept)."""
    _data_folder[0] = provider


def _folder():
    if _data_folder[0] is None:
        raise RuntimeError('La carpeta de datos de la instalación no está configurada (governance.configure_data_folder)')
    from pathlib import Path
    return Path(_data_folder[0]())


assistant_memory = _assistant_memory.AssistantMemory(_folder)


# --------------------------------------------------------------------------- the package between installations (CR-23)
from .application import portable_package as package  # noqa: E402,F401

__all__ += ['package']
