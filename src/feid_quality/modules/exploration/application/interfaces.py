"""What an observed interface goes through (CR-16): it learns from one request and its response, its shape is frozen
as the baseline, or it is forgotten."""
from __future__ import annotations

import datetime as dt
import threading

from feid_quality.shared_kernel.errors import NotFound

from ..domain import interface_shape
from ..domain.interfaces import interface_id, normalize_path
from ..domain.observed_interface import ObservedInterface

_LOCK = threading.RLock()   # a tap observes in several threads: one interface is learnt one observation at a time


def learn(repo, *, by: str, at: dt.datetime, project_id: str, module: str, method: str, path: str, query: str = '',
          request_text: str = '', status: int = 0, response_text: str = '', duration_ms: float = 0.0, templates=(),
          origin: str | None = None) -> ObservedInterface:
    key = interface_id(project_id, module, method, normalize_path(path, templates))
    with _LOCK:
        current = repo.get(key)
        doc = interface_shape.learn(
            current.document() if current else None, project_id=project_id, module=module, method=method,
            path=path, query=query, request_text=request_text, status=status, response_text=response_text,
            duration_ms=duration_ms, now=at.isoformat(), templates=templates, origin=origin)
        return _save(repo, current, doc, by=by, at=at)


def _save(repo, current: ObservedInterface | None, doc: dict, *, by: str, at: dt.datetime) -> ObservedInterface:
    parts = ObservedInterface.parts(doc)
    if current is None:
        found = ObservedInterface(**parts, revision=1, created_by=by, created_at=at, updated_by=by, updated_at=at)
        repo.add(found)
        return found
    found = ObservedInterface(**parts, revision=current.revision + 1, created_by=current.created_by,
                              created_at=current.created_at, updated_by=by, updated_at=at)
    repo.update(found)
    return found


def get(repo, interface_id_: str, *, project_id: str) -> ObservedInterface:
    found = repo.get(interface_id_)
    if found is None or found.project_id != project_id:
        raise NotFound('La interfaz no existe', interface_id=interface_id_)
    return found


def set_baseline(repo, interface_id_: str, *, project_id: str, by: str, at: dt.datetime) -> ObservedInterface:
    with _LOCK:
        current = get(repo, interface_id_, project_id=project_id)
        return _save(repo, current, interface_shape.with_baseline(current.document(), at.isoformat()), by=by, at=at)


def forget(repo, interface_id_: str, *, project_id: str) -> ObservedInterface:
    found = get(repo, interface_id_, project_id=project_id)
    repo.delete(found.id)
    return found
