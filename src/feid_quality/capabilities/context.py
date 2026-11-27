"""What a handler receives besides its input: who acts, where, the transaction, and how to report versions,
events and the artifact it touched. Versions and events are written by the pipeline in the same transaction."""
from __future__ import annotations

import dataclasses

from sqlalchemy import Connection

from feid_quality.modules.governance.api import Actor

from .descriptor import Capability


@dataclasses.dataclass(frozen=True)
class PendingVersion:
    artifact_type: str
    artifact_id: str
    version: int
    snapshot: dict
    change_summary: str | None = None


@dataclasses.dataclass(frozen=True)
class PendingEvent:
    event_type: str
    aggregate_type: str
    aggregate_id: str
    payload: dict


@dataclasses.dataclass
class CapabilityContext:
    capability: Capability
    actor: Actor
    project_id: str | None
    correlation_id: str
    connection: Connection
    may_change_approved: bool
    versions: list[PendingVersion] = dataclasses.field(default_factory=list)
    events: list[PendingEvent] = dataclasses.field(default_factory=list)
    artifact: tuple[str, str, int | None] | None = None   # (type, id, version) for the audit event

    def touch(self, artifact_type: str, artifact_id: str, version: int | None = None) -> None:
        self.artifact = (artifact_type, artifact_id, version)

    def record_version(self, artifact_type: str, artifact_id: str, version: int, snapshot: dict,
                       change_summary: str | None = None) -> None:
        self._require_write('record a version')
        self.versions.append(PendingVersion(artifact_type, artifact_id, version, snapshot, change_summary))
        self.touch(artifact_type, artifact_id, version)

    def emit(self, event_type: str, aggregate_type: str, aggregate_id: str, payload: dict | None = None) -> None:
        self._require_write('publish an event')
        if event_type not in self.capability.events:
            raise RuntimeError(f'{self.capability.id} does not declare the event {event_type}')
        self.events.append(PendingEvent(event_type, aggregate_type, aggregate_id, payload or {}))

    def _require_write(self, what: str) -> None:
        if not self.capability.effect.writes:
            raise RuntimeError(f'A {self.capability.effect.value} capability cannot {what}')
