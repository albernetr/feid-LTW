"""Integrations (CR-20): the issue trackers of the installation —how to reach them, the name of their secret and what
may leave towards them— and the connections of a project to them: where its defects go, which tickets may receive
its evidence, and changing a ticket by hand. The rules live in `governance`; the clients, in `platform.trackers`."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.modules.projects import api as projects
from feid_quality.platform import trackers
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability

CONNECTOR = 'CONNECTOR'


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- the trackers of the installation

class UseOut(BaseModel):
    project: str
    target: str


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
    allow_evidence: bool = Field(description='La instalación deja salir la evidencia de una ejecución hacia él')
    secret_present: bool = Field(description='El secreto existe en el almacén del sistema o como variable de entorno')
    used_by: list[UseOut] = Field([], description='Los proyectos conectados a él')
    updated_at: dt.datetime | None


def _connector_out(ctx: CapabilityContext, c: governance.Connector, policy) -> ConnectorOut:
    return ConnectorOut(id=c.id, kind=c.kind.value, provider=c.provider,
                        provider_label=governance.PROVIDER_LABELS.get(c.provider, c.provider), name=c.name,
                        endpoint=c.endpoint, secret_ref=c.secret_ref, settings=c.settings,
                        allowed=bool(policy and policy.allowed),
                        allow_evidence=bool(policy and governance.EVIDENCE in policy.data_policy.allowed_data),
                        secret_present=bool(c.secret_ref and governance.read_secret(c.secret_ref)),
                        updated_at=c.updated_at)


def tracker_client(connector: governance.Connector):
    """The connector's client, with its secret from the system store (or its environment variable)."""
    try:
        return trackers.client_for(connector.provider, connector.settings, connector.endpoint,
                                   governance.read_secret(connector.secret_ref or ''))
    except trackers.TrackerError as exc:
        raise PreconditionFailed(str(exc)) from exc


class ConnectorsOutput(BaseModel):
    connectors: list[ConnectorOut]


def _connectors(ctx: CapabilityContext, data: _Input) -> ConnectorsOutput:
    names = {p.id: p.name for p in projects.list_projects(ctx.connection)}
    uses: dict[str, list[UseOut]] = {}
    for connector, policy in governance.connections(ctx.connection):
        uses.setdefault(connector.id, []).append(UseOut(project=names.get(policy.project_id, ''), target=policy.target))
    return ConnectorsOutput(connectors=[
        _connector_out(ctx, c, p).model_copy(update={'used_by': sorted(uses.get(c.id, []), key=lambda u: u.project)})
        for c, p in governance.connectors(ctx.connection, governance.ConnectorKind.ISSUE_TRACKER)])


class _Secret(_Input):
    secret_value: str | None = Field(None, repr=False, description='Para guardarlo ahora: va al almacén de '
                                                                   'credenciales del sistema, nunca a la base')


class ConnectorInput(_Secret):
    provider: str = Field(..., description='azure_devops o jira')
    name: str = Field(..., max_length=250)
    secret_ref: str = Field(..., max_length=64, description='El NOMBRE del secreto (token o PAT), nunca su valor')
    settings: dict = Field(default_factory=dict, description='Azure DevOps: organization · Jira: site_url, email')
    endpoint: str | None = Field(None, max_length=500, description='Otra URL base (Azure DevOps Server, un sitio propio)')
    allowed: bool = Field(True, description='La instalación autoriza este servicio externo')
    allow_evidence: bool = Field(False, description='Deja salir la evidencia (cuerpos de petición y respuesta)')


class ConnectorOutput(BaseModel):
    connector: ConnectorOut


def _saved(ctx: CapabilityContext, connector: governance.Connector, policy, secret_value: str | None) -> ConnectorOutput:
    if secret_value:
        governance.store_secret(ctx.connection, connector.secret_ref, secret_value, by=ctx.actor.id, at=utc_now())
    ctx.touch(CONNECTOR, connector.id)
    return ConnectorOutput(connector=_connector_out(ctx, connector, policy))


def _create(ctx: CapabilityContext, data: ConnectorInput) -> ConnectorOutput:
    connector, policy = governance.create_connector(
        ctx.connection, kind=governance.ConnectorKind.ISSUE_TRACKER, by=ctx.actor.id, at=utc_now(),
        **data.model_dump(exclude={'secret_value'}))
    return _saved(ctx, connector, policy, data.secret_value)


class ConnectorRef(_Input):
    connector_id: str = Field(..., max_length=36)


class ConnectorUpdateInput(ConnectorRef, _Secret):
    name: str | None = Field(None, max_length=250)
    secret_ref: str | None = Field(None, max_length=64)
    settings: dict | None = None
    endpoint: str | None = Field(None, max_length=500)
    allow_evidence: bool | None = None
    allowed: bool | None = None


def _require_tracker(ctx: CapabilityContext, connector_id: str) -> governance.Connector:
    found = governance.get_connector(ctx.connection, connector_id)
    if found.kind is not governance.ConnectorKind.ISSUE_TRACKER:
        raise NotFound('Ese conector no es un gestor de defectos', connector_id=connector_id)
    return found


def _update(ctx: CapabilityContext, data: ConnectorUpdateInput) -> ConnectorOutput:
    _require_tracker(ctx, data.connector_id)
    fields = data.model_dump(exclude_unset=True, exclude={'connector_id', 'secret_value', 'allow_evidence', 'allowed'})
    connector, policy = governance.update_connector(ctx.connection, data.connector_id, by=ctx.actor.id, at=utc_now(),
                                                    allowed=data.allowed, allow_evidence=data.allow_evidence, **fields)
    return _saved(ctx, connector, policy, data.secret_value)


class ConnectorDeleteOutput(BaseModel):
    id: str
    name: str


def _delete(ctx: CapabilityContext, data: ConnectorRef) -> ConnectorDeleteOutput:
    _require_tracker(ctx, data.connector_id)
    removed = governance.delete_connector(ctx.connection, data.connector_id)
    ctx.touch(CONNECTOR, removed.id)
    return ConnectorDeleteOutput(id=removed.id, name=removed.name)


class TestOutput(BaseModel):
    ok: bool
    message: str


def _test(ctx: CapabilityContext, data: ConnectorRef) -> TestOutput:
    connector = _require_tracker(ctx, data.connector_id)
    ctx.touch(CONNECTOR, connector.id)
    access = governance.connector_access(ctx.connection, connector, None)
    if not access.allowed:
        return TestOutput(ok=False, message=access.reason)
    try:
        return TestOutput(ok=True, message=tracker_client(connector).test())
    except (trackers.TrackerError, PreconditionFailed) as exc:
        return TestOutput(ok=False, message=str(exc))


# --------------------------------------------------------------------------- the connections of a project

class ConnectionOut(BaseModel):
    id: str
    connector_id: str
    connector_name: str
    provider: str
    provider_label: str
    target: str = Field(description='El proyecto de Azure DevOps o la clave del proyecto de Jira')
    work_item_type: str
    receives_defects: bool = Field(description='Los defectos del proyecto van a esta')
    allow_evidence: bool = Field(description='El proyecto deja salir la evidencia hacia ella')
    evidence: bool = Field(description='Efectivo: la instalación Y el proyecto la dejan salir')
    allowed: bool
    reason: str


class ConnectionsOutput(BaseModel):
    connections: list[ConnectionOut]


def _connection_out(ctx: CapabilityContext, connector: governance.Connector, policy) -> ConnectionOut:
    access = governance.connection_access(ctx.connection, connector, policy)
    return ConnectionOut(id=policy.id, connector_id=connector.id, connector_name=connector.name,
                         provider=connector.provider,
                         provider_label=governance.PROVIDER_LABELS.get(connector.provider, connector.provider),
                         target=policy.target, work_item_type=policy.work_item_type,
                         receives_defects=policy.defect_destination,
                         allow_evidence=governance.EVIDENCE in policy.data_policy.allowed_data,
                         evidence=governance.EVIDENCE in access.data_policy.allowed_data, allowed=access.allowed,
                         reason=access.reason)


def own_connection(ctx: CapabilityContext, connection_id: str):
    """(connector, policy, what it may do) of a connection of the project."""
    found = governance.connection(ctx.connection, connection_id)
    if found is None or found[1].project_id != ctx.project_id:
        raise NotFound('Esa integración ya no existe en el proyecto', connection_id=connection_id)
    return (*found, governance.connection_access(ctx.connection, *found))


def usable_connection(ctx: CapabilityContext, connection_id: str):
    """The same, refused when the installation or the project does not authorize it."""
    connector, policy, access = own_connection(ctx, connection_id)
    if not access.allowed:
        raise PreconditionFailed(access.reason)
    return connector, policy, access


def _connections(ctx: CapabilityContext, data: _Input) -> ConnectionsOutput:
    return ConnectionsOutput(connections=[_connection_out(ctx, c, p)
                                          for c, p in governance.connections(ctx.connection, ctx.project_id)])


class ConnectionInput(_Input):
    connection_id: str | None = Field(None, max_length=36, description='La que se cambia, o el id de una nueva')
    connector_id: str = Field(..., max_length=36)
    target: str = Field('', max_length=250, description='El proyecto de Azure DevOps o la clave del proyecto de Jira')
    work_item_type: str = Field('Bug', max_length=64, description='De los defectos que se le entregan')
    receives_defects: bool = Field(False, description='Los defectos del proyecto van a esta (y a ninguna otra)')
    allow_evidence: bool = Field(True, description='El proyecto deja salir la evidencia (solo restringe)')


class ConnectionOutput(BaseModel):
    connection: ConnectionOut


def _save_connection(ctx: CapabilityContext, data: ConnectionInput) -> ConnectionOutput:
    _require_tracker(ctx, data.connector_id)
    connector, policy = governance.save_connection(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id,
                                                   at=utc_now(), **data.model_dump())
    ctx.touch(CONNECTOR, connector.id)
    return ConnectionOutput(connection=_connection_out(ctx, connector, policy))


class ConnectionRef(_Input):
    connection_id: str = Field(..., max_length=36)


class ConnectionDeleteOutput(BaseModel):
    id: str


def _delete_connection(ctx: CapabilityContext, data: ConnectionRef) -> ConnectionDeleteOutput:
    connector, policy, _ = own_connection(ctx, data.connection_id)
    governance.delete_connection(ctx.connection, policy.id)
    ctx.touch(CONNECTOR, connector.id)
    return ConnectionDeleteOutput(id=policy.id)


def _test_connection(ctx: CapabilityContext, data: ConnectionRef) -> TestOutput:
    """That the secret reaches the connection's own project there, not only the tracker."""
    connector, policy, access = own_connection(ctx, data.connection_id)
    ctx.touch(CONNECTOR, connector.id)
    if not access.allowed:
        return TestOutput(ok=False, message=access.reason)
    try:
        client = tracker_client(connector)
        return TestOutput(ok=True, message=client.test_target(policy.target) if policy.target else client.test())
    except (trackers.TrackerError, PreconditionFailed) as exc:
        return TestOutput(ok=False, message=str(exc))


# --------------------------------------------------------------------------- a ticket, by hand

class TicketRef(ConnectionRef):
    ticket: str = Field(..., max_length=64, description='La clave de Jira (PROJ-123) o el número del work item')


class TicketOutput(BaseModel):
    title: str
    state: str
    assigned_to: str
    states: list[str] = Field(description='A cuáles puede pasar ahora')
    url: str


def _ticket(ctx: CapabilityContext, data: TicketRef) -> TicketOutput:
    connector, policy, _ = usable_connection(ctx, data.connection_id)
    ctx.touch(CONNECTOR, connector.id)
    ticket = data.ticket.strip()
    try:
        client = tracker_client(connector)
        return TicketOutput(**client.read(policy.target, ticket), url=client.url(policy.target, ticket))
    except trackers.TrackerError as exc:
        raise PreconditionFailed(str(exc)) from exc


class TicketUpdateInput(TicketRef):
    assign_to: str | None = Field(None, max_length=255, description='Su email; en Jira también su nombre')
    state: str | None = Field(None, max_length=128, description='El nombre del estado')


class TicketUpdateOutput(BaseModel):
    assigned_to: str | None
    state: str | None


def _update_ticket(ctx: CapabilityContext, data: TicketUpdateInput) -> TicketUpdateOutput:
    connector, policy, _ = usable_connection(ctx, data.connection_id)
    ctx.touch(CONNECTOR, connector.id)
    ticket, who, state = data.ticket.strip(), (data.assign_to or '').strip(), (data.state or '').strip()
    if not who and not state:
        raise InvalidValue('Indica a quién asignarlo, el nuevo estado, o ambos')
    client = tracker_client(connector)
    assigned = None
    try:
        assigned = client.assign(policy.target, ticket, who) if who else None
        moved = client.set_state(policy.target, ticket, state) if state else None
    except trackers.TrackerError as exc:
        done = f'Quedó asignado a {assigned}, pero el estado no cambió. ' if assigned else ''
        raise PreconditionFailed(f'{done}{exc}') from exc
    return TicketUpdateOutput(assigned_to=assigned, state=moved)


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('governance.connectors.list', 'Lista los conectores de la instalación (gestores de defectos), con si '
               'la instalación los autoriza, si su secreto existe y qué proyectos los usan.', EffectClass.READ,
               _Input, ConnectorsOutput, _connectors),
    Capability('governance.connectors.create', 'Crea un gestor de defectos (Azure DevOps o Jira) y lo autoriza para '
               'la instalación; guarda el nombre del secreto, nunca su valor.', EffectClass.WRITE, ConnectorInput,
               ConnectorOutput, _create),
    Capability('governance.connectors.update', 'Cambia un conector, si la instalación lo autoriza o lo que deja salir '
               'hacia él.', EffectClass.WRITE, ConnectorUpdateInput, ConnectorOutput, _update),
    Capability('governance.connectors.delete', 'Elimina un conector y las conexiones de los proyectos a él.',
               EffectClass.DESTRUCTIVE, ConnectorRef, ConnectorDeleteOutput, _delete),
    Capability('governance.connectors.test', 'Prueba la conexión con el gestor.', EffectClass.EXECUTE, ConnectorRef,
               TestOutput, _test),
    Capability('governance.connections.list', 'A qué gestores está conectado el proyecto, cuál recibe sus defectos y '
               'qué deja salir hacia cada uno.', EffectClass.READ, _Input, ConnectionsOutput, _connections, **_REF),
    Capability('governance.connections.save', 'Conecta el proyecto a un gestor, o cambia la conexión: a qué proyecto '
               'de allá, si recibe los defectos y si deja salir la evidencia.', EffectClass.WRITE, ConnectionInput,
               ConnectionOutput, _save_connection, **_REF),
    Capability('governance.connections.delete', 'Desconecta el proyecto de un gestor (el gestor queda en la '
               'instalación).', EffectClass.DESTRUCTIVE, ConnectionRef, ConnectionDeleteOutput, _delete_connection,
               **_REF),
    Capability('governance.connections.test', 'Prueba que el secreto llegue al proyecto de allá.', EffectClass.EXECUTE,
               ConnectionRef, TestOutput, _test_connection, **_REF),
    Capability('governance.tickets.get', 'Lee un ticket o work item: título, estado, a quién está asignado y a qué '
               'estados puede pasar.', EffectClass.EXECUTE, TicketRef, TicketOutput, _ticket, **_REF),
    Capability('governance.tickets.update', 'Asigna un ticket o work item, cambia su estado, o ambos.',
               EffectClass.EXECUTE, TicketUpdateInput, TicketUpdateOutput, _update_ticket, **_REF),
]
