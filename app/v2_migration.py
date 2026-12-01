"""One-time migration of the v1 tables of each moved context into the new database (migration-strategy.md
section 2, rules D1-D7): read the v1 table without touching it, simulate (reconciliation report), apply
(idempotent, by id). It lives in `app/` and not in `tools/` because every installation runs it on its first start;
it disappears with `app/`.

Simulate by hand:  python -m app.v2_migration projects requirements"""
from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import sqlite3
import sys
import uuid

from feid_quality.bootstrap.runtime import Runtime
from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.test_items import api as test_items
from feid_quality.modules.traceability.api import (
    LinkOrigin, LinkType, VersionOrigin, record_artifact_version, set_outgoing_links)
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus, Priority

from . import core

MIGRATION_ACTOR = 'v1-migration'
V1_CODE_TYPES = {'user_story': ArtifactType.REQUIREMENT, 'criterion': ArtifactType.ACCEPTANCE_CRITERION,
                 'test_case': ArtifactType.TEST_SPECIFICATION}


def _v1_rows(table: str) -> list[dict]:
    """Read-only, straight from the v1 file (D2); an absent file or table means nothing to migrate."""
    if not core.DB.is_file():
        return []
    # closing(): sqlite3's own context manager only commits, and an open handle blocks deleting the file.
    with contextlib.closing(sqlite3.connect(f'file:{core.DB.as_posix()}?mode=ro', uri=True, timeout=30)) as con:
        try:
            rows = con.execute(f'SELECT payload FROM {table} ORDER BY rowid').fetchall()
        except sqlite3.OperationalError:
            return []
    return [json.loads(row[0]) for row in rows]


def _timestamp(value) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)


def _project(item: dict) -> tuple[projects.Project, list[projects.CodeCounter], list[str]]:
    notes = []
    at = _timestamp(item.get('updated_at')) or utc_now()
    created = _timestamp(item.get('created_at')) or at
    settings = {}
    if item.get('default_templates'):
        settings['default_templates'] = dict(item['default_templates'])
    known = {'id', 'name', 'description', 'version', 'disabled', 'id_prefixes', 'id_counters', 'default_templates',
             'created_at', 'updated_at'}
    legacy = {k: v for k, v in item.items() if k not in known}
    if legacy:
        settings['legacy'] = legacy   # D5: nothing is lost
        notes.append(f'campos sin destino guardados en settings.legacy: {sorted(legacy)}')
    project = projects.Project(
        id=item['id'], name=(item.get('name') or '').strip(), description=(item.get('description') or '').strip(),
        lifecycle_status=LifecycleStatus.ARCHIVED if item.get('disabled') else LifecycleStatus.ACTIVE,
        settings=settings, version=1, created_by=MIGRATION_ACTOR, created_at=created,
        updated_by=MIGRATION_ACTOR, updated_at=at)
    counters = []
    used = item.get('id_counters') or {}
    for v1_type, prefix in (item.get('id_prefixes') or {}).items():
        artifact_type = V1_CODE_TYPES.get(v1_type)
        if artifact_type is None or not prefix:
            notes.append(f'prefijo de tipo desconocido ignorado: {v1_type}={prefix!r}')
            continue
        counters.append(projects.CodeCounter(item['id'], artifact_type, prefix,
                                             next_value=int(used.get(v1_type, 0) or 0) + 1))
    return project, counters, notes


def migrate_projects(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    report = {'context': 'projects', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0,
              'new': 0, 'updated': 0, 'unchanged': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('projects')
    report['total'] = len(rows)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item in rows:
                try:
                    with connection.begin_nested():   # a rejected row leaves nothing half-written
                        project, counters, notes = _project(item)
                        outcome = projects.migrate_project(connection, project, counters)
                except Exception as exc:   # D3: reported, never silently dropped
                    report['rejected'].append({'id': item.get('id'), 'name': item.get('name'), 'reason': str(exc)})
                    continue
                report[outcome] += 1
                report['notes'].extend(f'{project.name}: {note}' for note in notes)
                if outcome == 'new':
                    record_artifact_version(connection, artifact_type=ArtifactType.PROJECT.value,
                                            artifact_id=project.id, version=1, snapshot=project.snapshot(),
                                            origin=VersionOrigin.MIGRATION, created_by=MIGRATION_ACTOR,
                                            created_at=utc_now(), change_summary='Migrado desde la v1')
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


# --------------------------------------------------------------------------- schemas (v1 story input templates)

# The v1 global built-in story templates and the built-in schema each one became (E5.2).
V1_BUILTIN_SCHEMA = {'Historia de usuario (INVEST)': 'user_story', 'Formato libre': 'requirement',
                     'Criterios de aceptación (Gherkin)': 'gherkin', 'Caso de prueba (ISTQB)': 'test_case_istqb'}


def _node_from_attribute(attr: dict) -> dict:
    """A v1 Designer attribute (`templates.list_attributes`, the retired domain bridge) back to its template node:
    the node lives whole in its 'legacy_node' metadata."""
    extra = next((m.get('value') for m in attr.get('metadata') or [] if m.get('name') == 'legacy_node'), None) or {}
    node = dict(extra, id=attr['id'], label=attr.get('name') or '', field_key=attr.get('field_key') or '')
    if node.get('kind') == 'group':
        node['children'] = [_node_from_attribute(c) for c in attr.get('properties') or []]
    return node


def _v1_story_templates() -> list[dict]:
    """Every v1 input template for stories, in the v1 shape: classic ones (`spec_templates`) and the ones authored
    in the Designer (`report_layouts` kind input, fields in `templates.list_attributes`)."""
    found = [t for t in _v1_rows('spec_templates') if t.get('kind') == 'input' and t.get('applies_to') in ('user_story', 'test_case')]
    derived = {}
    if core.DB.is_file():
        with contextlib.closing(sqlite3.connect(f'file:{core.DB.as_posix()}?mode=ro', uri=True, timeout=30)) as con:
            try:
                for entity_type, attrs in con.execute('SELECT entity_type, list_attributes FROM templates'):
                    derived[entity_type] = json.loads(attrs or '[]')
            except sqlite3.OperationalError:
                pass
    for layout in _v1_rows('report_layouts'):
        if layout.get('kind') == 'input' and layout.get('applies_to') in ('user_story', 'test_case'):
            found.append({'id': layout['id'], 'name': layout.get('name') or 'Plantilla', 'kind': 'input',
                          'applies_to': layout['applies_to'], 'project_id': layout.get('project_id'),
                          'description': layout.get('description') or '', 'is_builtin': False, 'cloned_from': None,
                          'body': [_node_from_attribute(a) for a in derived.get(f"report_layouts:{layout['id']}", [])]})
    return found


def migrate_schemas(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """Unchanged per-project copies of a built-in merge into the built-in schema (2026-11-27, option A); every
    template someone really customized becomes a schema of its project (or of the global library)."""
    from . import v2_templates
    report = {'context': 'schemas', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'merged': 0,
              'new': 0, 'template_map': {}, 'rejected': [], 'notes': []}
    # story templates first: a test case template may echo fields of one of them (linked_story_fields)
    templates = sorted(_v1_story_templates(), key=lambda t: t.get('applies_to') != 'user_story')
    report['total'] = len(templates)
    by_id = {t['id']: t for t in templates}
    mapping = report['template_map']
    for t in templates:   # global built-ins first: copies point at them
        if t.get('project_id') is None and t.get('is_builtin') and t.get('name') in V1_BUILTIN_SCHEMA:
            mapping[t['id']] = V1_BUILTIN_SCHEMA[t['name']]
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for t in templates:
                if t['id'] in mapping:
                    continue
                original = by_id.get(t.get('cloned_from'))
                if original is not None and original['id'] in mapping and \
                        v2_templates.signature(original.get('body')) == v2_templates.signature(t.get('body')):
                    mapping[t['id']] = mapping[original['id']]
                    report['merged'] += 1
                    continue
                try:
                    with connection.begin_nested():
                        if t.get('project_id') and projects.get_project(connection, t['project_id']) is None:
                            raise ValueError('El proyecto de la plantilla no existe en la base nueva')
                        test_case = t.get('applies_to') == 'test_case'
                        body = v2_templates.normalize_template_body(t.get('body'), t.get('applies_to'))
                        linked = {mapping.get(k, k): v for k, v in (t.get('linked_story_fields') or {}).items()}
                        schema = representation.create_schema(
                            connection, project_id=t.get('project_id'),
                            artifact_type=ArtifactType.TEST_SPECIFICATION if test_case else ArtifactType.REQUIREMENT,
                            name=t.get('name') or 'Plantilla', description=t.get('description') or '',
                            fields=v2_templates.fields_from_nodes(body, t.get('applies_to')),
                            capture_layout=v2_templates.layout_from_nodes(body, linked if test_case else None),
                            by=MIGRATION_ACTOR, at=utc_now())
                        record_artifact_version(connection, artifact_type='FIELD_SCHEMA', artifact_id=schema.id,
                                                version=1, snapshot=schema.content(), origin=VersionOrigin.MIGRATION,
                                                created_by=MIGRATION_ACTOR, created_at=utc_now(),
                                                change_summary='Migrado desde la plantilla de entrada de la v1')
                except Exception as exc:
                    report['rejected'].append({'id': t['id'], 'name': t.get('name'), 'reason': str(exc)})
                    continue
                mapping[t['id']] = schema.key
                report['new'] += 1
            # each project's default story and test case templates now name a schema
            for project in projects.list_projects(connection):
                defaults = dict(project.settings.get('default_templates') or {})
                for applies_to, default in list(defaults.items()):
                    if default in mapping:
                        defaults[applies_to] = mapping[default]
                    elif default:
                        report['notes'].append(f'{project.name}: su plantilla por defecto {default} no se encontró')
                if defaults != (project.settings.get('default_templates') or {}):
                    projects.update_project(connection, project.id, by=MIGRATION_ACTOR, at=utc_now(),
                                            settings={'default_templates': defaults})
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


# --------------------------------------------------------------------------- documents (v1 classic output templates)

V1_BUILTIN_DOCUMENT = {'Reporte ejecutivo': 'executive_report', 'Especificación detallada': 'detailed_specification',
                       'Matriz de trazabilidad': 'traceability_matrix'}


V1_LAYOUT_TARGET = {'user_story': 'USER_STORY', 'test_case': 'TEST_CASE', 'report': 'SPECIFICATION', 'suite': 'SUITE',
                    'executable_case': 'EXECUTABLE_CASE', 'evidence': 'EVIDENCE',
                    'traceability_matrix': 'TRACEABILITY_MATRIX'}


def migrate_documents(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """Classic output templates (E5.3, cheap on purpose: the product is still in development). Built-ins and
    copies of them are already the built-in documents; any other one becomes a document of its project. The
    Designer's layouts stay in `report_layouts` until the Designer itself moves (E5.4)."""
    from . import v2_templates
    report = {'context': 'documents', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'merged': 0,
              'new': 0, 'template_map': {}, 'rejected': []}
    templates = [t for t in _v1_rows('spec_templates') if t.get('kind') == 'output']
    by_id = {t['id']: t for t in templates}
    report['total'] = len(templates)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for t in templates:
                builtin = V1_BUILTIN_DOCUMENT.get(t.get('name')) if t.get('is_builtin') or \
                    (by_id.get(t.get('cloned_from')) or {}).get('is_builtin') else None
                if builtin:
                    report['template_map'][t['id']] = builtin
                    report['merged'] += 1
                    continue
                try:
                    with connection.begin_nested():
                        if t.get('project_id') and projects.get_project(connection, t['project_id']) is None:
                            raise ValueError('El proyecto de la plantilla no existe en la base nueva')
                        document = representation.create_document(
                            connection, project_id=t.get('project_id'), target=representation.DocumentTarget.SPECIFICATION,
                            name=t.get('name') or 'Documento', description=t.get('description') or '',
                            body=v2_templates.document_body_from_nodes(v2_templates.normalize_template_body(t.get('body'), 'report')),
                            by=MIGRATION_ACTOR, at=utc_now())
                except Exception as exc:
                    report['rejected'].append({'id': t['id'], 'name': t.get('name'), 'reason': str(exc)})
                    continue
                report['template_map'][t['id']] = document.key
                report['new'] += 1
            # the Designer's own layouts (E5.4): header/body/footer as Element trees, the input templates it
            # offers as the schemas they became
            schema_map = ((previous or {}).get('schemas') or {}).get('template_map') or {}
            for layout in _v1_rows('report_layouts'):
                if layout.get('kind') == 'input':
                    continue   # an input template: its fields became a schema (E5.2/E5.4)
                report['total'] += 1
                try:
                    with connection.begin_nested():
                        if projects.get_project(connection, layout.get('project_id') or '') is None:
                            raise ValueError('El proyecto del diseño no existe en la base nueva')
                        regions = {r: [v2_templates.element_from_node(n) for n in layout.get(r) or []] or None
                                   for r in ('header', 'footer')}
                        refs = [schema_map[i] for i in (layout.get('input_template_ids') or
                                                        ([layout['input_template_id']] if layout.get('input_template_id') else []))
                                if i in schema_map]
                        document = representation.create_document(
                            connection, project_id=layout['project_id'],
                            target=representation.DocumentTarget(V1_LAYOUT_TARGET.get(layout.get('applies_to'), 'SPECIFICATION')),
                            name=layout.get('name') or 'Diseño', description=layout.get('description') or '',
                            body=[v2_templates.element_from_node(n) for n in layout.get('body') or []],
                            schema_refs=refs, by=MIGRATION_ACTOR, at=utc_now(), **regions)
                except Exception as exc:
                    report['rejected'].append({'id': layout['id'], 'name': layout.get('name'), 'reason': str(exc)})
                    continue
                report['template_map'][layout['id']] = document.key
                report['new'] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


# --------------------------------------------------------------------------- requirements (user_stories)

V1_STATUS = {'draft': LifecycleStatus.DRAFT, 'ready': LifecycleStatus.APPROVED, 'done': LifecycleStatus.ACTIVE}
V1_PRIORITY = {'low': Priority.LOW, 'medium': Priority.MEDIUM, 'high': Priority.HIGH, 'critical': Priority.CRITICAL}
# Team-process fields are not built into the requirement schemas (2026-11-27): they become custom fields.
PROCESS_FIELDS = ('definition_of_ready', 'definition_of_done', 'story_points', 'assigned_to')
STORY_FIELDS = ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions', 'risks', 'out_of_scope')
MAPPED = {'id', 'project_id', 'code', 'title', 'content', 'priority', 'status', 'criteria', 'feature_id', 'source',
          'input_template_id', 'custom_fields', 'depends_on', 'created_at', 'updated_at', *PROCESS_FIELDS,
          *STORY_FIELDS}


def _empty(value) -> bool:
    return value in (None, '', [], {})


def _requirement(item: dict, created: dt.datetime, schema) -> tuple[requirements.Requirement, list[str]]:
    """Since E5.2 every value is a first-class field of the story's schema (the one its v1 input template became):
    story, base and process fields and the template's custom fields. A non-empty value the schema does not declare
    goes to legacy (D5)."""
    notes = []
    legacy = {k: v for k, v in item.items() if k not in MAPPED}
    values = {key: item.get(key) for key in (*STORY_FIELDS, *PROCESS_FIELDS)}
    values['source'] = item.get('source') or 'manual'
    for key, value in (item.get('custom_fields') or {}).items():
        if key in values and not _empty(values[key]):
            legacy[f'custom_fields.{key}'] = value   # a custom field named like a built-in one: both kept
        else:
            values[key] = value
    declared = {f.key for f in schema.fields}
    attributes = {k: v for k, v in values.items() if k in declared}
    for key, value in values.items():
        if key not in declared and not _empty(value):
            legacy[key] = value
    status = V1_STATUS.get(item.get('status'), LifecycleStatus.DRAFT)
    if item.get('status') not in (None, *V1_STATUS):
        legacy['status'] = item['status']     # an unknown value is kept; a missing one is just the default
    priority = V1_PRIORITY.get(item.get('priority'), Priority.MEDIUM)
    if item.get('priority') not in (None, *V1_PRIORITY):
        legacy['priority'] = item['priority']
    if legacy:
        attributes['legacy'] = legacy
        notes.append(f'campos sin destino guardados en attributes.legacy: {sorted(legacy)}')
    criteria = []
    for entry in item.get('criteria') or []:
        if not isinstance(entry, dict):
            entry = {'text': str(entry)}
        # «met» is derived from the tests in the target model; the old value is kept (D5)
        extra = {'legacy': {'status': entry['status']}} if entry.get('status') not in (None, 'pending') else None
        built = requirements.AcceptanceCriterion.build(
            id=entry.get('id') or core.uid(), position=len(criteria), text=entry.get('text') or '',
            given=entry.get('given') or '', when=entry.get('when') or '', then=entry.get('then') or '',
            code=entry.get('code') or None, extra=extra)
        if built is not None:
            criteria.append(built)
    title = (item.get('title') or '').strip()
    if not title:
        raise ValueError('La historia no tiene título')
    at = _timestamp(item.get('updated_at')) or utc_now()
    requirement = requirements.Requirement(
        id=item['id'], project_id=item.get('project_id'), title=title, lifecycle_status=status, version=1,
        created_by=MIGRATION_ACTOR, created_at=created, updated_by=MIGRATION_ACTOR, updated_at=max(at, created),
        code=item.get('code') or None, description=(item.get('content') or '').strip(), priority=priority,
        feature_id=item.get('feature_id') or None, schema_ref=schema.key, schema_version=schema.version,
        attributes=schema.clean(attributes), criteria=tuple(criteria))
    return requirement, notes


def migrate_requirements(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    report = {'context': 'requirements', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'criteria': 0, 'dependencies': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('user_stories')   # by rowid: the order the v1 created them
    template_map = ((previous or {}).get('schemas') or {}).get('template_map') or {}
    report['total'] = len(rows)
    migrated = {}
    previous = None
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item in rows:
                # The v1 never stored created_at: it is derived from updated_at and kept strictly increasing, so
                # the requirements list keeps the v1 order (newest first).
                created = _timestamp(item.get('created_at')) or _timestamp(item.get('updated_at')) or utc_now()
                if previous is not None and created <= previous:
                    created = previous + dt.timedelta(microseconds=1)
                try:
                    with connection.begin_nested():
                        if projects.get_project(connection, item.get('project_id') or '') is None:
                            raise ValueError('El proyecto de la historia no existe en la base nueva')
                        key = template_map.get(item.get('input_template_id')) or representation.DEFAULT_REQUIREMENT_SCHEMA
                        schema = representation.resolve_schema(connection, item.get('project_id'), key)
                        requirement, notes = _requirement(item, created, schema)
                        outcome = requirements.migrate_requirement(connection, requirement)
                        if outcome == 'new':
                            record_artifact_version(connection, artifact_type=ArtifactType.REQUIREMENT.value,
                                                    artifact_id=requirement.id, version=1,
                                                    snapshot=requirement.snapshot(), origin=VersionOrigin.MIGRATION,
                                                    created_by=MIGRATION_ACTOR, created_at=utc_now(),
                                                    change_summary='Migrado desde la v1')
                except Exception as exc:   # D3: reported, never silently dropped
                    report['rejected'].append({'id': item.get('id'), 'title': item.get('title'), 'reason': str(exc)})
                    continue
                previous = created
                migrated[requirement.id] = (requirement, item.get('depends_on') or [])
                report[outcome] += 1
                report['criteria'] += len(requirement.criteria)
                report['notes'].extend(f'{requirement.code or requirement.title}: {note}' for note in notes)
            for requirement, depends_on in migrated.values():   # DEPENDS_ON links, once every story exists
                targets = [(ArtifactType.REQUIREMENT.value, other, 1) for other in depends_on
                           if other in migrated and other != requirement.id
                           and migrated[other][0].project_id == requirement.project_id]
                if targets:
                    set_outgoing_links(connection, project_id=requirement.project_id, link_type=LinkType.DEPENDS_ON,
                                       source_type=ArtifactType.REQUIREMENT.value, source_id=requirement.id,
                                       source_version=requirement.version, targets=targets, by=MIGRATION_ACTOR,
                                       at=utc_now(), origin=LinkOrigin.MIGRATED)
                    report['dependencies'] += len(targets)
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


V1_SPEC_STATUS = {'draft': LifecycleStatus.DRAFT, 'ready': LifecycleStatus.APPROVED,
                  'automated': LifecycleStatus.APPROVED}   # «automated» is derived now; it was ready before
V1_TEST_TYPE = {t.value.lower(): t for t in test_design.TestType}
SPEC_MAPPED = {'id', 'project_id', 'code', 'title', 'preconditions', 'steps', 'priority', 'type', 'status', 'source',
               'project_id', 'story_id', 'feature_id', 'linked_case_id', 'custom_fields', 'input_template_id',
               'criteria_ids', 'created_at', 'updated_at'}


def _step_id(spec_id: str, index: int) -> str:
    """Stable, so simulating and applying (or applying twice) give each v1 step the same identity."""
    return str(uuid.uuid5(uuid.UUID(spec_id) if _is_uuid(spec_id) else uuid.NAMESPACE_URL, f'{spec_id}:step:{index}'))


def _is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _specification(item: dict, created: dt.datetime, schema) -> tuple[test_design.TestSpecification, dict, list[str]]:
    """The specification (the what) and its v1 automation record (the how: step types and technical parts, the
    linked case), which becomes its implementation (E6.2a)."""
    notes = []
    legacy = {k: v for k, v in item.items() if k not in SPEC_MAPPED}
    declared = {f.key for f in schema.fields}
    attributes = {}
    for key, value in (item.get('custom_fields') or {}).items():
        if key in declared:
            attributes[key] = value
        elif not _empty(value):
            legacy[f'custom_fields.{key}'] = value
    status = V1_SPEC_STATUS.get(item.get('status'), LifecycleStatus.DRAFT)
    if item.get('status') not in (None, *V1_SPEC_STATUS):
        legacy['status'] = item['status']
    priority = V1_PRIORITY.get(item.get('priority'), Priority.MEDIUM)
    if item.get('priority') not in (None, *V1_PRIORITY):
        legacy['priority'] = item['priority']
    test_type = V1_TEST_TYPE.get(item.get('type'), test_design.TestType.FUNCTIONAL)
    if item.get('type') not in (None, *V1_TEST_TYPE):
        legacy['type'] = item['type']
    if legacy:
        attributes['legacy'] = legacy
        notes.append(f'campos sin destino guardados en attributes.legacy: {sorted(legacy)}')
    steps, how = [], {}
    for index, entry in enumerate(item.get('steps') or []):
        if not isinstance(entry, dict):
            continue
        step = test_design.TestStep.build(id=entry.get('id') or _step_id(item['id'], index), position=len(steps),
                                          action=entry.get('action') or '', expected=entry.get('expected') or '',
                                          data=entry.get('data'), mapping=entry.get('mapping'))
        if step is None:
            if entry.get('technical'):
                notes.append(f'paso {index + 1} sin acción ni resultado: su parte técnica no se migró')
            continue
        steps.append(step)
        if (entry.get('type') or 'manual') != 'manual' or entry.get('technical'):
            how[step.id] = {'type': entry.get('type') or 'manual', 'technical': entry.get('technical') or {}}
    title = (item.get('title') or '').strip()
    if not title:
        raise ValueError('El caso de prueba no tiene título')
    at = _timestamp(item.get('updated_at')) or utc_now()
    specification = test_design.TestSpecification(
        id=item['id'], project_id=item.get('project_id'), title=title, lifecycle_status=status, version=1,
        created_by=MIGRATION_ACTOR, created_at=created, updated_by=MIGRATION_ACTOR, updated_at=max(at, created),
        code=item.get('code') or None, preconditions=(item.get('preconditions') or '').strip(), priority=priority,
        test_type=test_type, feature_id=item.get('feature_id') or None, schema_ref=schema.key,
        schema_version=schema.version, attributes=schema.clean(attributes), steps=tuple(steps),
        source=V1_SOURCE.get(item.get('source'), test_design.Source.MANUAL))
    automation = {'id': item['id'], 'project_id': item.get('project_id'), 'linked_case_id': item.get('linked_case_id') or None,
                  'source': item.get('source') or 'manual', 'steps': how}
    return specification, automation, notes


def migrate_specifications(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 test_case_specs -> test_design (E6.1). story_id and criteria_ids become VERIFIES links; the how of each
    step and the linked case become the specification's implementation (E6.2a)."""
    report = {'context': 'specifications', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'steps': 0, 'links': 0, 'automated_steps': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('test_case_specs')
    template_map = ((previous or {}).get('schemas') or {}).get('template_map') or {}
    report['total'] = len(rows)
    last = None
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item in rows:
                created = _timestamp(item.get('created_at')) or _timestamp(item.get('updated_at')) or utc_now()
                if last is not None and created <= last:
                    created = last + dt.timedelta(microseconds=1)
                try:
                    with connection.begin_nested():
                        if projects.get_project(connection, item.get('project_id') or '') is None:
                            raise ValueError('El proyecto del caso de prueba no existe en la base nueva')
                        key = template_map.get(item.get('input_template_id')) or item.get('input_template_id') \
                            or 'test_case_istqb'
                        try:
                            schema = representation.resolve_schema(connection, item.get('project_id'), key)
                        except Exception:
                            schema = representation.resolve_schema(connection, item.get('project_id'), 'test_case_istqb')
                        specification, automation, notes = _specification(item, created, schema)
                        outcome = test_design.migrate_specification(connection, specification)
                        if outcome == 'new':
                            record_artifact_version(connection, artifact_type=ArtifactType.TEST_SPECIFICATION.value,
                                                    artifact_id=specification.id, version=1,
                                                    snapshot=specification.snapshot(), origin=VersionOrigin.MIGRATION,
                                                    created_by=MIGRATION_ACTOR, created_at=utc_now(),
                                                    change_summary='Migrado desde la v1')
                        requirement = requirements.get_requirement(connection, item.get('story_id') or '')
                        targets = []
                        if requirement is not None and requirement.project_id == specification.project_id:
                            targets.append((ArtifactType.REQUIREMENT.value, requirement.id, requirement.version))
                            own = {c.id for c in requirement.criteria}
                            targets += [(ArtifactType.ACCEPTANCE_CRITERION.value, cid, requirement.version)
                                        for cid in dict.fromkeys(item.get('criteria_ids') or []) if cid in own]
                        elif item.get('story_id'):
                            notes.append('su historia ya no existe: queda sin requisito verificado')
                        set_outgoing_links(connection, project_id=specification.project_id, link_type=LinkType.VERIFIES,
                                           source_type=ArtifactType.TEST_SPECIFICATION.value,
                                           source_id=specification.id, source_version=specification.version,
                                           targets=targets, by=MIGRATION_ACTOR, at=utc_now(), origin=LinkOrigin.MIGRATED)
                        _implementation(connection, specification, automation, created)
                        notes.extend(automation.get('notes') or [])
                except Exception as exc:   # D3: reported, never silently dropped
                    report['rejected'].append({'id': item.get('id'), 'title': item.get('title'), 'reason': str(exc)})
                    continue
                last = created
                report[outcome] += 1
                report['steps'] += len(specification.steps)
                report['links'] += len(targets)
                report['automated_steps'] += len(automation['steps'])
                report['notes'].extend(f'{specification.code or specification.title}: {note}' for note in notes)
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


V1_SOURCE = {'manual': test_design.Source.MANUAL, 'ai': test_design.Source.AI, 'import': test_design.Source.IMPORT,
             'agent': test_design.Source.AGENT}
V1_STEP_KIND = {'manual': materialization.StepKind.MANUAL, 'api': materialization.StepKind.HTTP,
                'ui': materialization.StepKind.UI}


def _technical(kind, technical, notes: list[str], where: str) -> dict:
    """The technical part in its canonical shape; one the v1 let through with a rule the catalog rejects is kept
    as it was (D5) and reported, so it can be fixed from its screen."""
    try:
        return materialization.clean_technical(kind, technical)
    except Exception as exc:
        notes.append(f'{where}: parte técnica conservada tal cual ({exc})')
        return dict(technical or {})


def _implementation(connection, specification, automation: dict, created: dt.datetime) -> str | None:
    """The v1 how of a specification (step types, technical parts) as its own implementation, with its first
    version and the IMPLEMENTS link. None when there was nothing to carry out. The linked case becomes that case's
    IMPLEMENTS when the cases migrate (migrate_cases)."""
    steps, notes = [], automation.setdefault('notes', [])
    for step in specification.steps:
        how = (automation.get('steps') or {}).get(step.id) or {}
        kind = V1_STEP_KIND.get(how.get('type') or 'manual', materialization.StepKind.MANUAL)
        if kind is not materialization.StepKind.MANUAL:
            steps.append(materialization.ImplementationStep(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f'{specification.id}:{step.id}:how')), position=len(steps),
                test_step_id=step.id, kind=kind,
                technical=_technical(kind, how.get('technical'), notes, f'paso {len(steps) + 1}')))
    if not steps:
        return None
    implementation = materialization.TestImplementation(
        id=materialization.implementation_id_for(specification.id), project_id=specification.project_id,
        specification_id=specification.id, specification_version=specification.version, version=1,
        created_by=MIGRATION_ACTOR, created_at=created, updated_by=MIGRATION_ACTOR, updated_at=created,
        steps=tuple(steps))
    outcome = materialization.migrate_implementation(connection, implementation)
    if outcome == 'new':
        record_artifact_version(connection, artifact_type=ArtifactType.TEST_IMPLEMENTATION.value,
                                artifact_id=implementation.id, version=1, snapshot=implementation.snapshot(),
                                origin=VersionOrigin.MIGRATION, created_by=MIGRATION_ACTOR, created_at=utc_now(),
                                change_summary='Migrado desde la v1')
    set_outgoing_links(connection, project_id=implementation.project_id, link_type=LinkType.IMPLEMENTS,
                       source_type=ArtifactType.TEST_IMPLEMENTATION.value, source_id=implementation.id,
                       source_version=implementation.version,
                       targets=[(ArtifactType.TEST_SPECIFICATION.value, specification.id, specification.version)],
                       by=MIGRATION_ACTOR, at=utc_now(), origin=LinkOrigin.MIGRATED)
    return outcome


def migrate_implementations(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """What E6.1 left in the v1 table test_spec_automation (installations that migrated their test cases before
    E6.2a) -> materialization, plus where each specification came from. Idempotent with migrate_specifications:
    both give an implementation the same stable id."""
    report = {'context': 'implementations', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'empty': 0, 'rejected': []}
    rows = _v1_rows('test_spec_automation')
    report['total'] = len(rows)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item in rows:
                try:
                    with connection.begin_nested():
                        specification = test_design.get_specification(connection, item.get('id') or '')
                        if specification is None:
                            raise ValueError('Su caso de prueba no existe en la base nueva')
                        source = V1_SOURCE.get(item.get('source'), test_design.Source.MANUAL)
                        if specification.source is not source:
                            specification = dataclasses.replace(specification, source=source)
                            test_design.migrate_specification(connection, specification)
                        outcome = _implementation(connection, specification, item, specification.created_at)
                except Exception as exc:   # D3: reported, never silently dropped
                    report['rejected'].append({'id': item.get('id'), 'reason': str(exc)})
                    continue
                report[outcome or 'empty'] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


V1_CASE_LINK = 'v1_linked_case_id'   # where migration 0008 kept the case an implementation of E6.2a pointed to


def _case(item: dict, created: dt.datetime, specification) -> tuple[materialization.TestImplementation, list[str]]:
    """A v1 case (API, UI or conversation) as a standalone implementation with the same id."""
    notes = []
    parts = core.case_parts(item)
    title = parts['title'][:250] or f'{item.get("method") or "Caso"} {item.get("path") or ""}'.strip()
    if not parts['title']:
        notes.append('sin nombre: se le puso uno con su petición')
    steps = []
    for index, entry in enumerate(parts['steps']):
        kind = materialization.StepKind(entry['kind'])
        steps.append(materialization.ImplementationStep(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f'{item["id"]}:step:{index}')), position=index, kind=kind,
            technical=_technical(kind, entry['technical'], notes, f'paso {index + 1}')))
    at = _timestamp(item.get('updated_at')) or created
    implementation = materialization.TestImplementation(
        id=item['id'], project_id=item['project_id'], title=title, version=1,
        specification_id=specification.id if specification else None,
        specification_version=specification.version if specification else None,
        environment_id=parts['environment_id'], tags=tuple(dict.fromkeys(t.strip() for t in parts['tags'] if t.strip())),
        settings=parts['settings'], attributes=parts['attributes'], steps=tuple(steps), created_by=MIGRATION_ACTOR,
        created_at=created, updated_by=MIGRATION_ACTOR, updated_at=max(at, created))
    return implementation, notes


def migrate_cases(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 cases -> materialization (E6.2b, A′): every API, UI or conversation case is a standalone implementation
    with the same id, so suites, runs and schedules keep pointing to it. A case a test case was linked to now
    IMPLEMENTS that test case."""
    report = {'context': 'cases', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0, 'updated': 0,
              'unchanged': 0, 'by_kind': {}, 'implementing': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('cases')
    report['total'] = len(rows)
    linked = {s['linked_case_id']: s['id'] for s in _v1_rows('test_case_specs') if s.get('linked_case_id')}
    last = None
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for pid in [p.id for p in projects.list_projects(connection)]:
                for implementation in materialization.list_implementations(connection, pid):
                    case_id = implementation.attributes.get(V1_CASE_LINK)
                    if case_id:   # installations that migrated E6.2a: the link waited in the attributes
                        linked.setdefault(case_id, implementation.specification_id)
                        attributes = {k: v for k, v in implementation.attributes.items() if k != V1_CASE_LINK}
                        if implementation.steps:
                            materialization.migrate_implementation(
                                connection, dataclasses.replace(implementation, attributes=attributes))
                        else:   # it only held the link: nothing left to carry out
                            materialization.delete_implementation(connection, implementation.id)
            for item in rows:
                created = _timestamp(item.get('created_at')) or _timestamp(item.get('updated_at')) or utc_now()
                if last is not None and created <= last:
                    created = last + dt.timedelta(microseconds=1)
                try:
                    with connection.begin_nested():
                        if projects.get_project(connection, item.get('project_id') or '') is None:
                            raise ValueError('El proyecto del caso no existe en la base nueva')
                        specification = test_design.get_specification(connection, linked.get(item['id']) or '')
                        if specification is not None and specification.project_id != item['project_id']:
                            specification = None
                        implementation, notes = _case(item, created, specification)
                        outcome = materialization.migrate_implementation(connection, implementation)
                        if outcome == 'new':
                            record_artifact_version(connection, artifact_type=ArtifactType.TEST_IMPLEMENTATION.value,
                                                    artifact_id=implementation.id, version=1,
                                                    snapshot=implementation.snapshot(),
                                                    origin=VersionOrigin.MIGRATION, created_by=MIGRATION_ACTOR,
                                                    created_at=utc_now(), change_summary='Migrado desde la v1')
                        targets = [(ArtifactType.TEST_SPECIFICATION.value, specification.id, specification.version)] \
                            if specification else []
                        set_outgoing_links(connection, project_id=implementation.project_id, link_type=LinkType.IMPLEMENTS,
                                           source_type=ArtifactType.TEST_IMPLEMENTATION.value,
                                           source_id=implementation.id, source_version=implementation.version,
                                           targets=targets, by=MIGRATION_ACTOR, at=utc_now(), origin=LinkOrigin.MIGRATED)
                except Exception as exc:   # D3: reported, never silently dropped
                    report['rejected'].append({'id': item.get('id'), 'name': item.get('name'), 'reason': str(exc)})
                    continue
                last = created
                report[outcome] += 1
                kind = implementation.kind.value
                report['by_kind'][kind] = report['by_kind'].get(kind, 0) + 1
                report['implementing'] += bool(specification)
                report['notes'].extend(f'{implementation.title}: {note}' for note in notes)
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def _enum(kind, value):
    return kind(value) if value else None


def _run_from(parts: dict, project_id: str) -> execution.TestRun:
    return execution.TestRun(
        project_id=project_id, **{**parts, 'trigger': execution.RunTrigger(parts['trigger']),
                                  'target_type': execution.TargetType(parts['target_type']),
                                  'execution_status': execution.ExecutionStatus(parts['execution_status']),
                                  'outcome': _enum(execution.Outcome, parts['outcome'])})


def _execution_from(parts: dict, project_id: str) -> execution.TestExecution:
    fields = {k: v for k, v in parts.items() if k not in ('steps', 'evaluations', 'evidence')}
    return execution.TestExecution(
        project_id=project_id, **{**fields, 'execution_status': execution.ExecutionStatus(fields['execution_status']),
                                  'outcome': _enum(execution.Outcome, fields['outcome'])},
        steps=tuple(execution.StepExecution(**{**s, 'outcome': _enum(execution.Outcome, s.get('outcome'))})
                    for s in parts['steps']),
        evaluations=tuple(execution.Evaluation(**e) for e in parts['evaluations']),
        evidence=tuple(execution.Evidence(**{**e, 'kind': execution.EvidenceKind(e['kind'])}) for e in parts['evidence']))


def migrate_runs(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 history -> execution (E6.3a): a record of a flow or a suite is a run; a record of an API or browser test
    (or a hand capture) is an execution, inside the run whose record lists it, or in a run of its own. Records whose
    project no longer exists are reported and left in the v1 table."""
    report = {'context': 'runs', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'runs': 0,
              'executions': 0, 'in_runs': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('runs')
    report['total'] = len(rows)
    groups = [r for r in rows if r.get('type') == 'suite_group']
    flows = [r for r in rows if r.get('type') == 'suite']
    singles = [r for r in rows if r.get('type') not in core.RUN_RECORD_TYPES]
    parent_of, run_of = {}, {}       # flow run -> suite run; execution -> its run
    for group in groups:
        for entry in group.get('item_runs') or []:
            if entry.get('run_id'):
                (parent_of if entry.get('type') == 'flow' else run_of)[entry['run_id']] = group['id']
    for flow in flows:
        for entry in flow.get('case_runs') or []:
            if entry.get('run_id'):
                run_of[entry['run_id']] = flow['id']
    migrated_runs = set()

    def reject(item, reason):
        report['rejected'].append({'id': item.get('id'), 'type': item.get('type'), 'reason': reason})

    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            known = {p.id for p in projects.list_projects(connection)}
            for item in groups + flows:
                if item.get('project_id') not in known:
                    reject(item, 'El proyecto de la corrida no existe en la base nueva')
                    continue
                parent = parent_of.get(item['id'])
                parts = core.run_parts({**item, 'parent_run_id': parent if parent in migrated_runs else None})
                execution.record_run(connection, _run_from(parts, item['project_id']))
                migrated_runs.add(item['id'])
                report['runs'] += 1
            for item in singles:
                if item.get('project_id') not in known:
                    reject(item, 'El proyecto de la ejecución no existe en la base nueva')
                    continue
                try:
                    with connection.begin_nested():
                        implementation = materialization.get_implementation(connection, item['case_id'])                             if item.get('case_id') else None
                        parts = core.run_record_parts(item, implementation)
                        run_id = run_of.get(item['id'])
                        run = None
                        if run_id in migrated_runs:
                            parts['run_id'] = run_id
                            report['in_runs'] += 1
                        else:
                            found = _execution_from(parts, item['project_id'])
                            run = execution.standalone_run(found, execution.RunTrigger(
                                {'scheduler': 'SCHEDULED', 'agent': 'AGENT'}.get(item.get('executed_by') or '', 'MANUAL')))
                        execution.record_execution(connection, _execution_from(parts, item['project_id']), run)
                except Exception as exc:   # D3: reported, never silently dropped
                    reject(item, str(exc))
                    continue
                report['executions'] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def _draws_by_id(connection, project_id: str, draws: list[dict]) -> list[dict]:
    """The v1 named the dataset; a draw from one that no longer exists is left out."""
    named = [(d['alias'], execution.find_dataset(connection, project_id, str(d.get('dataset') or ''))) for d in draws]
    return [{'alias': alias, 'dataset_id': found.id} for alias, found in named if found]


def _workflow(connection, item: dict, created: dt.datetime, specification) -> materialization.TestWorkflow:
    """A v1 flow as a workflow with the same id; its steps get stable ids."""
    parts = core.workflow_parts(item)
    policy, retries, delay, seq_start = materialization.clean_workflow_policy(
        parts['on_failure'], parts['retries'], parts['retry_delay_s'], parts['seq_start'])
    counter = iter(range(len(parts['steps'])))
    steps = materialization.clean_workflow_steps(
        parts['steps'], lambda: str(uuid.uuid5(uuid.NAMESPACE_URL, f'{item["id"]}:step:{next(counter)}')))
    at = _timestamp(item.get('updated_at')) or created
    return materialization.TestWorkflow(
        id=item['id'], project_id=item['project_id'], title=(parts['title'] or 'Flujo')[:250], version=1,
        environment_id=parts['environment_id'], specification_id=specification.id if specification else None,
        specification_version=specification.version if specification else None, on_failure=policy,
        retries=retries, retry_delay_s=delay, variables=parts['variables'], seq_start=seq_start,
        draws=materialization.clean_workflow_draws(
            _draws_by_id(connection, item['project_id'], parts['draws'])), steps=steps, attributes=parts['attributes'],
        created_by=MIGRATION_ACTOR, created_at=created, updated_by=MIGRATION_ACTOR, updated_at=max(at, created))


def _created_in_order(rows):
    last = None
    for item in rows:
        created = _timestamp(item.get('created_at')) or _timestamp(item.get('updated_at')) or utc_now()
        if last is not None and created <= last:
            created = last + dt.timedelta(microseconds=1)
        last = created
        yield item, created


def migrate_workflows(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 flows (`suites`) -> materialization (E6.3c-1): each one is a TestWorkflow with the same id. One materialized
    from a test specification (`materialized_from`, its code) now IMPLEMENTS it."""
    report = {'context': 'workflows', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'implementing': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('suites')
    report['total'] = len(rows)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item, created in _created_in_order(rows):
                try:
                    with connection.begin_nested():
                        if projects.get_project(connection, item.get('project_id') or '') is None:
                            raise ValueError('El proyecto del flujo no existe en la base nueva')
                        code = item.get('materialized_from')
                        owner = test_design.code_owner(connection, item['project_id'], code) if code else None
                        specification = test_design.get_specification(connection, owner) if owner else None
                        workflow = _workflow(connection, item, created, specification)
                        outcome = materialization.migrate_workflow(connection, workflow)
                        if outcome == 'new':
                            record_artifact_version(connection, artifact_type=ArtifactType.TEST_WORKFLOW.value,
                                                    artifact_id=workflow.id, version=1, snapshot=workflow.snapshot(),
                                                    origin=VersionOrigin.MIGRATION, created_by=MIGRATION_ACTOR,
                                                    created_at=utc_now(), change_summary='Migrado desde la v1')
                        targets = [(ArtifactType.TEST_SPECIFICATION.value, specification.id, specification.version)] \
                            if specification else []
                        set_outgoing_links(connection, project_id=workflow.project_id, link_type=LinkType.IMPLEMENTS,
                                           source_type=ArtifactType.TEST_WORKFLOW.value, source_id=workflow.id,
                                           source_version=workflow.version, targets=targets, by=MIGRATION_ACTOR,
                                           at=utc_now(), origin=LinkOrigin.MIGRATED)
                except Exception as exc:   # D3: reported, never silently dropped
                    report['rejected'].append({'id': item.get('id'), 'name': item.get('name'), 'reason': str(exc)})
                    continue
                report[outcome] += 1
                report['implementing'] += bool(specification)
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def migrate_suites(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 suites (`suite_groups`) -> test_design (E6.3c-1): each one is a TestSuite with the same id."""
    report = {'context': 'suites', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0, 'updated': 0,
              'unchanged': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('suite_groups')
    report['total'] = len(rows)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item, created in _created_in_order(rows):
                try:
                    with connection.begin_nested():
                        if projects.get_project(connection, item.get('project_id') or '') is None:
                            raise ValueError('El proyecto de la suite no existe en la base nueva')
                        parts = core.suite_parts(item)
                        policy = parts['on_failure'] if parts['on_failure'] in ('CONTINUE', 'STOP') else 'CONTINUE'
                        at = _timestamp(item.get('updated_at')) or created
                        suite = test_design.TestSuite(
                            id=item['id'], project_id=item['project_id'], title=(parts['title'] or 'Suite')[:250],
                            version=1, environment_id=parts['environment_id'],
                            on_failure=test_design.SuitePolicy(policy),
                            members=test_design.clean_suite_members(parts['members']), attributes=parts['attributes'],
                            created_by=MIGRATION_ACTOR, created_at=created, updated_by=MIGRATION_ACTOR,
                            updated_at=max(at, created))
                        outcome = test_design.migrate_suite(connection, suite)
                        if outcome == 'new':
                            record_artifact_version(connection, artifact_type=ArtifactType.TEST_SUITE.value,
                                                    artifact_id=suite.id, version=1, snapshot=suite.snapshot(),
                                                    origin=VersionOrigin.MIGRATION, created_by=MIGRATION_ACTOR,
                                                    created_at=utc_now(), change_summary='Migrado desde la v1')
                except Exception as exc:
                    report['rejected'].append({'id': item.get('id'), 'name': item.get('name'), 'reason': str(exc)})
                    continue
                report[outcome] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def migrate_schedules(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 schedules -> execution (E6.3c-2): each one is a Schedule with the same id, for the workflow of its flow."""
    report = {'context': 'schedules', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('schedules')
    report['total'] = len(rows)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item, created in _created_in_order(rows):
                try:
                    with connection.begin_nested():
                        if projects.get_project(connection, item.get('project_id') or '') is None:
                            raise ValueError('El proyecto de la programación no existe en la base nueva')
                        if materialization.get_workflow(connection, item.get('suite_id') or '') is None:
                            raise ValueError('El flujo programado no existe en la base nueva')
                        parts = core.schedule_parts(item)
                        at = _timestamp(item.get('updated_at')) or created
                        schedule = execution.Schedule(
                            id=item['id'], project_id=item['project_id'], workflow_id=parts['workflow_id'],
                            frequency=execution.Frequency(parts['frequency']), time=parts['time'],
                            weekday=parts['weekday'], run_at=parts['run_at'],
                            interval_minutes=parts['interval_minutes'], timezone=parts['timezone'],
                            enabled=parts['enabled'], missed_policy=execution.MissedPolicy(parts['missed_policy']),
                            next_run_at=parts['next_run_at'], last_trigger_at=parts['last_trigger_at'],
                            last_missed_at=parts['last_missed_at'], last_outcome=parts['last_outcome'][:255],
                            attributes=parts['attributes'], created_by=MIGRATION_ACTOR, created_at=created,
                            updated_by=MIGRATION_ACTOR, updated_at=max(at, created))
                        outcome = execution.migrate_schedule(connection, schedule)
                except Exception as exc:
                    report['rejected'].append({'id': item.get('id'), 'reason': str(exc)})
                    continue
                report[outcome] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def _history_owner() -> tuple[str, str | None]:
    """The v1 history knows only the OS user; with a single registered user, it is theirs."""
    users = [u for u in _v1_rows('users') if u.get('id')]
    if len(users) == 1:
        return users[0]['id'], None
    return 'v1-local', 'Con 0 o varios usuarios registrados, el historial migrado queda del usuario local (v1)'


def migrate_lab_history(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 lab_history -> exploration (E6.2b-2a): each entry is a record, with the same id, of its owner's personal
    HTTP session in its environment's project, or of the loose one (without project) when it has none."""
    report = {'context': 'lab_history', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'rejected': [], 'notes': []}
    rows = sorted(_v1_rows('lab_history'), key=lambda e: e.get('at') or '')
    report['total'] = len(rows)
    owner, note = _history_owner()
    if note and rows:
        report['notes'].append(note)
    environments = {e['id']: e for e in _v1_rows('environments') if e.get('id')}
    grouped: dict[str | None, list] = {}
    with current.engine.connect() as connection:
        transaction = connection.begin()
        known = {}

        def project_of(entry):
            env = environments.get((entry.get('draft') or {}).get('env_id') or '')
            project_id = (env or {}).get('project_id')
            if project_id not in known:
                known[project_id] = bool(project_id) and projects.get_project(connection, project_id) is not None
            return project_id if known[project_id] else None

        for entry in rows:
            at = _timestamp(entry.get('at'))
            if not entry.get('id') or at is None or not isinstance(entry.get('draft'), dict):
                report['rejected'].append({'id': entry.get('id'), 'reason': 'Entrada de historial incompleta'})
                continue
            grouped.setdefault(project_of(entry), []).append((entry, at))
        try:
            for project_id, entries in grouped.items():
                session_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'ltw-lab-history:{owner}:{project_id or ""}'))
                session = exploration.ExplorationSession(
                    id=session_id, owner_id=owner, project_id=project_id, kind=exploration.SessionKind.HTTP,
                    started_at=entries[0][1], last_activity_at=entries[-1][1])
                records = []
                for position, (entry, at) in enumerate(entries, start=1):
                    result = entry.get('result') or {}
                    records.append(exploration.ExplorationRecord(
                        id=entry['id'], session_id=session_id, position=position, occurred_at=at,
                        request=entry['draft'], starred=bool(entry.get('starred')),
                        response=exploration.trim_response({k: result.get(k) for k in ('headers', 'body', 'size',
                                                                                         'assertions')
                                                            if k in result}),
                        summary={'key': entry.get('key'), 'name': entry.get('name') or '',
                                 'author': entry.get('author') or '', 'resolved_url': entry.get('resolved_url'),
                                 **{k: result.get(k) for k in ('status', 'http_status', 'duration_ms', 'error')}}))
                existing = {r.id for r in records if exploration.get_record(connection, r.id) is not None}
                exploration.migrate_session(connection, session, records)
                report['updated'] += len(existing)
                report['new'] += len(records) - len(existing)
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def _integration_connector(item: dict) -> tuple[str, str, dict, str | None]:
    """(connector key, provider, settings, endpoint) of a v1 integration: the same organization or site and secret
    is one connector of the installation."""
    config = item.get('config') or {}
    if item.get('platform') == 'jira':
        settings = {'site_url': (config.get('site_url') or '').rstrip('/'), 'email': config.get('email') or ''}
        key = f'jira:{settings["site_url"]}:{settings["email"]}:{config.get("secret") or ""}'
        return key, 'jira', settings, None
    settings = {'organization': config.get('organization') or ''}
    return f'azdo:{settings["organization"]}:{config.get("secret") or ""}', 'azure_devops', settings, None


def migrate_integrations(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 integrations -> governance (E6.4b): each organization or site with its secret is one connector of the
    installation, authorized for it (without letting evidence out: the person decides); each v1 integration is that
    project's policy, the project's defect destination when it names the tracker's project (Azure DevOps)."""
    report = {'context': 'integrations', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'rejected': [], 'notes': []}
    rows = _v1_rows('integrations')
    report['total'] = len(rows)
    groups: dict[str, list] = {}
    for item in rows:
        if not item.get('id') or item.get('platform') not in ('jira', 'azdo'):
            report['rejected'].append({'id': item.get('id'), 'reason': 'Integración incompleta o de plataforma desconocida'})
            continue
        groups.setdefault(_integration_connector(item)[0], []).append(item)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for key, items in groups.items():
                first = items[0]
                _, provider, settings, endpoint = _integration_connector(first)
                at = _timestamp(first.get('updated_at')) or utc_now()
                connector = governance.Connector(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, f'ltw-connector:{key}')),
                    kind=governance.ConnectorKind.ISSUE_TRACKER, provider=provider, name=first.get('name') or provider,
                    is_local=False, endpoint=endpoint, secret_ref=(first.get('config') or {}).get('secret') or None,
                    settings=settings, created_by=MIGRATION_ACTOR, created_at=at, updated_by=MIGRATION_ACTOR,
                    updated_at=at)
                policies = [governance.ConnectivityPolicy(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, f'ltw-connector-installation:{connector.id}')),
                    connector_id=connector.id, scope=governance.PolicyScope.INSTALLATION, allowed=True,
                    updated_by=MIGRATION_ACTOR, updated_at=at)]
                destined = set()
                for item in items:
                    project_id = item.get('project_id')
                    if not project_id or projects.get_project(connection, project_id) is None:
                        report['rejected'].append({'id': item['id'], 'reason': 'El proyecto de la integración no '
                                                                               'existe en la base nueva'})
                        continue
                    target = ((item.get('config') or {}).get('project') or '').strip()
                    destination = bool(target) and project_id not in destined
                    destined.add(project_id) if destination else None
                    policies.append(governance.ConnectivityPolicy(
                        id=item['id'], connector_id=connector.id, scope=governance.PolicyScope.PROJECT,
                        project_id=project_id, allowed=True, data_policy=governance.DataPolicy(frozenset({'evidence'})),
                        settings={'defect_destination': destination, 'target': target, 'work_item_type': 'Bug'},
                        updated_by=MIGRATION_ACTOR, updated_at=_timestamp(item.get('updated_at')) or at))
                    if provider == 'jira':
                        report['notes'].append(f'«{item.get("name")}» (Jira): elige la clave del proyecto destino de '
                                               'los defectos en Integraciones')
                if len(policies) == 1:
                    continue      # none of its integrations has a project here: no connector without use
                try:
                    with connection.begin_nested():
                        outcome = governance.migrate_connector(connection, connector, policies)
                except Exception as exc:
                    report['rejected'].extend({'id': i['id'], 'reason': str(exc)} for i in items)
                    continue
                report[outcome] += 1
            if rows:
                report['notes'].append('Los conectores migrados no dejan salir la evidencia hasta que la instalación '
                                       'lo autorice en Integraciones')
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def _migrate_config(current: Runtime, *, apply: bool, context: str, tables: tuple[str, ...], insert) -> dict:
    """The v1 rows of `tables` into the new database with the same ids; an id already there is left as it is."""
    report = {'context': context, 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'rejected': [], 'notes': []}
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for table in tables:
                rows = _v1_rows(table)
                report['total'] += len(rows)
                for item, created in _created_in_order(rows):
                    try:
                        with connection.begin_nested():
                            if projects.get_project(connection, item.get('project_id') or '') is None:
                                raise ValueError('Su proyecto no existe en la base nueva')
                            outcome = insert(connection, table, item, created)
                    except Exception as exc:
                        report['rejected'].append({'table': table, 'id': item.get('id'), 'reason': str(exc)})
                        continue
                    report[outcome] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def _insert_item(connection, table, item, created) -> str:
    if test_items.get_item(connection, item['id']) is not None:
        return 'unchanged'
    parts = core.item_parts(item)
    at = max(_timestamp(item.get('updated_at')) or created, created)
    test_items.create_item(connection, project_id=item['project_id'], kind=test_items.TestItemKind(core.ITEM_KINDS[table]),
                           name=parts['name'] or '(sin nombre)', by=MIGRATION_ACTOR, at=at, id=item['id'],
                           description=parts['description'], definition=parts['definition'])
    return 'new'


def _insert_environment(connection, table, item, created) -> str:
    if execution.get_environment(connection, item['id']) is not None:
        return 'unchanged'
    parts = core.environment_parts(item)
    at = max(_timestamp(item.get('updated_at')) or created, created)
    execution.create_environment(connection, project_id=item['project_id'], by=MIGRATION_ACTOR, at=at, id=item['id'],
                                 **dict(parts, name=parts['name'] or '(sin nombre)'))
    return 'new'


def migrate_test_items(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 modules (`module_groups`) and components (`modules`) -> test_items (CR-5/CR-6): SYSTEM and COMPONENT
    items with the same ids; everything else the v1 record carried stays in `definition`."""
    return _migrate_config(current, apply=apply, context='test_items', tables=('module_groups', 'modules'),
                           insert=_insert_item)


def migrate_environments(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 environments -> execution (CR-7): an Environment with the same id; the rest of the record in `attributes`."""
    return _migrate_config(current, apply=apply, context='environments', tables=('environments',),
                           insert=_insert_environment)


def _insert_feature(connection, table, item, created) -> str:
    if projects.get_feature(connection, item['id']) is not None:
        return 'unchanged'
    at = max(_timestamp(item.get('updated_at')) or created, created)
    projects.create_feature(connection, project_id=item['project_id'], feature_id=item['id'], by=MIGRATION_ACTOR, at=at,
                            **core.feature_parts(item))
    return 'new'


def migrate_features(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 features -> projects (CR-12): a Feature with the same id."""
    return _migrate_config(current, apply=apply, context='features', tables=('features',), insert=_insert_feature)


def _insert_observed(connection, table, item, created) -> str:
    if item['id'] in {found.id for found in (exploration.list_taps if table == 'taps' else exploration.list_interfaces)(connection)}:
        return 'unchanged'
    at = max(_timestamp(item.get('updated_at')) or created, created)
    if table == 'taps':
        exploration.create_tap(connection, project_id=item['project_id'], tap_id=item['id'], by=MIGRATION_ACTOR, at=at,
                               name=item.get('name') or '', company=item.get('company') or '', owner=item.get('owner') or '',
                               listen_port=int(item.get('listen_port') or 0), target=item.get('target') or '',
                               test_item_id=item.get('module_id') or None)
    else:
        exploration.migrate_interface(connection, {k: v for k, v in item.items() if k != 'updated_at'}, created_by=MIGRATION_ACTOR,
                                      created_at=at, updated_by=MIGRATION_ACTOR, updated_at=at)
    return 'new'


def migrate_observer(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 taps and observed interfaces -> exploration (CR-16), with the same ids."""
    return _migrate_config(current, apply=apply, context='observer', tables=('taps', 'interfaces'), insert=_insert_observed)


def _insert_tree(connection, item, created) -> str:
    if not item.get('case_id') or exploration.conversation_of(connection, item['case_id']) is not None:
        return 'unchanged'
    if projects.get_project(connection, item.get('project_id') or '') is None:
        raise ValueError('Su proyecto no existe en la base nueva')
    at = max(_timestamp(item.get('updated_at')) or created, created)
    exploration.migrate_conversation(connection, exploration.ConversationExploration(
        id=item['id'], project_id=item['project_id'], implementation_id=item['case_id'], instructions=item.get('instructions') or '',
        data_goals=tuple(str(g) for g in item.get('data_goals') or ()), nodes=exploration.nodes_of_tree(item.get('root') or {}),
        created_by=MIGRATION_ACTOR, created_at=at, updated_by=MIGRATION_ACTOR, updated_at=at))
    return 'new'


def _insert_account(connection, item, created) -> str:
    windows = item.get('auth_method') == 'windows'
    at = _timestamp(item.get('created_at')) or created
    return 'new' if governance.put_account(connection, governance.Account(
        id=item['id'], first_name=item.get('first_name') or '', last_name=item.get('last_name') or '', email=item.get('email') or '',
        sign_in=governance.SignIn.WINDOWS if windows else governance.SignIn.PASSWORD,
        password_hash=None if windows else item.get('password_hash'), windows_username=item.get('windows_username') if windows else None,
        created_by=MIGRATION_ACTOR, created_at=at, updated_by=MIGRATION_ACTOR, updated_at=at)) else 'unchanged'


ACTIVE_PROJECT = 'active_project_id'     # the v1 shared one; now each person has theirs


def _insert_setting(connection, item, created) -> str:
    if item['id'] == ACTIVE_PROJECT:
        for person in ('v1-local', *(a.id for a in governance.accounts(connection))):
            governance.put_setting(connection, f'{ACTIVE_PROJECT}:{person}', item.get('value'), by=MIGRATION_ACTOR, at=created)
        return 'new'
    if governance.get_setting(connection, item['id']) is not None:
        return 'unchanged'
    governance.put_setting(connection, item['id'], item.get('value'), by=MIGRATION_ACTOR, at=created)
    return 'new'


_RECORDS = (('exploration_trees', _insert_tree), ('users', _insert_account), ('settings', _insert_setting))


def migrate_records(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """The v1 exploration trees, accounts and settings (CR-15, CR-27), each one where it belongs in the v2, with the same id."""
    report = {'context': 'records', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'rejected': [], 'notes': [], 'sequences_apart': True,
              'datasets_apart': True, 'models_apart': True}
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for table, insert in _RECORDS:
                rows = [r for r in _v1_rows(table) if r.get('id') not in APART]   # {{seq}}: migrate_sequences; the model: migrate_models
                report['total'] += len(rows)
                for item, created in _created_in_order(rows):
                    try:
                        with connection.begin_nested():
                            if not item.get('id'):
                                raise ValueError('Sin identificador')
                            outcome = insert(connection, item, created)
                    except Exception as exc:
                        report['rejected'].append({'table': table, 'id': item.get('id'), 'reason': str(exc)})
                        continue
                    report[outcome] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


def _insert_dataset(connection, table, item, created) -> str:
    if item['id'] in {d.id for d in execution.list_datasets(connection)}:
        return 'unchanged'
    execution.create_dataset(connection, project_id=item['project_id'], dataset_id=item['id'], name=item.get('name') or '',
                             columns=item.get('columns') or [], rows=[{'values': r} for r in item.get('rows') or []],
                             by=MIGRATION_ACTOR, at=created)
    return 'new'


def migrate_datasets(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 datasets -> execution (CR-19), with the same ids. An installation whose records were already migrated with
    them has them since the database's own migration 0022."""
    apart = bool((previous or {}).get('records', {}).get('datasets_apart'))
    return _migrate_config(current, apply=apply, context='datasets', tables=('datasets',) if apart else (),
                           insert=_insert_dataset)


OLD_MODEL, OLD_ACTIVE_MODEL = 'llm_config', 'llm_active_profile'   # the v1 connection to the AI model, and whose it was


def migrate_models(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 model profiles -> governance (CR-25): each one a connector of kind MODEL with the same id, let out to the cloud
    as it was, and the one in use. An installation whose records were already migrated with them has them since the
    database's own migration 0023."""
    report = {'context': 'models', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0, 'updated': 0,
              'unchanged': 0, 'rejected': [], 'notes': []}
    if not (previous or {}).get('records', {}).get('models_apart'):
        return report
    rows = _v1_rows('llm_profiles')
    settings = {r['id']: r.get('value') for r in _v1_rows('settings') if r.get('id') in (OLD_MODEL, OLD_ACTIVE_MODEL)}
    active = settings.get(OLD_ACTIVE_MODEL)
    connection_of = settings.get(OLD_MODEL) or {}
    if active not in {r.get('id') for r in rows}:
        active = None
        if connection_of.get('base_url') and connection_of.get('model'):      # a connection that was never registered
            active = str(uuid.uuid4())
            rows.append({**connection_of, 'id': active, 'name': connection_of['model'], 'secret_ref': 'LTW_LLM_API_KEY'})
    report['total'] = len(rows)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for item in rows:
                try:
                    with connection.begin_nested():
                        governance.save_model(
                            connection, model_id=item['id'], name=item.get('name') or '', provider=item.get('preset') or 'custom',
                            endpoint=item.get('base_url') or '', protocol=item.get('protocol') or 'openai',
                            model=item.get('model') or '', auth=item.get('auth') or 'none', timeout=item.get('timeout') or 120,
                            allow_cloud=bool(item.get('allow_cloud')), secret_ref=item.get('secret_ref'), by=MIGRATION_ACTOR,
                            at=_timestamp(item.get('updated_at')) or utc_now())
                except Exception as exc:
                    report['rejected'].append({'id': item.get('id'), 'reason': str(exc)})
                    continue
                report['new'] += 1
            if active and governance.find_model(connection, active):
                governance.use_model(connection, active, by=MIGRATION_ACTOR, at=utc_now())
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


_SUBJECT = {'user_story': governance.ThreadSubject.REQUIREMENT, 'test_case_spec': governance.ThreadSubject.TEST_SPECIFICATION,
            'chat': governance.ThreadSubject.TEST_IMPLEMENTATION}


def _assistant_threads() -> dict[str, dict]:
    """{`kind:id`: {enabled, turns, updated_at}}, from the files where they were kept."""
    found, database = {}, core.ROOT / 'assistant_memory.sqlite3'
    for path in sorted((core.ROOT / 'assistant_memory').glob('*.json')):
        record = json.loads(path.read_text(encoding='utf-8'))
        found[record.get('id') or path.stem] = record
    if database.is_file():
        with contextlib.closing(sqlite3.connect(database)) as con:
            for key, payload in con.execute('SELECT id, payload FROM threads').fetchall():
                found.setdefault(key, json.loads(payload))
    return found


def migrate_assistant(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """What was talked about with the AI assistant -> governance (CR-29), as the local user's: the files did not say whose
    it was. What was about something never saved, or already gone, stays behind."""
    report = {'context': 'assistant', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0, 'updated': 0,
              'unchanged': 0, 'rejected': [], 'notes': []}
    read = {governance.ThreadSubject.REQUIREMENT: requirements.get_requirement,
            governance.ThreadSubject.TEST_SPECIFICATION: test_design.get_specification,
            governance.ThreadSubject.TEST_IMPLEMENTATION: materialization.get_implementation}
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            for key, record in _assistant_threads().items():
                report['total'] += 1
                kind, _, subject_id = key.partition(':')
                subject_type = _SUBJECT.get(kind)
                subject = read[subject_type](connection, subject_id) if subject_type else None
                if subject is None:
                    report['notes'].append(f'{key}: ya no existe')
                    continue
                try:
                    with connection.begin_nested():
                        governance.remember_thread(connection, owner_id='v1-local', project_id=subject.project_id,
                                                   subject_type=subject_type, subject_id=subject.id,
                                                   remembers=bool(record.get('enabled', True)), turns=record.get('turns') or [],
                                                   at=_timestamp(record.get('updated_at')) or utc_now())
                except Exception as exc:
                    report['rejected'].append({'id': key, 'reason': str(exc)})
                    continue
                report['new'] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


SEQUENCE_SETTING = 'variable_sequence'   # the v1 {{seq}}
APART = (SEQUENCE_SETTING, OLD_MODEL, OLD_ACTIVE_MODEL)


def migrate_sequences(current: Runtime, *, apply: bool, previous: dict | None = None) -> dict:
    """v1 sequences -> projects (CR-18): {{seq}} is the installation's; a {{seq:name}} goes, where it was left, to the
    projects whose tests or flows use it, or to all of them when none does. An installation whose records were already
    migrated with them has them since the database's own migration 0021."""
    report = {'context': 'sequences', 'applied': apply, 'at': utc_now().isoformat(), 'total': 0, 'new': 0,
              'updated': 0, 'unchanged': 0, 'rejected': [], 'notes': []}
    if not (previous or {}).get('records', {}).get('sequences_apart'):
        return report
    named, seq = _v1_rows('sequences'), [s for s in _v1_rows('settings') if s.get('id') == SEQUENCE_SETTING]
    report['total'] = len(named) + len(seq)
    with current.engine.connect() as connection:
        transaction = connection.begin()
        try:
            used = {p.id: repr([materialization.list_implementations(connection, p.id),
                                materialization.list_workflows(connection, p.id)]).replace(' ', '')
                    for p in projects.list_projects(connection)} if named else {}
            for item in named + seq:
                value, at = max(int(item.get('value') or 0) + 1, 0), _timestamp(item.get('updated_at')) or utc_now()
                try:
                    with connection.begin_nested():
                        if item['id'] == SEQUENCE_SETTING:
                            projects.set_installation_sequence(connection, value, by=MIGRATION_ACTOR, at=at)
                        else:
                            token = '{{seq:' + item['id'] + '}}'
                            for project_id in [p for p, text in used.items() if token in text] or list(used):
                                projects.create_sequence(connection, project_id=project_id, name=item['id'],
                                                         next_value=value, by=MIGRATION_ACTOR, at=at)
                except Exception as exc:
                    report['rejected'].append({'table': 'sequences', 'id': item['id'], 'reason': str(exc)})
                    continue
                report['new'] += 1
            transaction.commit() if apply else transaction.rollback()
        except Exception:
            transaction.rollback()
            raise
    return report


CONTEXTS = [('projects', migrate_projects), ('features', migrate_features), ('records', migrate_records), ('datasets', migrate_datasets), ('models', migrate_models), ('observer', migrate_observer), ('test_items', migrate_test_items),
            ('environments', migrate_environments), ('schemas', migrate_schemas), ('documents', migrate_documents),
            ('requirements', migrate_requirements), ('specifications', migrate_specifications),
            ('implementations', migrate_implementations), ('cases', migrate_cases),
            ('workflows', migrate_workflows), ('sequences', migrate_sequences), ('suites', migrate_suites), ('schedules', migrate_schedules),
            ('runs', migrate_runs), ('lab_history', migrate_lab_history), ('integrations', migrate_integrations), ('assistant', migrate_assistant)]


if __name__ == '__main__':
    from feid_quality.bootstrap.runtime import build_runtime
    from feid_quality.platform.persistence.engine import memory_url
    wanted = sys.argv[1:] or [name for name, _ in CONTEXTS]
    preview = build_runtime(memory_url())   # simulating never touches the real new database
    done = {}
    for name, migrate in CONTEXTS:
        # Every context is applied to the in-memory preview, so the later ones find what they reference.
        report = done[name] = migrate(preview, apply=True, previous=done)
        if name in wanted:
            report['applied'] = False   # nothing reached the real new database
            print(json.dumps(report, indent=2, ensure_ascii=False))
