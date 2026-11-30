"""Use cases of the taps (CR-16). Whether the target is a valid address, and the component is of the project, come
checked from the capability."""
from __future__ import annotations

import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import Conflict, NotFound

from ..domain.tap import Tap, free_port


def create(repo, *, project_id: str, name: str, listen_port: int, target: str, company: str = '', owner: str = '',
           test_item_id: str | None = None, by: str, at: dt.datetime, tap_id: str | None = None) -> Tap:
    tap = Tap(id=tap_id or str(uuid.uuid4()), project_id=project_id, name=(name or '').strip(),
              company=(company or '').strip(), owner=(owner or '').strip(), listen_port=listen_port,
              target=(target or '').strip(), test_item_id=test_item_id, revision=1, created_by=by, created_at=at,
              updated_by=by, updated_at=at)
    other = repo.on_port(tap.listen_port)
    if other is not None:
        raise Conflict(f'El puerto {tap.listen_port} ya lo usa el tap «{other.name}»')
    repo.add(tap)
    return tap


def get(repo, tap_id: str, *, project_id: str) -> Tap:
    found = repo.get(tap_id)
    if found is None or found.project_id != project_id:
        raise NotFound('Tap inexistente', tap_id=tap_id)
    return found


def delete(repo, tap_id: str, *, project_id: str) -> Tap:
    """What it learnt stays."""
    found = get(repo, tap_id, project_id=project_id)
    repo.delete(found.id)
    return found


def suggested_port(repo) -> int:
    return free_port(t.listen_port for t in repo.list())
