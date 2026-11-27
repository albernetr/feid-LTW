"""Public facade of `governance`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import audit as _audit
from .domain.actor import Actor, ActorKind, AutonomyLevel
from .domain.audit import AuditEvent, AuditOutcome
from .domain.autonomy import AutonomyDecision, Decision, decide as decide_autonomy
from .domain.connectivity import (
    Connector, ConnectorKind, ConnectivityPolicy, DataPolicy, EffectiveAccess, PolicyScope, effective_access)
from .infrastructure.persistence.audit_repository import SqlAuditRepository

__all__ = [
    'Actor', 'ActorKind', 'AutonomyLevel', 'AuditEvent', 'AuditOutcome', 'AutonomyDecision', 'Decision',
    'decide_autonomy', 'Connector', 'ConnectorKind', 'ConnectivityPolicy', 'DataPolicy', 'EffectiveAccess',
    'PolicyScope', 'effective_access', 'record_audit_event', 'list_audit_events',
]


def record_audit_event(connection: Connection, **fields) -> AuditEvent:
    return _audit.record(SqlAuditRepository(connection), **fields)


def list_audit_events(connection: Connection, *, project_id: str | None = None, capability_id: str | None = None,
                      limit: int = 50) -> list[AuditEvent]:
    return _audit.recent(SqlAuditRepository(connection), project_id=project_id, capability_id=capability_id,
                         limit=limit)
