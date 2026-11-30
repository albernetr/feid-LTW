"""Governance capabilities: the audit trail and, since E6.4b, the connectors (issue trackers) and where a
project's defects go."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability


class AuditListInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    capability_id: str | None = Field(None, description='Solo los eventos de esta capacidad')
    limit: int = Field(50, ge=1, le=500)


class AuditEventOut(BaseModel):
    id: str
    occurred_at: dt.datetime
    actor_id: str
    capability_id: str
    outcome: str
    correlation_id: str
    project_id: str | None
    artifact_type: str | None
    artifact_id: str | None
    artifact_version: int | None
    details: dict


class AuditListOutput(BaseModel):
    events: list[AuditEventOut]


def _list_audit(ctx: CapabilityContext, data: AuditListInput) -> AuditListOutput:
    events = governance.list_audit_events(ctx.connection, project_id=ctx.project_id,
                                          capability_id=data.capability_id, limit=data.limit)
    return AuditListOutput(events=[AuditEventOut(
        id=e.id, occurred_at=e.occurred_at, actor_id=e.actor_id, capability_id=e.capability_id,
        outcome=e.outcome.value, correlation_id=e.correlation_id, project_id=e.project_id,
        artifact_type=e.artifact_type, artifact_id=e.artifact_id, artifact_version=e.artifact_version,
        details=e.details) for e in events])


CAPABILITIES = [
    Capability(
        id='governance.audit.list',
        purpose='Lista los eventos de auditoría más recientes (del proyecto, si se indica uno).',
        effect=EffectClass.READ,
        input_model=AuditListInput,
        output_model=AuditListOutput,
        handler=_list_audit,
    ),
]


# --------------------------------------------------------------------------- connectors (E6.4b)
# Issue trackers of the installation (how to reach them: never a secret's value) and, per project, where its
# defects go. Creating a connector authorizes it for the installation; a project can only narrow what leaves.

from feid_quality.platform import trackers  # noqa: E402
from feid_quality.platform.persistence.schema import utc_now  # noqa: E402
from feid_quality.platform.secrets.store import DEFAULT_SERVICE, SecretStore  # noqa: E402
from feid_quality.shared_kernel.errors import NotFound, PreconditionFailed  # noqa: E402

CONNECTOR = 'CONNECTOR'
_SECRETS = SecretStore(DEFAULT_SERVICE)


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ConnectorOut(BaseModel):
    id: str
    kind: str
    provider: str
    provider_label: str
    name: str
    endpoint: str | None
    secret_ref: str | None
    settings: dict
    allowed: bool = Field(description='La instalación lo autoriza')
    allow_evidence: bool = Field(description='La instalación deja salir la evidencia de un defecto hacia él')
    secret_present: bool = Field(description='El secreto existe en el almacén del sistema o como variable de entorno')
    updated_at: dt.datetime | None


def _connector_out(c: governance.Connector, policy) -> ConnectorOut:
    return ConnectorOut(id=c.id, kind=c.kind.value, provider=c.provider,
                        provider_label=governance.PROVIDER_LABELS.get(c.provider, c.provider), name=c.name,
                        endpoint=c.endpoint, secret_ref=c.secret_ref, settings=c.settings,
                        allowed=bool(policy and policy.allowed),
                        allow_evidence=bool(policy and governance.EVIDENCE in policy.data_policy.allowed_data),
                        secret_present=bool(c.secret_ref and _SECRETS.get(c.secret_ref)), updated_at=c.updated_at)


def tracker_client(connector: governance.Connector):
    """The connector's client, with its secret from the system store (or its environment variable)."""
    try:
        return trackers.client_for(connector.provider, connector.settings, connector.endpoint,
                                   _SECRETS.get(connector.secret_ref or ''))
    except trackers.TrackerError as exc:
        raise PreconditionFailed(str(exc))


class ConnectorsInput(_Input):
    kind: governance.ConnectorKind | None = governance.ConnectorKind.ISSUE_TRACKER


class ConnectorsOutput(BaseModel):
    connectors: list[ConnectorOut]


def _connectors(ctx: CapabilityContext, data: ConnectorsInput) -> ConnectorsOutput:
    return ConnectorsOutput(connectors=[_connector_out(c, p) for c, p in governance.connectors(ctx.connection, data.kind)])


class ConnectorInput(_Input):
    provider: str = Field(..., description='azure_devops o jira')
    name: str = Field(..., max_length=250)
    secret_ref: str = Field(..., max_length=64, description='El NOMBRE del secreto (token o PAT), nunca su valor')
    settings: dict = Field(default_factory=dict, description='Azure DevOps: organization · Jira: site_url, email')
    endpoint: str | None = Field(None, max_length=500, description='Otra URL base (Azure DevOps Server, un sitio propio)')
    allow_evidence: bool = Field(False, description='Deja salir la evidencia (cuerpos de petición y respuesta)')


class ConnectorOutput(BaseModel):
    connector: ConnectorOut


def _create(ctx: CapabilityContext, data: ConnectorInput) -> ConnectorOutput:
    connector, policy = governance.create_connector(
        ctx.connection, kind=governance.ConnectorKind.ISSUE_TRACKER, provider=data.provider, name=data.name,
        secret_ref=data.secret_ref, settings=data.settings, endpoint=data.endpoint,
        allow_evidence=data.allow_evidence, by=ctx.actor.id, at=utc_now())
    ctx.touch(CONNECTOR, connector.id)
    return ConnectorOutput(connector=_connector_out(connector, policy))


class ConnectorRef(_Input):
    connector_id: str = Field(..., max_length=36)


class ConnectorUpdateInput(ConnectorRef):
    name: str | None = Field(None, max_length=250)
    secret_ref: str | None = Field(None, max_length=64)
    settings: dict | None = None
    endpoint: str | None = Field(None, max_length=500)
    allow_evidence: bool | None = None
    allowed: bool | None = None


def _update(ctx: CapabilityContext, data: ConnectorUpdateInput) -> ConnectorOutput:
    fields = data.model_dump(exclude_unset=True, exclude={'connector_id', 'allow_evidence', 'allowed'})
    connector, policy = governance.update_connector(ctx.connection, data.connector_id, by=ctx.actor.id, at=utc_now(),
                                                    allowed=data.allowed, allow_evidence=data.allow_evidence, **fields)
    ctx.touch(CONNECTOR, connector.id)
    return ConnectorOutput(connector=_connector_out(connector, policy))


class ConnectorDeleteOutput(BaseModel):
    id: str
    name: str


def _delete(ctx: CapabilityContext, data: ConnectorRef) -> ConnectorDeleteOutput:
    removed = governance.delete_connector(ctx.connection, data.connector_id)
    ctx.touch(CONNECTOR, removed.id)
    return ConnectorDeleteOutput(id=removed.id, name=removed.name)


class TestOutput(BaseModel):
    ok: bool
    message: str


def _test(ctx: CapabilityContext, data: ConnectorRef) -> TestOutput:
    connector = governance.get_connector(ctx.connection, data.connector_id)
    ctx.touch(CONNECTOR, connector.id)
    try:
        return TestOutput(ok=True, message=tracker_client(connector).test())
    except (trackers.TrackerError, PreconditionFailed) as exc:
        return TestOutput(ok=False, message=str(exc))


class DestinationOut(BaseModel):
    connector: ConnectorOut | None
    target: str = ''
    work_item_type: str = 'Bug'
    allow_evidence: bool = Field(False, description='Efectivo: la instalación Y el proyecto dejan salir la evidencia')
    allowed: bool = False
    reason: str = ''


class DestinationOutput(BaseModel):
    destination: DestinationOut


def _destination_out(ctx: CapabilityContext) -> DestinationOut:
    found = governance.defect_destination(ctx.connection, ctx.project_id)
    if found is None:
        return DestinationOut(connector=None, reason='Este proyecto no entrega sus defectos a ningún gestor')
    connector, policy, access = found
    installation = next((p for c, p in governance.connectors(ctx.connection) if c.id == connector.id), None)
    return DestinationOut(connector=_connector_out(connector, installation), target=policy.settings.get('target') or '',
                          work_item_type=policy.settings.get('work_item_type') or 'Bug',
                          allow_evidence=access.allowed and governance.EVIDENCE in access.data_policy.allowed_data,
                          allowed=access.allowed, reason=access.reason)


def _get_destination(ctx: CapabilityContext, data: _Input) -> DestinationOutput:
    return DestinationOutput(destination=_destination_out(ctx))


class DestinationInput(_Input):
    connector_id: str | None = Field(None, max_length=36, description='Vacío: el proyecto no entrega defectos')
    target: str = Field('', max_length=250, description='El proyecto de Azure DevOps o la clave del proyecto de Jira')
    work_item_type: str = Field('Bug', max_length=64)
    allow_evidence: bool = Field(True, description='El proyecto deja salir la evidencia (solo restringe)')


def _set_destination(ctx: CapabilityContext, data: DestinationInput) -> DestinationOutput:
    governance.set_defect_destination(ctx.connection, ctx.project_id, connector_id=data.connector_id,
                                      target=data.target, work_item_type=data.work_item_type,
                                      allow_evidence=data.allow_evidence, by=ctx.actor.id, at=utc_now())
    ctx.touch(CONNECTOR, data.connector_id or ctx.project_id)
    return DestinationOutput(destination=_destination_out(ctx))


class _Empty(_Input):
    pass


CAPABILITIES += [
    Capability('governance.connectors.list', 'Lista los conectores de la instalación (gestores de defectos), con si '
               'la instalación los autoriza y si su secreto existe.', EffectClass.READ, ConnectorsInput,
               ConnectorsOutput, _connectors),
    Capability('governance.connectors.create', 'Crea un gestor de defectos (Azure DevOps o Jira) y lo autoriza para '
               'la instalación; guarda el nombre del secreto, nunca su valor.', EffectClass.WRITE, ConnectorInput,
               ConnectorOutput, _create),
    Capability('governance.connectors.update', 'Cambia un conector o lo que la instalación deja salir hacia él.',
               EffectClass.WRITE, ConnectorUpdateInput, ConnectorOutput, _update),
    Capability('governance.connectors.delete', 'Elimina un conector y sus políticas.', EffectClass.DESTRUCTIVE,
               ConnectorRef, ConnectorDeleteOutput, _delete),
    Capability('governance.connectors.test', 'Prueba la conexión con el gestor.', EffectClass.EXECUTE, ConnectorRef,
               TestOutput, _test),
    Capability('governance.defect_destination.get', 'Dónde entrega el proyecto sus defectos.', EffectClass.READ,
               _Empty, DestinationOutput, _get_destination, requires_project=True),
    Capability('governance.defect_destination.set', 'Elige el gestor, el proyecto y el tipo de work item donde van '
               'los defectos del proyecto, y si deja salir la evidencia.', EffectClass.WRITE, DestinationInput,
               DestinationOutput, _set_destination, requires_project=True),
]


# --------------------------------------------------------------------------- the AI model connection (CR-1, CR-25)

class ModelStatusOutput(BaseModel):
    ready: bool
    local: bool | None
    problem: str | None
    summary: str


class _NoModelInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


def _model_status(ctx: CapabilityContext, data: _NoModelInput) -> ModelStatusOutput:
    return ModelStatusOutput(**governance.model_status(ctx.connection))


class ProfileOut(BaseModel):
    id: str
    name: str


class ProfilesOutput(BaseModel):
    profiles: list[ProfileOut] = Field(description='Los modelos registrados, por nombre')
    active_id: str | None = Field(description='El que está en uso, si se eligió uno')


def _setting_value(ctx: CapabilityContext, setting_id: str):
    found = governance.get_setting(ctx.connection, setting_id)
    return found.attributes.get('value') if found else None


def _put_setting(ctx: CapabilityContext, setting_id: str, value) -> None:
    if governance.get_setting(ctx.connection, setting_id) is None:
        governance.create_setting(ctx.connection, id=setting_id, attributes={'value': value}, by=ctx.actor.id,
                                  at=utc_now())
    else:
        governance.update_setting(ctx.connection, setting_id, attributes={'value': value}, by=ctx.actor.id,
                                  at=utc_now())


def _model_profiles(ctx: CapabilityContext, data: _NoModelInput) -> ProfilesOutput:
    found = sorted(governance.list_model_profiles(ctx.connection), key=lambda p: (p.name or '').lower())
    return ProfilesOutput(profiles=[ProfileOut(id=p.id, name=p.name) for p in found],
                          active_id=_setting_value(ctx, governance.ACTIVE_MODEL_SETTING))


class ProfileRef(BaseModel):
    model_config = ConfigDict(extra='forbid')
    profile_id: str = Field(..., max_length=36)


def _activate_model(ctx: CapabilityContext, data: ProfileRef) -> ModelStatusOutput:
    """The registered model becomes the one in use: its connection, and its own key in the single live slot
    (never two models' keys live at once)."""
    profile = governance.get_model_profile(ctx.connection, data.profile_id)
    if profile is None:
        raise NotFound('Ese modelo ya no existe; actualiza la lista.', profile_id=data.profile_id)
    key = governance.read_secret(governance.model_profile_secret(profile.id))
    if key:
        governance.store_secret(ctx.connection, governance.MODEL_KEY_SECRET, key, by=ctx.actor.id, at=utc_now())
    else:
        governance.forget_secret(ctx.connection, governance.MODEL_KEY_SECRET, by=ctx.actor.id, at=utc_now())
    _put_setting(ctx, governance.MODEL_SETTING, {field: profile.attributes.get(field) for field in governance.MODEL_FIELDS
                                                  if field in profile.attributes})
    _put_setting(ctx, governance.ACTIVE_MODEL_SETTING, profile.id)
    return ModelStatusOutput(**governance.model_status(ctx.connection))


CAPABILITIES += [
    Capability('governance.model.profiles', 'Los modelos de IA registrados y cuál está en uso.', EffectClass.READ,
               _NoModelInput, ProfilesOutput, _model_profiles),
    Capability('governance.model.activate', 'Pone en uso un modelo de IA registrado (su conexión y su clave).',
               EffectClass.WRITE, ProfileRef, ModelStatusOutput, _activate_model),
    Capability('governance.model.status', 'Si el modelo de IA conectado se puede usar ahora y, si no, por qué.',
               EffectClass.READ, _NoModelInput, ModelStatusOutput, _model_status),
]


# --------------------------------------------------------------------------- secrets (CR-7)
# Only their names are listed: a value goes to the operating system's credential store and no capability returns it.

class SecretsOutput(BaseModel):
    names: list[str]


def _list_secrets(ctx: CapabilityContext, data: _NoModelInput) -> SecretsOutput:
    return SecretsOutput(names=governance.secret_names(ctx.connection))


class SecretRef(_Input):
    name: str = Field(..., max_length=64)


class SecretInput(SecretRef):
    value: str = Field(..., repr=False, description='Va al almacén de credenciales del sistema, nunca a la base')


class SecretOutput(BaseModel):
    name: str


def _store_secret(ctx: CapabilityContext, data: SecretInput) -> SecretOutput:
    return SecretOutput(name=governance.store_secret(ctx.connection, data.name, data.value, by=ctx.actor.id,
                                                     at=utc_now()))


def _forget_secret(ctx: CapabilityContext, data: SecretRef) -> SecretOutput:
    governance.forget_secret(ctx.connection, data.name, by=ctx.actor.id, at=utc_now())
    return SecretOutput(name=data.name)


CAPABILITIES += [
    Capability('governance.secrets.list', 'Los nombres de los secretos guardados (nunca sus valores).',
               EffectClass.READ, _NoModelInput, SecretsOutput, _list_secrets),
    Capability('governance.secrets.store', 'Guarda un secreto en el almacén de credenciales del sistema.',
               EffectClass.WRITE, SecretInput, SecretOutput, _store_secret),
    Capability('governance.secrets.forget', 'Elimina un secreto del almacén de credenciales. Irreversible.',
               EffectClass.DESTRUCTIVE, SecretRef, SecretOutput, _forget_secret),
]


# --------------------------------------------------------------------------- the AI assistant's memory (CR-3)
# The threads of the assistant (one per conversation, story or test case it talks about), kept in the installation's
# data folder on the backend chosen for them, apart from the workspace's data.

class ThreadRef(BaseModel):
    model_config = ConfigDict(extra='forbid')
    thread_key: str = Field(..., max_length=255)


class ThreadOutput(BaseModel):
    exists: bool
    turns: list[dict]
    enabled: bool | None = Field(description='Si sigue guardando turnos nuevos; None si el hilo no existe')


def _thread(ctx: CapabilityContext, data: ThreadRef) -> ThreadOutput:
    found = governance.assistant_memory.thread(data.thread_key)
    return ThreadOutput(exists=found is not None, turns=found['turns'] if found else [],
                        enabled=found['enabled'] if found else None)


class ThreadSaveInput(ThreadRef):
    turns: list[dict]


class DoneOutput(BaseModel):
    done: bool = True


def _save_thread(ctx: CapabilityContext, data: ThreadSaveInput) -> DoneOutput:
    governance.assistant_memory.save(data.thread_key, data.turns)
    return DoneOutput()


class ThreadEnabledInput(ThreadRef):
    enabled: bool


def _thread_enabled(ctx: CapabilityContext, data: ThreadEnabledInput) -> DoneOutput:
    governance.assistant_memory.set_enabled(data.thread_key, data.enabled)
    return DoneOutput()


def _delete_thread(ctx: CapabilityContext, data: ThreadRef) -> DoneOutput:
    governance.assistant_memory.delete(data.thread_key)
    return DoneOutput()


class ThreadsOutput(BaseModel):
    threads: list[dict] = Field(description='[{id, enabled, turn_count, updated_at}]')
    backend: str = Field(description='json | sqlite: dónde se guardan')


def _threads(ctx: CapabilityContext, data: _NoModelInput) -> ThreadsOutput:
    return ThreadsOutput(threads=governance.assistant_memory.threads(), backend=governance.assistant_memory.backend())


def _clear_threads(ctx: CapabilityContext, data: _NoModelInput) -> DoneOutput:
    governance.assistant_memory.clear_all()
    return DoneOutput()


class BackendInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    backend: str = Field(..., pattern='^(json|sqlite)$')


def _memory_backend(ctx: CapabilityContext, data: BackendInput) -> ThreadsOutput:
    governance.assistant_memory.set_backend(data.backend)
    return _threads(ctx, _NoModelInput())


CAPABILITIES += [
    Capability('governance.assistant_memory.get', 'Los turnos guardados de un hilo del asistente de IA.',
               EffectClass.READ, ThreadRef, ThreadOutput, _thread),
    Capability('governance.assistant_memory.save', 'Reemplaza los turnos guardados de un hilo del asistente.',
               EffectClass.WRITE, ThreadSaveInput, DoneOutput, _save_thread),
    Capability('governance.assistant_memory.set_enabled', 'Si un hilo del asistente sigue guardando turnos nuevos.',
               EffectClass.WRITE, ThreadEnabledInput, DoneOutput, _thread_enabled),
    Capability('governance.assistant_memory.delete', 'Borra un hilo del asistente. Irreversible.',
               EffectClass.DESTRUCTIVE, ThreadRef, DoneOutput, _delete_thread),
    Capability('governance.assistant_memory.list', 'Los hilos guardados del asistente y dónde se guardan.',
               EffectClass.READ, _NoModelInput, ThreadsOutput, _threads),
    Capability('governance.assistant_memory.clear', 'Borra todos los hilos del asistente. Irreversible.',
               EffectClass.DESTRUCTIVE, _NoModelInput, DoneOutput, _clear_threads),
    Capability('governance.assistant_memory.backend', 'Elige dónde se guarda la memoria del asistente (archivos JSON '
               'o una base SQLite propia).', EffectClass.WRITE, BackendInput, ThreadsOutput, _memory_backend),
]
