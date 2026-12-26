"""Use cases of the mock servers (WB-23). Whether the component is of the project comes checked from the capability."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import Conflict, NotFound

from ..domain.mock import Mock, checked_delay, checked_rules


def create(repo, taps, *, project_id: str, name: str, listen_port: int, test_item_id: str, by: str, at: dt.datetime,
           mock_id: str | None = None) -> Mock:
    mock = Mock(id=mock_id or str(uuid.uuid4()), project_id=project_id, name=(name or '').strip(), listen_port=listen_port,
                test_item_id=test_item_id, revision=1, created_by=by, created_at=at, updated_by=by, updated_at=at)
    other = repo.on_port(mock.listen_port)
    tap = taps.on_port(mock.listen_port)
    if other is not None or tap is not None:
        raise Conflict(f'El puerto {mock.listen_port} ya lo usa {f"el mock «{other.name}»" if other else f"el tap «{tap.name}»"}')
    repo.add(mock)
    return mock


def get(repo, mock_id: str, *, project_id: str) -> Mock:
    found = repo.get(mock_id)
    if found is None or found.project_id != project_id:
        raise NotFound('Mock inexistente', mock_id=mock_id)
    return found


def update(repo, mock_id: str, *, project_id: str, delay_ms: int, rules: list, by: str, at: dt.datetime) -> Mock:
    """Its delay and scenarios, all at once (what is not sent is not kept)."""
    found = get(repo, mock_id, project_id=project_id)
    changed = dataclasses.replace(found, delay_ms=checked_delay(delay_ms), rules=checked_rules(rules), revision=found.revision + 1,
                                  updated_by=by, updated_at=at)
    repo.update(changed)
    return changed


def delete(repo, mock_id: str, *, project_id: str) -> Mock:
    found = get(repo, mock_id, project_id=project_id)
    repo.delete(found.id)
    return found

