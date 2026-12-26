"""SQL implementation of `VersionRepository`."""
from __future__ import annotations

from sqlalchemy import Connection, insert, select

from ...domain.versions import ArtifactVersion, VersionOrigin
from .tables import ARTIFACT_VERSIONS


class SqlVersionRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, version: ArtifactVersion) -> None:
        self._connection.execute(insert(ARTIFACT_VERSIONS).values(
            id=version.id, artifact_type=version.artifact_type, artifact_id=version.artifact_id,
            version=version.version, snapshot=version.snapshot, change_summary=version.change_summary,
            origin=version.origin.value, created_by=version.created_by, created_at=version.created_at))

    def history(self, artifact_type: str, artifact_id: str) -> list[ArtifactVersion]:
        query = select(ARTIFACT_VERSIONS).where(ARTIFACT_VERSIONS.c.artifact_type == artifact_type,
                                                ARTIFACT_VERSIONS.c.artifact_id == artifact_id) \
            .order_by(ARTIFACT_VERSIONS.c.version)
        return [ArtifactVersion(id=r['id'], artifact_type=r['artifact_type'], artifact_id=r['artifact_id'],
                                version=r['version'], snapshot=r['snapshot'], origin=VersionOrigin(r['origin']),
                                created_by=r['created_by'], created_at=r['created_at'],
                                change_summary=r['change_summary'])
                for r in self._connection.execute(query).mappings()]
