"""Public facade of `traceability`: the only thing other modules and `capabilities` may import (R2).
No module depends on it to write (R6); the capability pipeline records versions and capabilities record links
through it."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from .application import links as _links
from .application import versions as _versions
from .domain.links import LinkOrigin, LinkType, TraceLink
from .domain.versions import ArtifactVersion, VersionOrigin
from .infrastructure.persistence.link_repository import SqlLinkRepository
from .infrastructure.persistence.version_repository import SqlVersionRepository

__all__ = ['ArtifactVersion', 'VersionOrigin', 'record_artifact_version', 'artifact_history', 'LinkType',
           'LinkOrigin', 'TraceLink', 'set_outgoing_links', 'outgoing_links', 'incoming_links',
           'remove_links_of']


def record_artifact_version(connection: Connection, **fields) -> ArtifactVersion:
    return _versions.record(SqlVersionRepository(connection), **fields)


def artifact_history(connection: Connection, artifact_type: str, artifact_id: str) -> list[ArtifactVersion]:
    return SqlVersionRepository(connection).history(artifact_type, artifact_id)


def set_outgoing_links(connection: Connection, *, project_id: str, link_type: LinkType, source_type: str,
                       source_id: str, source_version: int | None, targets: list[tuple[str, str, int | None]],
                       by: str, at: dt.datetime, origin: LinkOrigin = LinkOrigin.EXPLICIT) -> list[TraceLink]:
    return _links.set_outgoing(SqlLinkRepository(connection), project_id=project_id, link_type=link_type,
                               source_type=source_type, source_id=source_id, source_version=source_version,
                               targets=targets, by=by, at=at, origin=origin)


def outgoing_links(connection: Connection, source_type: str, source_id: str,
                   link_type: LinkType | None = None) -> list[TraceLink]:
    return SqlLinkRepository(connection).outgoing(source_type, source_id, link_type)


def incoming_links(connection: Connection, target_type: str, target_id: str,
                   link_type: LinkType | None = None) -> list[TraceLink]:
    return SqlLinkRepository(connection).incoming(target_type, target_id, link_type)


def remove_links_of(connection: Connection, artifact_type: str, artifact_id: str) -> None:
    SqlLinkRepository(connection).remove_touching(artifact_type, artifact_id)
