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


# --------------------------------------------------------------------------- the people who sign in (CR-27)
from .application import accounts as _accounts  # noqa: E402
from .domain.account import MIN_PASSWORD, Account, SignIn  # noqa: E402
from .infrastructure import os_user as _os_user  # noqa: E402
from .infrastructure.persistence.account_repository import SqlAccountRepository  # noqa: E402
from .infrastructure.persistence.setting_repository import SqlSettings  # noqa: E402

__all__ += ['Account', 'SignIn', 'MIN_PASSWORD', 'accounts', 'find_account', 'get_account', 'os_username', 'os_user_account',
            'register_account', 'account_with_password', 'account_as_os_user', 'update_account', 'change_password',
            'delete_account', 'put_account', 'get_setting', 'put_setting', 'forget_setting', 'settings_starting_with']


def accounts(connection: Connection) -> list[Account]:
    """By name."""
    return SqlAccountRepository(connection).list()


def find_account(connection: Connection, account_id: str | None) -> Account | None:
    return SqlAccountRepository(connection).get(account_id) if account_id else None


def get_account(connection: Connection, account_id: str) -> Account:
    return _accounts.get(SqlAccountRepository(connection), account_id)


def os_username() -> str:
    """Who is signed in to the operating system of this machine."""
    return _os_user.current()


def os_user_account(connection: Connection) -> Account | None:
    username = os_username()
    return SqlAccountRepository(connection).by_windows(username.strip().casefold()) if username else None


def register_account(connection: Connection, *, sign_in: SignIn, **fields) -> Account:
    """One that signs in with Windows is always whoever is signed in to this machine."""
    return _accounts.register(SqlAccountRepository(connection), sign_in=sign_in, windows_username=os_username(), **fields)


def account_with_password(connection: Connection, email: str, password: str) -> Account:
    return _accounts.with_password(SqlAccountRepository(connection), email, password)


def account_as_os_user(connection: Connection) -> Account:
    return _accounts.as_os_user(SqlAccountRepository(connection), os_username())


def update_account(connection: Connection, account_id: str, **fields) -> Account:
    return _accounts.update(SqlAccountRepository(connection), account_id, **fields)


def change_password(connection: Connection, account_id: str, **fields) -> Account:
    return _accounts.change_password(SqlAccountRepository(connection), account_id, **fields)


def delete_account(connection: Connection, account_id: str) -> Account:
    return _accounts.delete(SqlAccountRepository(connection), account_id)


def put_account(connection: Connection, account: Account) -> bool:
    return _accounts.put(SqlAccountRepository(connection), account)


# --------------------------------------------------------------------------- the settings of the installation

def get_setting(connection: Connection, name: str):
    """Its value, or None."""
    return SqlSettings(connection).get(name)


def put_setting(connection: Connection, name: str, value, *, by: str, at: dt.datetime) -> None:
    SqlSettings(connection).put(name, value, by=by, at=at)


def forget_setting(connection: Connection, name: str) -> None:
    SqlSettings(connection).forget(name)


def settings_starting_with(connection: Connection, prefix: str) -> dict:
    """{name: value}"""
    return SqlSettings(connection).starting_with(prefix)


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
    return ActorNames({a.id: a.name for a in accounts(connection)})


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
            'ping_model', 'own_model_secret', 'redact_secrets']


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
        forget_setting(connection, _ACTIVE_MODEL)
    return gone


def use_model(connection: Connection, model_id: str, *, by: str, at: dt.datetime) -> None:
    put_setting(connection, _ACTIVE_MODEL, get_model(connection, model_id).id, by=by, at=at)


def active_model_id(connection: Connection) -> str | None:
    return get_setting(connection, _ACTIVE_MODEL)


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


# --------------------------------------------------------------------------- the threads of the AI assistant (CR-29)
from .application import assistant_threads as _threads  # noqa: E402
from .domain.assistant_thread import AssistantThread, ThreadSubject  # noqa: E402
from .infrastructure.persistence.assistant_thread_repository import SqlAssistantThreadRepository  # noqa: E402

__all__ += ['AssistantThread', 'ThreadSubject', 'find_thread', 'threads_of', 'append_to_thread', 'remember_thread', 'trim_thread',
            'forget_thread', 'forget_threads_of', 'forget_threads_about', 'forget_threads_for_project']


def find_thread(connection: Connection, owner_id: str, subject_type: ThreadSubject, subject_id: str) -> AssistantThread | None:
    return SqlAssistantThreadRepository(connection).find(owner_id, subject_type, subject_id)


def threads_of(connection: Connection, owner_id: str) -> list[AssistantThread]:
    return SqlAssistantThreadRepository(connection).of(owner_id)


def append_to_thread(connection: Connection, **fields) -> AssistantThread | None:
    return _threads.append(SqlAssistantThreadRepository(connection), **fields)


def remember_thread(connection: Connection, **fields) -> AssistantThread:
    return _threads.remember(SqlAssistantThreadRepository(connection), **fields)


def trim_thread(connection: Connection, **fields) -> AssistantThread | None:
    return _threads.trim(SqlAssistantThreadRepository(connection), **fields)


def forget_thread(connection: Connection, thread_id: str, *, owner_id: str) -> AssistantThread:
    return _threads.forget(SqlAssistantThreadRepository(connection), thread_id, owner_id=owner_id)


def forget_threads_of(connection: Connection, owner_id: str) -> int:
    return SqlAssistantThreadRepository(connection).delete_of(owner_id)


def forget_threads_about(connection: Connection, subject_type: ThreadSubject, subject_id: str) -> int:
    """Everybody's: the artifact is gone."""
    return SqlAssistantThreadRepository(connection).delete_about(subject_type, subject_id)


def forget_threads_for_project(connection: Connection, project_id: str) -> int:
    return SqlAssistantThreadRepository(connection).delete_for_project(project_id)


# --------------------------------------------------------------------------- the package between installations (CR-23)
from .application import portable_package as package  # noqa: E402,F401

__all__ += ['package']
