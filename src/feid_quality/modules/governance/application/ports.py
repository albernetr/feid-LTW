"""Ports governance needs from its infrastructure."""
from __future__ import annotations

from typing import Protocol

from ..domain.audit import AuditEvent


class AuditRepository(Protocol):
    def add(self, event: AuditEvent) -> None: ...

    def recent(self, *, project_id: str | None, capability_id: str | None, limit: int) -> list[AuditEvent]: ...
