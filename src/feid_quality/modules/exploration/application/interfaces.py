"""Learning an observed interface from one request and its response (CR-6, for CR-16): the interface of that
project, module, method and path template grows by one observation, or is born with it."""
from __future__ import annotations

import datetime as dt
import threading

from feid_quality.shared_kernel import records as shared_records

from ..domain import interface_shape
from ..domain.interfaces import interface_id, normalize_path
from ..domain.records import ObservedInterface

_IDENTITY = ('id', 'project_id')
_LOCK = threading.RLock()   # a tap observes in several threads: one interface is learnt one observation at a time


def document_of(found: ObservedInterface) -> dict:
    """The interface as one document: what it learnt, with its id and project."""
    return {**found.attributes, 'id': found.id, 'project_id': found.project_id}


def learn(repo, *, by: str, at: dt.datetime, project_id: str | None, module: str, method: str, path: str,
          query: str = '', request_text: str = '', status: int = 0, response_text: str = '',
          duration_ms: float = 0.0, templates=(), origin: str | None = None) -> ObservedInterface:
    key = interface_id(project_id, module, method, normalize_path(path, templates))
    with _LOCK:
        current = repo.get(key)
        doc = interface_shape.learn(
            document_of(current) if current else None, project_id=project_id, module=module, method=method,
            path=path, query=query, request_text=request_text, status=status, response_text=response_text,
            duration_ms=duration_ms, now=at.isoformat(), templates=templates, origin=origin)
        attributes = {k: v for k, v in doc.items() if k not in _IDENTITY}
        if current is None:
            return shared_records.create(repo, ObservedInterface, by=by, at=at, id=key, project_id=project_id,
                                         attributes=attributes)
        return shared_records.change(repo, key, by=by, at=at, attributes=attributes)
