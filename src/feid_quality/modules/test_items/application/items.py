"""Use cases of test items: create, change, delete (CR-5/CR-6)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Protocol

from feid_quality.shared_kernel import stored
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..domain.item import TestItem, TestItemKind


class TestItemRepository(Protocol):
    __test__ = False

    def get(self, item_id: str) -> TestItem | None: ...

    def list(self, project_id: str | None = None, kind: TestItemKind | None = None) -> list[TestItem]: ...

    def add(self, item: TestItem) -> None: ...

    def update(self, item: TestItem) -> None: ...

    def delete(self, item_id: str) -> None: ...


def create(repo: TestItemRepository, *, project_id: str, kind: TestItemKind, name: str, by: str, at: dt.datetime,
           id: str | None = None, parent_id: str | None = None, description: str = '',
           definition: dict | None = None) -> TestItem:
    if parent_id is not None:
        _parent(repo, project_id, parent_id)
    item = TestItem(id=id or str(uuid.uuid4()), project_id=project_id, kind=kind, name=name.strip(), created_by=by,
                    created_at=at, updated_by=by, updated_at=at, parent_id=parent_id, description=description or '',
                    definition=dict(definition or {}))
    if repo.get(item.id) is not None:
        raise InvalidValue('Ya existe un objeto de prueba con ese identificador')
    _unique_name(repo, item)
    repo.add(item)
    return item


def update(repo: TestItemRepository, item_id: str, *, by: str, at: dt.datetime, **fields) -> TestItem:
    current = repo.get(item_id)
    if current is None:
        raise NotFound('Objeto de prueba inexistente', test_item_id=item_id)
    if fields.get('parent_id'):
        _parent(repo, current.project_id, fields['parent_id'])
    if 'name' in fields and fields['name'] is not None:
        fields['name'] = fields['name'].strip()
    changes = {k: v for k, v in fields.items() if v is not None or k == 'parent_id'}
    found = dataclasses.replace(current, **changes, updated_by=by, updated_at=at, revision=current.revision + 1)
    _unique_name(repo, found)
    repo.update(found)
    return found


def put(repo: TestItemRepository, item: TestItem) -> TestItem:
    """What comes from another installation (a package): added, or replacing the one with its id."""
    if item.parent_id is not None:
        _parent(repo, item.project_id, item.parent_id)
    _unique_name(repo, item)
    stored.put(repo, item)
    return item


def delete(repo: TestItemRepository, item_id: str) -> TestItem:
    current = repo.get(item_id)
    if current is None:
        raise NotFound('Objeto de prueba inexistente', test_item_id=item_id)
    if current.kind is TestItemKind.SYSTEM:
        linked = [c for c in repo.list(current.project_id, TestItemKind.COMPONENT) if current.id in c.module_ids]
        if linked:
            raise PreconditionFailed(f'No se puede eliminar: tiene {len(linked)} componente(s) ligado(s). '
                                     'Desvincúlalos primero.')
    repo.delete(item_id)
    return current


def _parent(repo: TestItemRepository, project_id: str, parent_id: str) -> None:
    parent = repo.get(parent_id)
    if parent is None or parent.project_id != project_id:
        raise InvalidValue('El objeto de prueba padre no existe en el proyecto')


UNIQUE_NAME_KINDS = {TestItemKind.SYSTEM: 'módulo'}


def _unique_name(repo: TestItemRepository, item: TestItem) -> None:
    """A «Módulo» is named once per project, ignoring capitalization."""
    label = UNIQUE_NAME_KINDS.get(item.kind)
    if label is None:
        return
    taken = any(other.id != item.id and other.name.strip().lower() == item.name.strip().lower()
                for other in repo.list(item.project_id, item.kind))
    if taken:
        raise InvalidValue(f'Ya existe un {label} llamado «{item.name}» en este proyecto')
