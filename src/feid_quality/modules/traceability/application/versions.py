"""Artifact version use cases."""
from __future__ import annotations

import uuid
from typing import Protocol

from ..domain.versions import ArtifactVersion, VersionOrigin


class VersionRepository(Protocol):
    def add(self, version: ArtifactVersion) -> None: ...

    def history(self, artifact_type: str, artifact_id: str) -> list[ArtifactVersion]: ...


def record(repository: VersionRepository, *, artifact_type: str, artifact_id: str, version: int, snapshot: dict,
           origin: VersionOrigin, created_by: str, created_at, change_summary: str | None = None) -> ArtifactVersion:
    entry = ArtifactVersion(id=str(uuid.uuid4()), artifact_type=artifact_type, artifact_id=artifact_id,
                            version=version, snapshot=snapshot, origin=origin, created_by=created_by,
                            created_at=created_at, change_summary=change_summary)
    repository.add(entry)
    return entry
