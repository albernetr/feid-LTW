"""Reading a package into this installation (CR-23): each record is checked by its module and kept with the id it has,
or with a new one for a copy. Everything happens in the transaction of the capability that asks for it, so it is done
completely or not at all —and what it would do is known by doing it in a transaction that is rolled back."""
from __future__ import annotations

import base64
import dataclasses
import datetime as dt
import re
import uuid
from collections import Counter
from typing import Any, Callable

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.test_items import api as test_items
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus
from feid_quality.shared_kernel.errors import ApprovalRequired, DomainError, InvalidValue

from ..context import CapabilityContext
from .materialization import link_specification
from .portable_contents import AS_SENT, KINDS, Kind, PortableAttachment, TrackerConnection, adapter
from .representation import DOCUMENT, SCHEMA
from .requirements import link_depends_on
from .test_design import Verifies, link_verifies
from .workflows import link_workflow_specification

MERGE, REPLACE, COPY = 'merge', 'replace', 'copy'
NEW, REPLACED, KEPT, SKIPPED = 'new', 'replaced', 'kept', 'skipped'
_PARENT = {'requirements': 'parent_id', 'test_items': 'parent_id', 'runs': 'parent_run_id'}
_T = ArtifactType


def _moved(value, ids: dict[str, str]):
    """The same data, with every id that changes in its new value."""
    if isinstance(value, str):
        return ids.get(value, value)
    if isinstance(value, list):
        return [_moved(v, ids) for v in value]
    if isinstance(value, dict):
        return {k: _files_moved(v, ids) if k in AS_SENT else _moved(v, ids) for k, v in value.items()}
    return value


def _files_moved(value, ids: dict[str, str]):
    """What a request sends stays as it was, except the files it refers to (a multipart part's attachment_id)."""
    if isinstance(value, list):
        return [_files_moved(v, ids) for v in value]
    if isinstance(value, dict):
        return {k: ids.get(v, v) if k == 'attachment_id' and isinstance(v, str) else _files_moved(v, ids)
                for k, v in value.items()}
    return value


def _aware(moment: dt.datetime) -> dt.datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=dt.timezone.utc)


def _parents_first(records: list[dict], field: str | None) -> list[dict]:
    if not field:
        return records
    pending, placed, ordered = {r['id']: r for r in records}, set(), []
    while pending:
        ready = [i for i, r in pending.items() if r.get(field) not in pending] or list(pending)   # a cycle: as it comes
        for i in ready:
            placed.add(i)
            ordered.append(pending.pop(i))
    return ordered


class PackageImport:
    def __init__(self, ctx: CapabilityContext, manifest: dict, records: dict[str, list[dict]], strategy: str) -> None:
        self.ctx, self.connection, self.strategy = ctx, ctx.connection, strategy
        self.selection = manifest.get('scope') == 'selection'
        self.records = records
        self.at = utc_now()
        self.ids: dict[str, str] = {}                              # of the package -> here, when they differ
        self.projects: dict[str, projects.Project] = {}
        self.counts: dict[str, Counter] = {k.id: Counter() for k in KINDS}
        self.warnings: list[str] = []
        self.versions: list[tuple[str, str, int, dict]] = []       # what the capability records when it writes
        self._after: list[Callable[[], None]] = []
        self._schema_keys: dict[tuple, str] = {}                   # (project, key) -> key here
        self._schema_versions: dict[tuple, tuple[str, int]] = {}   # (project, key, version) -> (key, version) here
        self._other_fields: set[tuple[str, int]] = set()           # schemas that are not here what they were there
        self._spec_versions: dict[str, tuple[int, int]] = {}       # specification -> (version in the package, here)
        self._codes: dict[tuple, dict[str, str]] = {}

    # ------------------------------------------------------------------ the run

    def run(self) -> 'PackageImport':
        if not self.records.get('projects') and not self.records.get('schemas') and not self.records.get('documents'):
            raise InvalidValue('El paquete está vacío')
        if self.strategy == COPY:
            self._new_ids()
        for kind in KINDS:
            found = self.records.get(kind.id, [])
            if kind.id == 'test_items':                            # a component names its modules
                found = sorted(found, key=lambda r: r.get('kind') != test_items.TestItemKind.SYSTEM.value)
            for record in _parents_first(found, _PARENT.get(kind.id)):
                self._take(kind, record)
            for step in self._after:
                step()
            self._after = []
        return self

    def _new_ids(self) -> None:
        for kind in KINDS:
            for record in self.records.get(kind.id, []):
                if kind.id in ('schemas', 'documents') and record.get('project_id') is None:
                    continue                                       # the global library is shared, never copied
                self.ids.setdefault(record['id'], str(uuid.uuid4()))
                for item in (i for name in kind.nested for i in record.get(name) or () if isinstance(i, dict)):
                    if isinstance(item.get('id'), str):
                        self.ids.setdefault(item['id'], str(uuid.uuid4()))
        for record in self.records.get('implementations', []):     # a specification's own has the id it gives it
            specification_id = record.get('specification_id')
            if isinstance(specification_id, str) and specification_id in self.ids \
                    and record['id'] == materialization.implementation_id_for(specification_id):
                self.ids[record['id']] = materialization.implementation_id_for(self.ids[specification_id])

    def _take(self, kind: Kind, record: dict) -> None:
        raw = _moved(record, self.ids)
        name = self._name(raw)
        try:
            entity = self._parsed(kind.entity, raw)
            if kind.id != 'projects':
                self._check_project(kind, entity)
            outcome = getattr(self, f'_{kind.id}')(entity, raw)
        except IntegrityError as exc:
            raise InvalidValue(f'{kind.label} · «{name}»: choca con algo que ya existe en esta instalación (el mismo '
                               'nombre o identificador). Impórtalo como copia nueva') from exc
        except DomainError as exc:
            raise type(exc)(f'{kind.label} · «{name}»: {exc.message}', **exc.details) from exc
        self.counts[kind.id][outcome] += 1
        if outcome == NEW and raw.get('left_out'):
            names = ', '.join(str(n)[:80] for n in raw['left_out'])
            self._warn(f'«{name}» llega sin {names}: era un valor fijo y un paquete no lleva credenciales. Ponlo aquí, '
                       'mejor como {{secret:NOMBRE}}')

    def _name(self, raw: dict) -> str:
        """How a person knows it; a specification's own implementation goes by the specification."""
        name = raw.get('title') or raw.get('name') or raw.get('target') or raw.get('filename')
        if not name and isinstance(raw.get('specification_id'), str):
            found = test_design.get_specification(self.connection, raw['specification_id'])
            name = found.title if found else None
        return str(name or raw['id'][:8])[:120]

    def _parsed(self, entity: type, raw) -> Any:
        try:
            return adapter(entity).validate_python(raw)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise InvalidValue('registro inválido: ' + '.'.join(str(p) for p in first['loc']) + f' ({first["msg"]})') from exc

    def _check_project(self, kind: Kind, entity) -> None:
        if entity.project_id is None and kind.id in ('schemas', 'documents'):
            return
        if entity.project_id not in self.projects:
            raise InvalidValue('su proyecto no viene en el paquete')

    def _warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)

    # ------------------------------------------------------------------ what is already here

    def _here(self, found, entity, by_name=None):
        """(what is already here, the entity with its id): the one with its id or, where a name is the identity inside
        a project, the one with its name."""
        if found is not None and found.project_id != entity.project_id:
            raise InvalidValue('ya existe en otro proyecto de esta instalación: impórtalo como copia nueva')
        if found is None and by_name is not None and (found := by_name()) is not None:
            self.ids[entity.id] = found.id
            entity = dataclasses.replace(entity, id=found.id)
        return found, entity

    def _stamp(self, entity, current) -> dict:
        """Who brings it is its author here; when it was made there still orders it."""
        if current is not None:
            return {'created_by': current.created_by, 'created_at': current.created_at, 'updated_by': self.ctx.actor.id,
                    'updated_at': self.at}
        return {'created_by': self.ctx.actor.id, 'created_at': _aware(entity.created_at), 'updated_by': self.ctx.actor.id,
                'updated_at': _aware(entity.updated_at)}

    def _record(self, entity, current, put: Callable, same: Callable = lambda a, b: False) -> str:
        """An entity that keeps no versions."""
        if current is not None and self.strategy != REPLACE:
            return KEPT
        counted = {'revision': current.revision if current else 1} if hasattr(entity, 'revision') else {}
        entity = dataclasses.replace(entity, **self._stamp(entity, current), **counted)
        if current is not None:
            if dataclasses.replace(entity, updated_by=current.updated_by, updated_at=current.updated_at) == current \
                    and same(entity, current):
                return KEPT
            if counted:
                entity = dataclasses.replace(entity, revision=current.revision + 1)
        put(entity)
        return NEW if current is None else REPLACED

    def _artifact(self, kind: ArtifactType, entity, current, put: Callable,
                  content: Callable = lambda e: e.snapshot()) -> tuple[str, Any]:
        """(outcome, as it stays) of an entity that keeps its versions: its history goes on, never restarts."""
        if current is not None:
            entity = dataclasses.replace(entity, **self._stamp(entity, current), version=current.version)
            if self.strategy != REPLACE or content(entity) == content(current):
                return KEPT, current
            if getattr(current, 'lifecycle_status', None) is LifecycleStatus.APPROVED and not self.ctx.may_change_approved:
                raise ApprovalRequired('está aprobado: el cambio necesita aprobación')
            entity = dataclasses.replace(entity, version=max(current.version, entity.version) + 1)
        else:
            history = traceability.artifact_history(self.connection, kind.value, entity.id)
            entity = dataclasses.replace(entity, **self._stamp(entity, None),
                                         version=max(1, entity.version, history[-1].version + 1 if history else 1))
        approved = LifecycleStatus.APPROVED
        if getattr(entity, 'lifecycle_status', None) is approved and not self.ctx.actor.is_human                 and getattr(current, 'lifecycle_status', None) is not approved:       # approving is a person's
            entity = dataclasses.replace(entity, lifecycle_status=LifecycleStatus.IN_REVIEW)
        entity = put(self.connection, entity)
        self.versions.append((kind.value, entity.id, entity.version, entity.snapshot()))
        return (NEW if current is None else REPLACED), entity

    def _in_project(self, found, project_id: str):
        return found if found is not None and found.project_id == project_id else None

    def _environment_id(self, environment_id: str | None, project_id: str) -> str | None:
        found = environment_id and execution.get_environment(self.connection, environment_id)
        return environment_id if found and found.project_id == project_id else None

    def _feature_id(self, feature_id: str | None, project_id: str) -> str | None:
        found = feature_id and projects.get_feature(self.connection, feature_id)
        return feature_id if found and found.project_id == project_id else None

    def _references(self, attributes: dict, project_id: str) -> dict:
        """The ones an artifact's attributes keep, without those that lead nowhere."""
        kept = dict(attributes)
        if kept.get('feature_id') and not self._feature_id(kept['feature_id'], project_id):
            del kept['feature_id']
        if kept.get('module_id') and not self._in_project(test_items.get_item(self.connection, kept['module_id']), project_id):
            del kept['module_id']
        return kept

    # ------------------------------------------------------------------ the project and its formats

    def _projects(self, e: projects.Project, raw: dict) -> str:
        current = projects.get_project(self.connection, e.id)
        wanted = e.name
        if current is not None:
            e = dataclasses.replace(e, lifecycle_status=current.lifecycle_status)
            if self.selection:                     # some flows of it say nothing about the project itself
                e = dataclasses.replace(current)
        outcome, stays = self._artifact(_T.PROJECT, e, current, projects.put_project)
        self.projects[e.id] = stays
        if outcome != KEPT and stays.name != wanted.strip():
            self._warn(f'ya hay otro proyecto «{wanted}»: este queda como «{stays.name}»')
        if current is None or not self.selection:
            self._counters(e.id, raw.get('codes') or [])
        return outcome

    def _counters(self, project_id: str, counters: list) -> None:
        """The next codes start after every code the package brings."""
        numbered = {_T.REQUIREMENT: [], _T.ACCEPTANCE_CRITERION: [], _T.TEST_SPECIFICATION: []}
        for record in self.records.get('requirements', []):
            if self.ids.get(record.get('project_id'), record.get('project_id')) == project_id:
                numbered[_T.REQUIREMENT].append(record.get('code'))
                numbered[_T.ACCEPTANCE_CRITERION] += [c.get('code') for c in record.get('criteria') or [] if isinstance(c, dict)]
        for record in self.records.get('specifications', []):
            if self.ids.get(record.get('project_id'), record.get('project_id')) == project_id:
                numbered[_T.TEST_SPECIFICATION].append(record.get('code'))
        for raw in counters:
            counter = self._parsed(projects.CodeCounter, {**raw, 'project_id': project_id} if isinstance(raw, dict) else raw)
            pattern = re.compile(re.escape(counter.prefix) + r'-(\d{1,9})')
            used = [int(m.group(1)) for c in numbered.get(counter.artifact_type, []) if (m := pattern.fullmatch(str(c or '')))]
            projects.put_code_counter(self.connection, dataclasses.replace(
                counter, next_value=max([counter.next_value, *(n + 1 for n in used)])))

    def _code(self, kind: ArtifactType, project_id: str, owner_id: str, code: str | None) -> str | None:
        """Its code, unless someone else here has it or the project numbers what came without one."""
        taken = self._codes.get((kind, project_id))
        if taken is None:
            listed = {_T.REQUIREMENT: lambda: requirements.list_requirements(self.connection, project_id),
                      _T.ACCEPTANCE_CRITERION: lambda: [c for r in requirements.list_requirements(self.connection, project_id)
                                                        for c in r.criteria],
                      _T.TEST_SPECIFICATION: lambda: test_design.list_specifications(self.connection, project_id)}
            taken = self._codes[(kind, project_id)] = {x.code: x.id for x in listed[kind]() if x.code}
        if code is None or taken.get(code, owner_id) != owner_id:
            fresh = projects.next_codes(self.connection, project_id, kind)
            if code and fresh:
                self._warn(f'el código {code} ya lo tiene otro: ahora es {fresh[0]}')
            elif code:
                self._warn(f'el código {code} ya lo tiene otro: queda sin código')
            code = fresh[0] if fresh else None
        if code:
            taken[code] = owner_id
        return code

    def _schemas(self, e: representation.FieldSchema, raw: dict) -> str:
        if e.is_builtin:
            raise InvalidValue('un esquema incorporado no viaja en un paquete')
        wanted = (e.project_id, e.key, e.version)
        e = dataclasses.replace(e, key=self._schema_keys.get(wanted[:2], e.key))
        own = [s for s in representation.schema_versions(self.connection, e.project_id, e.key)
               if s.project_id == e.project_id and not s.is_builtin]
        here = next((s for s in own if s.version == e.version), None)
        if here is None:
            before = traceability.artifact_history(self.connection, SCHEMA, e.id)     # it was here and was deleted
            stays = representation.put_schema(self.connection, dataclasses.replace(
                e, id=str(uuid.uuid4()) if before else e.id, **self._stamp(e, None)))
            self.versions.append((SCHEMA, stays.id, stays.version, stays.content()))
            outcome = NEW
        elif here.content() == e.content():
            stays, outcome = here, KEPT
        elif self.strategy == REPLACE and here.version == max(s.version for s in own):
            stays = representation.update_schema(
                self.connection, lambda schema: True, project_id=e.project_id, key=e.key, by=self.ctx.actor.id, at=self.at,
                name=e.name, description=e.description, fields=[f.to_dict() for f in e.fields],
                capture_layout=e.capture_layout).schema
            self.versions.append((SCHEMA, stays.id, stays.version, stays.content()))
            outcome = REPLACED
        else:
            stays, outcome = here, KEPT
            self._other_fields.add((here.key, here.version))
            self._warn(f'el esquema «{e.name}» ya existe con otros campos: se usa el de aquí')
        self._schema_keys[wanted[:2]] = stays.key
        self._schema_versions[wanted] = (stays.key, stays.version)
        return outcome

    def _captured(self, entity):
        """The entity with the schema it was captured with here, and its fields as that schema wants them."""
        here = None
        for scope in (entity.project_id, None):
            here = here or self._schema_versions.get((scope, entity.schema_ref, entity.schema_version))
        key, version = here or (entity.schema_ref, entity.schema_version)
        schema = representation.resolve_schema(self.connection, entity.project_id, key, version)
        try:
            attributes = schema.clean(entity.attributes)
        except InvalidValue as exc:
            if (key, version) not in self._other_fields:
                raise
            raise InvalidValue(f'{exc.message}. El esquema «{schema.name}» de aquí tiene otros campos: reemplázalo o '
                               'impórtalo como copia nueva') from exc
        return dataclasses.replace(entity, schema_ref=schema.key, schema_version=schema.version, attributes=attributes)

    def _documents(self, e: representation.DocumentTemplate, raw: dict) -> str:
        if e.is_builtin:
            raise InvalidValue('un documento incorporado no viaja en un paquete')
        e = dataclasses.replace(e, schema_refs=tuple(
            self._schema_keys.get((e.project_id, k)) or self._schema_keys.get((None, k)) or k for k in e.schema_refs))
        here = next((d for d in representation.list_documents(self.connection, e.project_id)
                     if d.key == e.key and d.project_id == e.project_id and not d.is_builtin), None)
        if here is None:
            history = traceability.artifact_history(self.connection, DOCUMENT, e.id)
            stays = representation.put_document(self.connection, dataclasses.replace(
                e, **self._stamp(e, None), version=max(1, e.version, history[-1].version + 1 if history else 1)))
            outcome = NEW
        elif self.strategy != REPLACE or here.content() == e.content():
            return KEPT
        else:
            _, stays = representation.update_document(
                self.connection, project_id=e.project_id, key=e.key, by=self.ctx.actor.id, at=self.at, name=e.name,
                description=e.description, target=e.target, header=e.header, body=e.body, footer=e.footer,
                schema_refs=e.schema_refs)
            outcome = REPLACED
        self.versions.append((DOCUMENT, stays.id, stays.version, stays.content()))
        return outcome

    # ------------------------------------------------------------------ its configuration

    def _environments(self, e: execution.Environment, raw: dict) -> str:
        current, e = self._here(execution.get_environment(self.connection, e.id), e)
        if current is not None:                    # what a package never carries stays as it is here
            e = dataclasses.replace(e, variables=_with_own_secrets(e.variables, current.variables), attributes={
                **e.attributes, **{k: v for k, v in current.attributes.items() if k in ('secrets', 'ui_session_saved_at')}})
        return self._record(e, current, lambda x: execution.put_environment(self.connection, x), lambda a, b: True)

    def _test_items(self, e: test_items.TestItem, raw: dict) -> str:
        kind = test_items.TestItemKind
        named = None
        if e.kind is kind.SYSTEM:
            named = lambda: next((m for m in test_items.list_items(self.connection, e.project_id, kind.SYSTEM)  # noqa: E731
                                  if m.name.strip().lower() == e.name.strip().lower()), None)
        current, e = self._here(test_items.get_item(self.connection, e.id), e, named)
        definition = dict(e.definition)
        for key, exists in (('environment_ids', self._environment_id), ('module_group_ids', self._module_id)):
            if isinstance(definition.get(key), list):
                definition[key] = [i for i in definition[key] if exists(i, e.project_id)]
        if current is not None and 'source_spec' in current.definition:
            definition.setdefault('source_spec', current.definition['source_spec'])
        parent = e.parent_id and self._in_project(test_items.get_item(self.connection, e.parent_id), e.project_id)
        e = dataclasses.replace(e, definition=definition, parent_id=e.parent_id if parent else None)
        return self._record(e, current, lambda x: test_items.put_item(self.connection, x), lambda a, b: True)

    def _module_id(self, module_id: str, project_id: str) -> bool:
        return self._in_project(test_items.get_item(self.connection, module_id), project_id) is not None

    def _features(self, e: projects.Feature, raw: dict) -> str:
        current, e = self._here(projects.get_feature(self.connection, e.id), e,
                                lambda: projects.find_feature(self.connection, e.project_id, e.name))
        return self._record(e, current, lambda x: projects.put_feature(self.connection, x), lambda a, b: True)

    def _sequences(self, e: projects.Sequence, raw: dict) -> str:
        current, e = self._here(projects.get_sequence(self.connection, e.id), e,
                                lambda: projects.find_sequence(self.connection, e.project_id, e.name))
        if current is not None:                    # it never goes back: no value is given twice
            e = dataclasses.replace(e, next_value=max(e.next_value, current.next_value))
        return self._record(e, current, lambda x: projects.put_sequence(self.connection, x), lambda a, b: True)

    def _datasets(self, e: execution.Dataset, raw: dict) -> str:
        rows = [self._parsed(execution.DatasetRow, r) for r in raw.get('rows') or []]
        current, e = self._here(execution.get_dataset(self.connection, e.id), e,
                                lambda: execution.find_dataset(self.connection, e.project_id, e.name))
        e = dataclasses.replace(e, row_count=len(rows))
        return self._record(e, current, lambda x: execution.put_dataset(self.connection, x, rows),
                            lambda a, b: [r.values for r in rows] == [r.values for r in execution.dataset_rows(
                                self.connection, a.id)])

    # ------------------------------------------------------------------ what is specified

    def _requirements(self, e: requirements.Requirement, raw: dict) -> str:
        current, e = self._here(requirements.get_requirement(self.connection, e.id), e)
        if current is not None and self.strategy != REPLACE:
            return KEPT
        parent = e.parent_id and self._in_project(requirements.get_requirement(self.connection, e.parent_id), e.project_id)
        mine = {c.id: c.code for c in current.criteria} if current else {}
        criteria = tuple(dataclasses.replace(
            c, position=n, code=mine.get(c.id) or self._code(_T.ACCEPTANCE_CRITERION, e.project_id, c.id, c.code))
            for n, c in enumerate(sorted(e.criteria, key=lambda c: c.position)))
        e = dataclasses.replace(
            self._captured(e), parent_id=e.parent_id if parent else None, criteria=criteria,
            feature_id=self._feature_id(e.feature_id, e.project_id),
            code=(current.code if current else None) or self._code(_T.REQUIREMENT, e.project_id, e.id, e.code))
        outcome, stays = self._artifact(_T.REQUIREMENT, e, current, requirements.put_requirement)
        if outcome != KEPT:
            depends = [i for i in raw.get('depends_on') or [] if isinstance(i, str)]
            self._after.append(lambda: link_depends_on(self.ctx, stays, depends))   # once they are all here
        return outcome

    def _specifications(self, e: test_design.TestSpecification, raw: dict) -> str:
        current, e = self._here(test_design.get_specification(self.connection, e.id), e)
        came = e.version
        if current is not None and self.strategy != REPLACE:
            self._spec_versions[e.id] = (came, current.version)
            return KEPT
        e = dataclasses.replace(
            self._captured(e), feature_id=self._feature_id(e.feature_id, e.project_id),
            steps=tuple(dataclasses.replace(s, position=n) for n, s in enumerate(sorted(e.steps, key=lambda s: s.position))),
            code=(current.code if current else None) or self._code(_T.TEST_SPECIFICATION, e.project_id, e.id, e.code))
        outcome, stays = self._artifact(_T.TEST_SPECIFICATION, e, current, test_design.put_specification)
        self._spec_versions[e.id] = (came, stays.version)
        if outcome != KEPT:
            criteria = [i for i in raw.get('criterion_ids') or [] if isinstance(i, str)]
            link_verifies(self.ctx, stays, Verifies(requirement_id=raw.get('requirement_id'), criterion_ids=criteria))
        return outcome

    # ------------------------------------------------------------------ how it is carried out

    def _implemented(self, entity):
        """(its specification here or None, the version of it that it implements here): the current one when it was
        current there, an earlier one when it was already behind."""
        found = entity.specification_id and self._in_project(
            test_design.get_specification(self.connection, entity.specification_id), entity.project_id)
        if not found:
            return None, None
        came, here = self._spec_versions.get(found.id, (found.version, found.version))
        implements = entity.specification_version or came
        return found, here if implements >= came else min(implements, max(1, here - 1))

    def _implementations(self, e: materialization.TestImplementation, raw: dict) -> str:
        current, e = self._here(materialization.get_implementation(self.connection, e.id), e)
        own = materialization.is_own(e)
        specification, version = self._implemented(e)
        if own and specification is None:
            self._warn('un caso ejecutable era de un caso de prueba que no viene: se omite')
            return SKIPPED
        known = {s.id for s in specification.steps} if specification else set()
        before = {s.id: s for s in current.steps} if current else {}
        e = dataclasses.replace(
            e, specification_id=specification.id if specification else None, specification_version=version,
            environment_id=self._environment_id(e.environment_id, e.project_id),
            attributes={**self._references(e.attributes, e.project_id),
                        **({'chat_session': current.attributes['chat_session']}
                           if current and 'chat_session' in current.attributes else {})},
            steps=tuple(dataclasses.replace(s, test_step_id=s.test_step_id if s.test_step_id in known else None,
                                            technical=_with_own(s.technical, before[s.id].technical)
                                            if s.id in before else s.technical) for s in e.steps))
        outcome, stays = self._artifact(_T.TEST_IMPLEMENTATION, e, current, materialization.put_implementation,
                                        lambda x: x.content())
        if outcome != KEPT:
            link_specification(self.ctx, stays)
        return outcome

    def _workflows(self, e: materialization.TestWorkflow, raw: dict) -> str:
        current, e = self._here(materialization.get_workflow(self.connection, e.id), e)
        steps = tuple(dataclasses.replace(s, environment_id=self._environment_id(s.environment_id, e.project_id))
                      for s in e.steps if self._in_project(materialization.get_implementation(
                          self.connection, s.implementation_id), e.project_id))
        if len(steps) < len(e.steps):
            self._warn(f'flujo «{e.title}»: {len(e.steps) - len(steps)} paso(s) ejecutan un caso que no existe y se quitan')
        draws = tuple(d for d in e.draws if self._in_project(execution.get_dataset(self.connection, d.dataset_id), e.project_id))
        if len(draws) < len(e.draws):
            self._warn(f'flujo «{e.title}»: un sorteo usa un conjunto de datos que no existe y se quita')
        specification, version = self._implemented(e)
        changed = dataclasses.replace(
            e, steps=steps, draws=draws, environment_id=self._environment_id(e.environment_id, e.project_id),
            specification_id=specification.id if specification else None, specification_version=version,
            variables=_with_own_secrets(e.variables, current.variables) if current else e.variables,
            attributes=self._references(e.attributes, e.project_id))
        try:
            outcome, stays = self._artifact(_T.TEST_WORKFLOW, changed, current, materialization.put_workflow)
        except InvalidValue as exc:
            if len(steps) == len(e.steps):
                raise
            self._warn(f'flujo «{e.title}»: se omite, sin esos pasos no se sostiene ({exc.message})')
            return SKIPPED
        if outcome != KEPT:
            link_workflow_specification(self.ctx, stays)
        return outcome

    def _suites(self, e: test_design.TestSuite, raw: dict) -> str:
        current, e = self._here(test_design.get_suite(self.connection, e.id), e)
        get = {test_design.MemberType.WORKFLOW: materialization.get_workflow,
               test_design.MemberType.IMPLEMENTATION: materialization.get_implementation}
        members = tuple(m for m in e.members
                        if self._in_project(get[m.member_type](self.connection, m.member_id), e.project_id))
        if len(members) < len(e.members):
            self._warn(f'suite «{e.title}»: {len(e.members) - len(members)} miembro(s) no existen y se quitan')
        e = dataclasses.replace(e, members=members, environment_id=self._environment_id(e.environment_id, e.project_id),
                                attributes=self._references(e.attributes, e.project_id))
        try:
            return self._artifact(_T.TEST_SUITE, e, current, test_design.put_suite)[0]
        except InvalidValue as exc:
            self._warn(f'suite «{e.title}»: se omite ({exc.message})')
            return SKIPPED

    def _schedules(self, e: execution.Schedule, raw: dict) -> str:
        current, e = self._here(execution.get_schedule(self.connection, e.id), e)
        workflow = self._in_project(materialization.get_workflow(self.connection, e.workflow_id), e.project_id)
        if workflow is None:
            self._warn('una programación es de un flujo que no existe: se omite')
            return SKIPPED
        kept = {k: getattr(current, k) if current else None for k in ('last_trigger_at', 'last_missed_at', 'next_run_at')}
        e = dataclasses.replace(e, enabled=bool(current and current.enabled), last_outcome=current.last_outcome if current else '',
                                **kept)
        if e.enabled and e.describe() != current.describe():      # the rule changed: so does its next time
            e = dataclasses.replace(e, next_run_at=e.due_after(self.at))
        outcome = self._record(e, current, lambda x: execution.put_schedule(self.connection, x), lambda a, b: True)
        if outcome == NEW:
            self._warn(f'la programación de «{workflow.title}» queda desactivada')
        return outcome

    # ------------------------------------------------------------------ with whom it connects, and what it shares

    def _attachments(self, e: PortableAttachment, raw: dict) -> str:
        """A file never changes: the one already here stays."""
        if materialization.get_attachment(self.connection, e.id) is not None:
            return KEPT
        try:
            content = base64.b64decode(e.content_base64, validate=True)
        except ValueError as exc:
            raise InvalidValue('su contenido no es base64 válido') from exc
        materialization.add_attachment(self.connection, materialization.Attachment(
            id=e.id, project_id=e.project_id, filename=e.filename, content_type=e.content_type, size=len(content),
            content=content, created_by=self.ctx.actor.id, created_at=_aware(dt.datetime.fromisoformat(e.created_at))))
        return NEW

    def _connections(self, e: TrackerConnection, raw: dict) -> str:
        found = governance.connection(self.connection, e.id)
        if found is not None and found[1].project_id != e.project_id:
            raise InvalidValue('ya existe en otro proyecto de esta instalación: impórtalo como copia nueva')
        trackers = [c for c, _ in governance.connectors(self.connection, governance.ConnectorKind.ISSUE_TRACKER)]
        connector = next((c for c in trackers if (c.provider, c.settings, c.secret_ref, c.endpoint or '') == (
            e.provider, e.settings, e.secret_ref, e.endpoint or '')), None)
        mine = governance.connections(self.connection, e.project_id)
        if connector is not None and found is None:
            found = next(((c, p) for c, p in mine if c.id == connector.id and p.target.casefold() == e.target.casefold()), None)
        if found is not None and self.strategy != REPLACE:
            return KEPT
        if connector is None:
            connector = self._tracker(e, {c.name.casefold() for c in trackers})
        receives = e.receives_defects and (found is not None or not any(p.defect_destination for _, p in mine))
        wanted = (connector.id, e.target, e.work_item_type, receives, e.allow_evidence)
        if found is not None and wanted == (
                found[0].id, found[1].target, found[1].work_item_type, found[1].defect_destination,
                governance.EVIDENCE in found[1].data_policy.allowed_data):
            return KEPT
        governance.save_connection(self.connection, project_id=e.project_id, connector_id=connector.id, target=e.target,
                                   work_item_type=e.work_item_type, receives_defects=receives,
                                   allow_evidence=e.allow_evidence, connection_id=found[1].id if found else e.id,
                                   by=self.ctx.actor.id, at=self.at)
        return NEW if found is None else REPLACED

    def _tracker(self, e: TrackerConnection, taken: set[str]) -> governance.Connector:
        """A tracker the installation does not have: a package never authorizes an external service."""
        name, n = e.connector, 1
        while name.casefold() in taken:
            n += 1
            name = f'{e.connector} ({n})'
        connector, _ = governance.create_connector(
            self.connection, kind=governance.ConnectorKind.ISSUE_TRACKER, provider=e.provider, name=name,
            secret_ref=e.secret_ref, settings=e.settings, endpoint=e.endpoint, allowed=False, by=self.ctx.actor.id,
            at=self.at)
        self._warn(f'el gestor «{name}» llega sin autorizar: autorízalo en Integraciones para usarlo')
        return connector

    def _collections(self, e: exploration.Collection, raw: dict) -> str:
        current, e = self._here(exploration.find_collection(self.connection, e.id), e)
        if current is not None and self.strategy != REPLACE:
            return KEPT
        items = [self._parsed(exploration.CollectionItem, {**i, 'collection_id': e.id} if isinstance(i, dict) else i)
                 for i in raw.get('items') or []]
        items = [dataclasses.replace(
            i, position=n, created_by=self.ctx.actor.id, created_at=_aware(i.created_at), updated_at=_aware(i.updated_at),
            response={}, summary={}, source_record_id=None,
            converted_to=i.converted_to if i.converted_to and self._in_project(materialization.get_implementation(
                self.connection, i.converted_to), e.project_id) else None)
            for n, i in enumerate(sorted(items, key=lambda i: i.position), 1)]
        if current is not None and current.shared:
            def seen(collection, found):
                return collection.title, collection.description, [(i.id, i.title, i.kind, i.request, i.note) for i in found]
            mine = next(found for c, found in exploration.shared_collections(self.connection, e.project_id) if c.id == e.id)
            before = {i.id: i for i in mine}
            items = [dataclasses.replace(i, request=_with_own(i.request, before[i.id].request)) if i.id in before else i
                     for i in items]
            if seen(e, items) == seen(current, mine):
                return KEPT
        exploration.put_collection(self.connection, dataclasses.replace(
            e, scope=exploration.SessionScope.PROJECT, owner_id=current.owner_id if current else self.ctx.actor.id,
            created_at=current.created_at if current else _aware(e.created_at),
            updated_at=self.at if current else _aware(e.updated_at)), items)
        return NEW if current is None else REPLACED

    # ------------------------------------------------------------------ what was executed: it never changes

    def _runs(self, e: execution.TestRun, raw: dict) -> str:
        current, e = self._here(execution.get_run(self.connection, e.id), e)
        if current is not None:
            return KEPT
        parent = e.parent_run_id and self._in_project(execution.get_run(self.connection, e.parent_run_id), e.project_id)
        execution.record_run(self.connection, _moments(dataclasses.replace(e, parent_run_id=e.parent_run_id if parent else None)))
        return NEW

    def _executions(self, e: execution.TestExecution, raw: dict) -> str:
        current, e = self._here(execution.get_execution(self.connection, e.id), e)
        if current is not None:
            return KEPT
        execution.record_execution(self.connection, _moments(dataclasses.replace(e, evidence=())))
        return NEW


def _moments(entity):
    return dataclasses.replace(entity, started_at=_aware(entity.started_at),
                               finished_at=_aware(entity.finished_at) if entity.finished_at else None)


def _with_own_secrets(values: dict, here: dict) -> dict:
    """What came, plus what is secret here and a package never carries."""
    return {**{k: v for k, v in here.items() if governance.package.SENSITIVE_NAME.search(k)}, **values}


def _with_own(technical: dict, here: dict) -> dict:
    """The same for what a request sends: its credential headers, its secret variables and the proof it has here."""
    technical = dict(technical)
    if isinstance(technical.get('variables'), dict):
        technical['variables'] = _with_own_secrets(technical['variables'], here.get('variables') or {})
    if isinstance(technical.get('headers'), dict):
        technical['headers'] = {**{k: v for k, v in (here.get('headers') or {}).items()
                                   if k.lower() in execution.SENSITIVE_HEADERS}, **technical['headers']}
    technical.update({k: v for k, v in here.items() if k.startswith('last_run_')})
    return technical
