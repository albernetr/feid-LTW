"""SQL implementation of `AuditRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

from sqlalchemy import Connection, insert, select

from ...domain.audit import AuditEvent, AuditOutcome
from .tables import AUDIT_EVENTS


class SqlAuditRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, event: AuditEvent) -> None:
        self._connection.execute(insert(AUDIT_EVENTS).values(
            id=event.id, occurred_at=event.occurred_at, actor_id=event.actor_id, capability_id=event.capability_id,
            project_id=event.project_id, artifact_type=event.artifact_type, artifact_id=event.artifact_id,
            artifact_version=event.artifact_version, outcome=event.outcome.value,
            correlation_id=event.correlation_id, details=event.details))

    def recent(self, *, project_id, capability_id, limit) -> list[AuditEvent]:
        query = select(AUDIT_EVENTS).order_by(AUDIT_EVENTS.c.occurred_at.desc(), AUDIT_EVENTS.c.id).limit(limit)
        if project_id is not None:
            query = query.where(AUDIT_EVENTS.c.project_id == project_id)
        if capability_id is not None:
            query = query.where(AUDIT_EVENTS.c.capability_id == capability_id)
        return [_to_event(row) for row in self._connection.execute(query).mappings()]


def _to_event(row) -> AuditEvent:
    return AuditEvent(id=row['id'], occurred_at=row['occurred_at'], actor_id=row['actor_id'],
                      capability_id=row['capability_id'], outcome=AuditOutcome(row['outcome']),
                      correlation_id=row['correlation_id'], project_id=row['project_id'],
                      artifact_type=row['artifact_type'], artifact_id=row['artifact_id'],
                      artifact_version=row['artifact_version'], details=row['details'] or {})
