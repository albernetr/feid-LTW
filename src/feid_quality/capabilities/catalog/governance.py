"""Governance capabilities."""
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
