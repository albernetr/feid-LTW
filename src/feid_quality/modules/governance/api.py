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
from .domain.records import ModelProfile, UserAccount, Setting  # noqa: E402,F401
from .infrastructure.persistence import record_repositories as _record_repos  # noqa: E402


def get_model_profile(connection: Connection, record_id: str) -> ModelProfile | None:
    return _record_repos.model_profiles(connection).get(record_id)


def list_model_profiles(connection: Connection, project_id: str | None = None) -> list[ModelProfile]:
    """Newest first; without a project, all of them."""
    return _record_repos.model_profiles(connection).list(project_id)


def create_model_profile(connection: Connection, **fields) -> ModelProfile:
    return _shared_records.create(_record_repos.model_profiles(connection), ModelProfile, **fields)


def update_model_profile(connection: Connection, record_id: str, **fields) -> ModelProfile:
    return _shared_records.change(_record_repos.model_profiles(connection), record_id, **fields)


def delete_model_profile(connection: Connection, record_id: str) -> ModelProfile:
    return _shared_records.remove(_record_repos.model_profiles(connection), record_id)


def delete_model_profiles_for_project(connection: Connection, project_id: str) -> int:
    return _record_repos.model_profiles(connection).delete_for_project(project_id)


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


# --------------------------------------------------------------------------- the AI model connection (CR-1, CR-25)
from .application import model_access as _model_access  # noqa: E402
from .application.model_access import ModelUnavailable  # noqa: E402
from .infrastructure.model_client import HttpModelClient  # noqa: E402
from feid_quality.platform.llm.transport import MAX_OUTPUT_TOKENS  # noqa: E402

_model_client = HttpModelClient()

__all__ += ['ModelUnavailable', 'MAX_OUTPUT_TOKENS', 'model_connection', 'model_status', 'ask_model',
            'redact_secrets']


def model_connection(connection: Connection) -> dict:
    setting = get_setting(connection, _model_access.SETTING)
    return _model_access.connection(setting.attributes.get('value') if setting else None)


def model_status(connection: Connection) -> dict:
    return _model_access.status(model_connection(connection), _model_client, read_secret)


def ask_model(connection: Connection, system: str, user: str, *, max_tokens: int = MAX_OUTPUT_TOKENS,
              image_b64: str | None = None, image_media_type: str = 'image/png') -> str:
    """One round trip (with an image, if given and the model sees); ModelUnavailable when it may not be used or does
    not answer."""
    return _model_access.ask(model_connection(connection), _model_client, read_secret, system, user,
                             max_tokens=max_tokens, image_b64=image_b64, image_media_type=image_media_type)


def redact_secrets(connection: Connection, text: str) -> str:
    return _model_access.redact(text, secret_names(connection), read_secret)


# --------------------------------------------------------------------------- the registered models (CR-3)
__all__ += ['MODEL_SETTING', 'MODEL_KEY_SECRET', 'ACTIVE_MODEL_SETTING', 'MODEL_FIELDS', 'model_profile_secret']
MODEL_SETTING = _model_access.SETTING
MODEL_KEY_SECRET = _model_access.KEY_SECRET
ACTIVE_MODEL_SETTING = 'llm_active_profile'
MODEL_FIELDS = tuple(_model_access.DEFAULTS)


def model_profile_secret(profile_id: str) -> str:
    """The secret that keeps a registered model's own key."""
    return f'LTW_LLM_PROFILE_{profile_id}'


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
