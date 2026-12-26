"""Trace link use cases."""
from __future__ import annotations

import datetime as dt
import uuid

from ..domain.links import LinkOrigin, LinkType, TraceLink
from .ports import LinkRepository


def set_outgoing(repository: LinkRepository, *, project_id: str, link_type: LinkType, source_type: str,
                 source_id: str, source_version: int | None, targets: list[tuple[str, str, int | None]], by: str,
                 at: dt.datetime, origin: LinkOrigin = LinkOrigin.EXPLICIT) -> list[TraceLink]:
    """Makes the outgoing links of one type from `source` exactly `targets` [(type, id, version)]; links that
    stay keep their identity and the versions they were created with."""
    current = {(l.target_type, l.target_id): l for l in repository.outgoing(source_type, source_id, link_type)}
    wanted = {}
    for target_type, target_id, target_version in targets:
        wanted.setdefault((target_type, target_id), target_version)
    for key, link in current.items():
        if key not in wanted:
            repository.remove(link.id)
    result = []
    for (target_type, target_id), target_version in wanted.items():
        link = current.get((target_type, target_id))
        if link is None:
            link = TraceLink(id=str(uuid.uuid4()), project_id=project_id, link_type=link_type,
                             source_type=source_type, source_id=source_id, source_version=source_version,
                             target_type=target_type, target_id=target_id, target_version=target_version,
                             created_by=by, created_at=at, origin=origin)
            repository.add(link)
        result.append(link)
    return result
