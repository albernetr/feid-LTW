"""Audit events: one per capability call, also when it is denied or fails. Insert only."""
from __future__ import annotations

import dataclasses
import datetime as dt
from enum import Enum


class AuditOutcome(str, Enum):
    SUCCESS = 'SUCCESS'
    DENIED = 'DENIED'
    ERROR = 'ERROR'


@dataclasses.dataclass(frozen=True)
class AuditEvent:
    id: str
    occurred_at: dt.datetime
    actor_id: str
    capability_id: str
    outcome: AuditOutcome
    correlation_id: str
    project_id: str | None = None
    artifact_type: str | None = None
    artifact_id: str | None = None
    artifact_version: int | None = None
    details: dict = dataclasses.field(default_factory=dict)   # never secrets
