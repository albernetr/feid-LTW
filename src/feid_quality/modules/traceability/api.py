"""Public facade of `traceability`: the only thing other modules and `capabilities` may import (R2).
No module depends on it to write (R6); only the capability pipeline records versions through it."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import versions as _versions
from .domain.versions import ArtifactVersion, VersionOrigin
from .infrastructure.persistence.version_repository import SqlVersionRepository

__all__ = ['ArtifactVersion', 'VersionOrigin', 'record_artifact_version', 'artifact_history']


def record_artifact_version(connection: Connection, **fields) -> ArtifactVersion:
    return _versions.record(SqlVersionRepository(connection), **fields)


def artifact_history(connection: Connection, artifact_type: str, artifact_id: str) -> list[ArtifactVersion]:
    return SqlVersionRepository(connection).history(artifact_type, artifact_id)
