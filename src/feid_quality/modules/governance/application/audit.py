"""Audit use cases."""
from __future__ import annotations

import uuid

from feid_quality.shared_kernel.errors import PreconditionFailed

from ..domain.audit import AuditEvent, AuditOutcome
from .ports import AuditRepository

MAX_PAGE = 500


def record(repository: AuditRepository, *, occurred_at, actor_id: str, capability_id: str, outcome: AuditOutcome,
           correlation_id: str, project_id=None, artifact_type=None, artifact_id=None, artifact_version=None,
           details: dict | None = None) -> AuditEvent:
    event = AuditEvent(id=str(uuid.uuid4()), occurred_at=occurred_at, actor_id=actor_id, capability_id=capability_id,
                       outcome=outcome, correlation_id=correlation_id, project_id=project_id,
                       artifact_type=artifact_type, artifact_id=artifact_id, artifact_version=artifact_version,
                       details=details or {})
    repository.add(event)
    return event


def recent(repository: AuditRepository, *, project_id: str | None = None, capability_id: str | None = None,
           limit: int = 50) -> list[AuditEvent]:
    if not 1 <= limit <= MAX_PAGE:
        raise PreconditionFailed(f'El límite debe estar entre 1 y {MAX_PAGE}.', limit=limit)
    return repository.recent(project_id=project_id, capability_id=capability_id, limit=limit)
