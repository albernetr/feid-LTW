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
from feid_quality.shared_kernel.errors import PreconditionFailed  # noqa: E402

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


CAPABILITIES += [
    Capability('governance.model.status', 'Si el modelo de IA conectado se puede usar ahora y, si no, por qué.',
               EffectClass.READ, _NoModelInput, ModelStatusOutput, _model_status),
]
