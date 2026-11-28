"""Public facade of `governance`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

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
    'delete_connector', 'connector_access', 'defect_destination', 'set_defect_destination',
    'delete_policies_for_project', 'migrate_connector', 'project_policies', 'get_policy', 'delete_policy',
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


def set_defect_destination(connection: Connection, project_id: str, **fields):
    return _connectors.set_destination(SqlConnectorRepository(connection), project_id, **fields)


def delete_policies_for_project(connection: Connection, project_id: str) -> int:
    return _connectors.delete_for_project(SqlConnectorRepository(connection), project_id)


def migrate_connector(connection: Connection, connector: Connector, policies: list[ConnectivityPolicy]) -> str:
    return _connectors.migrate(SqlConnectorRepository(connection), connector, policies)


def project_policies(connection: Connection, project_id: str | None = None):
    return _connectors.project_policies(SqlConnectorRepository(connection), project_id)


def get_policy(connection: Connection, policy_id: str):
    return _connectors.get_policy(SqlConnectorRepository(connection), policy_id)


def delete_policy(connection: Connection, policy_id: str) -> None:
    _connectors.delete_policy(SqlConnectorRepository(connection), policy_id)
