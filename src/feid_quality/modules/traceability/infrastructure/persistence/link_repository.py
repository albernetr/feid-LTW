"""SQL persistence of trace links, bound to the connection of the current unit of work."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, or_, and_, select

from ...domain.links import LinkOrigin, LinkType, TraceLink
from .tables import TRACE_LINKS


class SqlLinkRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, link: TraceLink) -> None:
        self._connection.execute(insert(TRACE_LINKS).values(
            id=link.id, project_id=link.project_id, link_type=link.link_type.value, source_type=link.source_type,
            source_id=link.source_id, source_version=link.source_version, target_type=link.target_type,
            target_id=link.target_id, target_version=link.target_version, origin=link.origin.value,
            created_by=link.created_by, created_at=link.created_at))

    def remove(self, link_id: str) -> None:
        self._connection.execute(delete(TRACE_LINKS).where(TRACE_LINKS.c.id == link_id))

    def outgoing(self, source_type: str, source_id: str, link_type: LinkType | None = None) -> list[TraceLink]:
        query = select(TRACE_LINKS).where(TRACE_LINKS.c.source_type == source_type,
                                          TRACE_LINKS.c.source_id == source_id)
        if link_type is not None:
            query = query.where(TRACE_LINKS.c.link_type == link_type.value)
        return [_to_link(r) for r in self._connection.execute(query.order_by(TRACE_LINKS.c.created_at)).mappings()]

    def incoming(self, target_type: str, target_id: str, link_type: LinkType | None = None) -> list[TraceLink]:
        query = select(TRACE_LINKS).where(TRACE_LINKS.c.target_type == target_type,
                                          TRACE_LINKS.c.target_id == target_id)
        if link_type is not None:
            query = query.where(TRACE_LINKS.c.link_type == link_type.value)
        return [_to_link(r) for r in self._connection.execute(query.order_by(TRACE_LINKS.c.created_at)).mappings()]

    def remove_touching(self, artifact_type: str, artifact_id: str) -> None:
        self._connection.execute(delete(TRACE_LINKS).where(or_(
            and_(TRACE_LINKS.c.source_type == artifact_type, TRACE_LINKS.c.source_id == artifact_id),
            and_(TRACE_LINKS.c.target_type == artifact_type, TRACE_LINKS.c.target_id == artifact_id))))


def _to_link(row) -> TraceLink:
    return TraceLink(id=row['id'], project_id=row['project_id'], link_type=LinkType(row['link_type']),
                     source_type=row['source_type'], source_id=row['source_id'], target_type=row['target_type'],
                     target_id=row['target_id'], created_by=row['created_by'], created_at=row['created_at'],
                     source_version=row['source_version'], target_version=row['target_version'],
                     origin=LinkOrigin(row['origin']))
