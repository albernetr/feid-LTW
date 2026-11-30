"""Suite use cases (E6.3c-1). Whether each member exists is checked by the capability (materialization owns
workflows and implementations); here only the suite's own invariants."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel import stored
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.suite import MemberType, SuitePolicy, TestSuite, clean_members, clean_suite_title


def _fields(values: dict) -> dict:
    fields = {}
    if 'title' in values:
        fields['title'] = clean_suite_title(values['title'])
    if 'members' in values:
        fields['members'] = clean_members(values['members'])
    if 'environment_id' in values:
        fields['environment_id'] = values['environment_id'] or None
    if 'on_failure' in values:
        try:
            fields['on_failure'] = SuitePolicy(str(values['on_failure'] or 'CONTINUE').upper())
        except ValueError:
            raise InvalidValue('Política de fallo inválida')
    if 'attributes' in values:
        if not isinstance(values['attributes'] or {}, dict):
            raise InvalidValue('attributes: se esperaba un objeto')
        fields['attributes'] = dict(values['attributes'] or {})
    return fields


def _check(suite: TestSuite) -> None:
    if not suite.environment_id and any(m.member_type is MemberType.IMPLEMENTATION for m in suite.members):
        raise InvalidValue('Elige un ambiente: lo necesitan los casos sueltos del grupo')


def create(repository, *, project_id: str, by: str, at: dt.datetime, id: str | None = None, version: int = 1,
           **values) -> TestSuite:
    if 'title' not in values or 'members' not in values:
        raise InvalidValue('Una suite necesita nombre y miembros')
    suite_id = id or str(uuid.uuid4())
    if repository.get(suite_id) is not None:
        raise InvalidValue('Ya existe una suite con ese id')
    suite = TestSuite(id=suite_id, project_id=project_id, version=version, created_by=by, created_at=at, updated_by=by,
                      updated_at=at, **{'title': '', **_fields(values)})
    _check(suite)
    repository.add(suite)
    return suite


def get(repository, suite_id: str) -> TestSuite:
    found = repository.get(suite_id)
    if found is None:
        raise NotFound('Suite inexistente', suite_id=suite_id)
    return found


def update(repository, suite_id: str, *, by: str, at: dt.datetime, **values) -> tuple[TestSuite, TestSuite]:
    before = get(repository, suite_id)
    after = before.changed(by=by, at=at, **_fields(values))
    _check(after)
    if after is not before:
        repository.update(after)
    return before, after


def delete(repository, suite_id: str) -> TestSuite:
    found = get(repository, suite_id)
    repository.delete(found.id)
    return found


def delete_for_project(repository, project_id: str) -> list[TestSuite]:
    found = repository.list(project_id)
    for suite in found:
        repository.delete(suite.id)
    return found


def put(repository, suite: TestSuite) -> TestSuite:
    """What comes from another installation (a package): added, or replacing the one with its id."""
    members = [{'member_type': m.member_type.value, 'member_id': m.member_id}
               for m in sorted(suite.members, key=lambda m: m.position)]
    suite = dataclasses.replace(suite, **_fields({'title': suite.title, 'members': members}))
    _check(suite)
    stored.put(repository, suite)
    return suite


def migrate(repository, suite: TestSuite) -> str:
    current = repository.get(suite.id)
    if current is None:
        repository.add(suite)
        return 'new'
    if current.snapshot() == suite.snapshot():
        return 'unchanged'
    repository.update(dataclasses.replace(suite, version=current.version))
    return 'updated'
