"""Use cases of a component (CR-6): register it, say what it exposes, classify it, link its environments, keep its
catalog (operations, views, the imported contract) and move it to another project. Which environments exist, and
whether tests use the component, belongs to other modules: whoever calls checks them first."""
from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Callable

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain import component as rules
from ..domain.item import TestItem, TestItemKind
from .items import TestItemRepository, create as _create


def _component(repo: TestItemRepository, item_id: str, project_id: str | None = None) -> TestItem:
    found = repo.get(item_id)
    if found is None or found.kind is not TestItemKind.COMPONENT or (project_id and found.project_id != project_id):
        raise NotFound('Componente inexistente', test_item_id=item_id)
    return found


def _modules(repo: TestItemRepository, project_id: str, module_ids) -> list[str]:
    ids = list(dict.fromkeys(module_ids or []))
    known = {m.id for m in repo.list(project_id, TestItemKind.SYSTEM)}
    if any(module_id not in known for module_id in ids):
        raise InvalidValue('Un módulo no existe o no pertenece al proyecto')
    return ids


def _save(repo: TestItemRepository, current: TestItem, *, by: str, at: dt.datetime, **changes) -> TestItem:
    found = dataclasses.replace(current, **changes, updated_by=by, updated_at=at, revision=current.revision + 1)
    repo.update(found)
    return found


def register(repo: TestItemRepository, *, project_id: str, name: str, backend: bool, frontend: bool,
             environment_ids, module_ids, by: str, at: dt.datetime) -> TestItem:
    """A component with no contract yet: name, what it exposes, where it runs and its modules. A contract, if it
    has one, is imported later on the component itself."""
    backend, frontend = rules.checked_exposes(backend, frontend)
    definition = {'is_backend': backend, 'is_frontend': frontend, 'operations': [], 'servers': [], 'version': '',
                  'manual': True, 'environment_ids': list(dict.fromkeys(environment_ids or [])),
                  'module_group_ids': _modules(repo, project_id, module_ids), 'status': 'development'}
    return _create(repo, project_id=project_id, kind=TestItemKind.COMPONENT, name=(name or '').strip(), by=by, at=at,
                   definition=definition)


def identify(repo: TestItemRepository, item_id: str, *, project_id: str, name: str, backend: bool, frontend: bool,
             by: str, at: dt.datetime) -> TestItem:
    """Its name and what it exposes are the person's own judgment, for any component (imported or not): never
    its operations, version or servers."""
    current = _component(repo, item_id, project_id)
    backend, frontend = rules.checked_exposes(backend, frontend)
    definition = {k: v for k, v in current.definition.items() if k != 'type'}
    return _save(repo, current, by=by, at=at, name=(name or '').strip(),
                 definition={**definition, 'is_backend': backend, 'is_frontend': frontend})


def classify(repo: TestItemRepository, item_id: str, *, project_id: str, module_ids, status: str | None,
             by: str, at: dt.datetime) -> TestItem:
    """The modules it belongs to (it may be in more than one) and the stage of its life cycle."""
    current = _component(repo, item_id, project_id)
    if status is not None and status not in rules.STATUS_LABELS:
        raise InvalidValue('Estado de componente inválido')
    definition = {**current.definition, 'module_group_ids': _modules(repo, project_id, module_ids)}
    if status is not None:
        definition['status'] = status
    return _save(repo, current, by=by, at=at, definition=definition)


def link_environments(repo: TestItemRepository, item_id: str, *, project_id: str, environment_ids,
                      by: str, at: dt.datetime) -> TestItem:
    """Where it runs: usually one environment per stage (dev, QA, staging, production). The ids are checked by
    whoever calls (environments are another module)."""
    current = _component(repo, item_id, project_id)
    return _save(repo, current, by=by, at=at,
                 definition={**current.definition, 'environment_ids': list(dict.fromkeys(environment_ids or []))})


def change_catalog(repo: TestItemRepository, item_id: str, change: Callable[[dict], dict], *, project_id: str,
                   by: str, at: dt.datetime) -> TestItem:
    """Its catalog changed by one of the domain's rules (an operation, a view, a contract)."""
    current = _component(repo, item_id, project_id)
    return _save(repo, current, by=by, at=at, definition=change(dict(current.definition)))


def move(repo: TestItemRepository, item_id: str, *, project_id: str, to_project_id: str,
         by: str, at: dt.datetime) -> tuple[TestItem, dict]:
    """To another project (it was created under the wrong one). Its environments and modules belong to the
    project it leaves, so they are unlinked, never carried; (moved, {environments, modules} unlinked)."""
    current = _component(repo, item_id, project_id)
    if to_project_id == current.project_id:
        raise InvalidValue('El componente ya pertenece a ese proyecto')
    cleared = {'environments': len(current.definition.get('environment_ids') or []),
               'modules': len(rules.component_module_group_ids(current.definition))}
    definition = {**current.definition, 'environment_ids': [], 'module_group_ids': []}
    definition.pop('module_group_id', None)
    definition.pop('environment_id', None)
    return _save(repo, current, by=by, at=at, project_id=to_project_id, definition=definition), cleared
