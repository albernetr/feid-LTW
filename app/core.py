"""Portable workspace storage, import, assertions and HTTP execution."""
import contextlib
import copy
import csv
import datetime as dt
import hashlib
import hmac
import io
import json
import os
import random
import re
import secrets as secrets_module
import shutil
import socket
import sqlite3
import ssl
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse, urljoin
import httpx
from feid_quality.platform.config.data_dir import resolve_data_dir
from feid_quality.platform.http.client import http_client as _platform_http_client
from feid_quality.platform.persistence.location import on_network_drive as _platform_on_network_drive
from feid_quality.modules.representation.application import rendering
from feid_quality.entrypoints.web.representation.designer.nodes import (  # moved: the Designer's editing format (E5.4)
    CUSTOM_FIELD_TYPE_LABELS, CUSTOM_FIELD_TYPES, CUSTOM_FIELD_TYPES_WITH_OPTIONS, KNOWN_FIELDS_BY_APPLIES_TO,
    LAYOUT_NODE_KINDS, _clean_layout_node, _clean_layout_region, _clean_manual_example, _clean_table_example,
    KNOWN_REPORT_FIELDS, KNOWN_STORY_FIELDS, KNOWN_TEST_CASE_FIELDS, REPORT_LAYOUT_APPLIES_TO, REPORT_LAYOUT_KINDS,
    _clean_template_body, _clean_template_node, _slugify_field_key, custom_field_type_catalog, iter_template_fields,
    normalize_template_body, template_field_keys)
from feid_quality.platform.secrets.store import SecretStore
from feid_quality.modules.execution import api as _execution   # the engine and its rules (E6.3a)
from feid_quality.modules.materialization.api import ASSERTION_TYPES, assertion_problem
import yaml
from . import azure_sql_backend

VERSION = '1.0.0'
LEGACY_ROOT = Path.home() / '.local_test_workspace'


def _httpx_client(**kwargs):
    """Moved to feid_quality.platform.http (ADR-0004, M3). Kept under this name: callers and tests patch it."""
    return _platform_http_client(**kwargs)


def app_dir():
    """Folder of the package: next to the .exe when frozen, otherwise the project root."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_root():
    """Portable mode: data lives in <package>/data. TEST_WORKSPACE_HOME overrides; a read-only package falls back to the user profile.
    Same resolution rule as LTW 2.0 (feid_quality.platform.config.data_dir), with the v1's own values."""
    return resolve_data_dir(override_env='TEST_WORKSPACE_HOME', portable_dir=app_dir() / 'data', fallback=LEGACY_ROOT)


ROOT = default_root()
DB = ROOT / 'workspace.sqlite3'
ARTIFACTS = ROOT / 'evidence'

SECRET_SERVICE = 'local-test-workspace'
_SECRETS = SecretStore(SECRET_SERVICE)  # moved to feid_quality.platform.secrets (ADR-0004, M3)
SENSITIVE_HEADERS = _execution.SENSITIVE_HEADERS
SENSITIVE_NAME = re.compile(r'token|password|passwd|secret|key|authorization|cookie', re.I)
# 'categories'/'templates'/'regions' NO están acá -- tienen su propio esquema tipado (columnas reales, no el
# (id, payload) genérico), ver app/infrastructure/sqlite_repositories.py -- `initialize()` ya no las toca.
# 'projects' (E4.1) and 'user_stories' (E4.2) moved to the new database: portable (PORTABLE_TABLES), no longer v1 tables.
TABLES = ('module_groups', 'modules', 'environments', 'features', 'datasets', 'integrations')
# 'test_case_specs' moved too (E6.1); how its steps are carried out lives in materialization (E6.2a), and so do the
# standalone executable cases, 'cases' (E6.2b): each one is a TestImplementation with the same id.
# Flows ('suites') and suites ('suite_groups') moved too (E6.3c-1): TestWorkflow and TestSuite with the same ids.
PORTABLE_TABLES = ('projects',) + TABLES[:3] + ('cases', 'features', 'suites', 'schedules', 'datasets', 'suite_groups',
                                               'integrations', 'user_stories', 'test_case_specs')
ALL_TABLES = TABLES + ('suites', 'suite_groups', 'schedules', 'settings', 'runs', 'taps', 'interfaces', 'lab_history', 'llm_profiles', 'sequences', 'users', 'exploration_trees')
UUID_RE = re.compile(r'^[0-9a-fA-F-]{8,64}$')


def migrate_legacy_data():
    """One-time, non-destructive copy of a pre-1.0 workspace (~/.local_test_workspace) into the package data folder."""
    legacy_db = LEGACY_ROOT / 'workspace.sqlite3'
    if ROOT == LEGACY_ROOT or DB.exists() or not legacy_db.exists() or os.environ.get('TEST_WORKSPACE_HOME'):
        return False
    ROOT.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(legacy_db)) as source, contextlib.closing(sqlite3.connect(DB)) as target:
        source.backup(target)  # consistent copy even if WAL is active
    evidence = LEGACY_ROOT / 'evidence'
    if evidence.is_dir() and not ARTIFACTS.exists():
        shutil.copytree(evidence, ARTIFACTS)
    return True


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def uid():
    return str(uuid.uuid4())


# --------------------------------------------------------------------------- storage

class ConflictError(ValueError):
    """Someone else saved the record after it was loaded (shared database)."""


_UNSET = object()


on_network_drive = _platform_on_network_drive  # moved to feid_quality.platform.persistence (ADR-0004, M3); tests patch it here


@contextlib.contextmanager
def _open(**kwargs):
    """Connection that waits for other writers (no 'database is locked') and is always closed:
    sqlite3's own context manager only commits, and a lingering handle blocks other people sharing the file."""
    con = sqlite3.connect(DB, timeout=30, **kwargs)
    try:
        with con:
            yield con
    finally:
        con.close()




def initialize():
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    if azure_sql_backend.enabled():
        azure_sql_backend.initialize(ALL_TABLES)
        key = 'azure'
    else:
        ROOT.mkdir(parents=True, exist_ok=True)
        with _open() as con:
            con.execute('PRAGMA journal_mode=' + ('DELETE' if on_network_drive(DB) else 'WAL'))
            for table in ALL_TABLES:
                con.execute(f'CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        key = str(DB)


def reset_workspace(remove_evidence=True):
    """Wipes the current workspace (database and, by default, evidence/): irreversible, meant for
    "start from zero". Secrets in the OS credential manager are untouched; they are not tied to this database."""
    if azure_sql_backend.enabled():
        raise ValueError('Reiniciar el workspace no está disponible con el backend Azure SQL: '
                          'borra las tablas a mano en el servidor si realmente quieres empezar de cero.')
    for suffix in ('', '-wal', '-shm', '-journal'):
        path = Path(str(DB) + suffix)
        if path.exists():
            try:
                path.unlink()
            except OSError as exc:
                raise ValueError(
                    f'No se pudo borrar «{path.name}»: está en uso. Cierra el scheduler (scheduler.bat) y '
                    'cualquier otra ventana o proceso de la aplicación, y vuelve a intentar.') from exc
    _v2().forget()   # the new database (projects…) is part of "start from zero" too
    for name in ('feid_quality.sqlite3', 'feid_quality.sqlite3-wal', 'feid_quality.sqlite3-shm',
                 'feid_quality.sqlite3-journal', 'feid_quality_migrations.json'):
        path = ROOT / name
        if path.exists():
            try:
                path.unlink()
            except OSError as exc:
                raise ValueError(f'No se pudo borrar «{path.name}»: está en uso. Cierra cualquier otra ventana o '
                                 'proceso de la aplicación, y vuelve a intentar.') from exc
    if remove_evidence and ARTIFACTS.exists():
        shutil.rmtree(ARTIFACTS, ignore_errors=True)
    initialize()


MOVED_TABLES = {'projects': 'get_project / list_projects / create_project',
                'user_stories': 'get_story / list_stories / create_user_story',
                'test_case_specs': 'get_test_case_spec / list_test_case_specs / create_test_case_spec',
                'cases': "get('cases') / save('cases') / delete('cases'), outside a v1 transaction",
                'runs': "get('runs') / save('runs') / delete('runs'), outside a v1 transaction",
                'suites': "get('suites') / save('suites') / delete('suites'), outside a v1 transaction",
                'suite_groups': "get('suite_groups') / save('suite_groups') / delete('suite_groups'), outside a v1 transaction",
                'schedules': "get('schedules') / save('schedules') / delete('schedules'), outside a v1 transaction",
                'lab_history': 'workspace.list_history / record_history / toggle_star (exploration)',
                'integrations': "get('integrations') / list_project_items('integrations') (governance connectors)",
                'module_groups': "get('module_groups') / save('module_groups') / delete('module_groups') (test_items)",
                'modules': "get('modules') / save('modules') / delete('modules') (test_items)",
                'environments': "get('environments') / save('environments') / delete('environments') (execution)",
                'features': "get('features') / save('features') / delete('features') (projects)",
                'sequences': "get('sequences') / save('sequences') / delete('sequences') (projects)",
                'datasets': "get('datasets') / save('datasets') / delete('datasets') (execution)",
                'taps': "get('taps') / save('taps') / delete('taps') (exploration)",
                'interfaces': "get('interfaces') / save('interfaces') / delete('interfaces') (exploration)",
                'exploration_trees': "get('exploration_trees') / save('exploration_trees') / delete('exploration_trees') (exploration)",
                'llm_profiles': "get('llm_profiles') / save('llm_profiles') / delete('llm_profiles') (governance)",
                'users': "get('users') / save('users') / delete('users') (governance)",
                'settings': "get('settings') / save('settings') / delete('settings') (governance)"}


def _not_moved(table):
    """A table whose context moved to the new database must never be read or written here again (D7)."""
    if table in MOVED_TABLES:
        raise RuntimeError(f'«{table}» vive en la base nueva; usa core.{MOVED_TABLES[table]}')


def list_items(table):
    if table == 'cases':
        return _list_cases()
    if table == 'runs':
        return _list_runs()
    if table == 'suites':
        return _list_workflows()
    if table == 'suite_groups':
        return _list_suites()
    if table == 'schedules':
        return _list_schedules()
    if table == 'integrations':
        return _list_integrations()
    if table in V2_CONFIG_TABLES:
        return _list_config(table)
    if table in V2_RECORDS:
        return _list_records(table)
    _not_moved(table)
    initialize()
    if azure_sql_backend.enabled():
        return [json.loads(payload) for payload in azure_sql_backend.list_items(table)]
    with _open() as con:
        return [json.loads(row[0]) for row in con.execute(f'SELECT payload FROM {table} ORDER BY rowid DESC')]


def list_project_items(table, project_id):
    """Items of the project; without a project (None) every item is returned. Report and preview code picks the
    table by artifact type, so the moved user stories are answered here from the new database."""
    if table == 'user_stories':
        return list_stories(project_id)
    if table == 'test_case_specs':
        return list_test_case_specs(project_id)
    if table == 'cases':
        return _list_cases(project_id)
    if table == 'runs':
        return _list_runs(project_id)
    if table == 'suites':
        return _list_workflows(project_id)
    if table == 'suite_groups':
        return _list_suites(project_id)
    if table == 'schedules':
        return _list_schedules(project_id)
    if table == 'integrations':
        return _list_integrations(project_id)
    if table in V2_CONFIG_TABLES:
        return _list_config(table, project_id)
    if table in V2_RECORDS:
        return _list_records(table, project_id) if V2_RECORDS[table][4] or project_id is None else \
            [i for i in _list_records(table) if i.get('project_id') == project_id]
    items = list_items(table)
    if project_id is None:
        return items
    return [item for item in items if item.get('project_id') == project_id]


def get(table, identifier):
    if table == 'cases':
        return _get_case(identifier)
    if table == 'runs':
        return _get_run(identifier)
    if table == 'suites':
        found = _workflow_of(identifier)
        return _workflow_dict(found) if found else None
    if table == 'suite_groups':
        found = _suite_of(identifier)
        return _suite_dict(found) if found else None
    if table == 'schedules':
        found = _schedule_of(identifier)
        return _schedule_dict(found) if found else None
    if table == 'integrations':
        return _get_integration(identifier)
    if table in V2_CONFIG_TABLES:
        return _get_config(table, identifier)
    if table in V2_RECORDS:
        return _get_record(table, identifier)
    _not_moved(table)
    initialize()
    if azure_sql_backend.enabled():
        payload = azure_sql_backend.get(table, identifier)
        return json.loads(payload) if payload else None
    with _open() as con:
        row = con.execute(f'SELECT payload FROM {table} WHERE id=?', (identifier,)).fetchone()
    return json.loads(row[0]) if row else None


def save(table, item, expected_updated_at=_UNSET):
    """Insert or replace. With expected_updated_at the write is refused (ConflictError) if the stored record
    changed since it was loaded, so two people editing the same record cannot silently overwrite each other."""
    if table == 'cases':
        return _save_case(item, expected_updated_at)
    if table == 'runs':
        return _save_run(item)
    if table == 'suites':
        return _save_workflow(item, expected_updated_at)
    if table == 'suite_groups':
        return _save_suite_group(item, expected_updated_at)
    if table == 'schedules':
        return _save_schedule(item, expected_updated_at)
    if table == 'integrations':
        return _save_integration(item)
    if table in V2_CONFIG_TABLES:
        return _save_config(table, item, expected_updated_at)
    if table in V2_RECORDS:
        return _save_record(table, item, expected_updated_at)
    _not_moved(table)
    initialize()
    item = copy.deepcopy(item)
    item.setdefault('id', uid())
    if expected_updated_at is not _UNSET:
        with transaction() as con:
            row = con.execute(f'SELECT payload FROM {table} WHERE id=?', (item['id'],)).fetchone()
            stored = json.loads(row[0]).get('updated_at') if row else None
            if stored != expected_updated_at:
                raise ConflictError('Otra persona modificó este registro mientras lo editabas. Recarga la página y vuelve a aplicar tus cambios.')
            return save_in(con, table, item)
    item['updated_at'] = now()
    if azure_sql_backend.enabled():
        azure_sql_backend.save(table, item['id'], json.dumps(item, ensure_ascii=False))
        return item
    with _open() as con:
        con.execute(f'INSERT OR REPLACE INTO {table} VALUES (?,?)', (item['id'], json.dumps(item, ensure_ascii=False)))
    return item


def delete(table, identifier):
    if table == 'cases':
        return _delete_case(identifier)
    if table == 'runs':
        return _delete_run(identifier)
    if table == 'suites':
        return _delete_workflow(identifier)
    if table == 'suite_groups':
        return _delete_suite_group(identifier)
    if table == 'schedules':
        return _delete_schedule(identifier)
    if table == 'integrations':
        return _delete_integration(identifier)
    if table in V2_CONFIG_TABLES:
        return _delete_config(table, identifier)
    if table in V2_RECORDS:
        return _delete_record(table, identifier)
    _not_moved(table)
    initialize()
    if azure_sql_backend.enabled():
        azure_sql_backend.delete(table, identifier)
        return
    with _open() as con:
        con.execute(f'DELETE FROM {table} WHERE id=?', (identifier,))


@contextlib.contextmanager
def transaction():
    """Single transaction (SQLite or Azure SQL); any exception rolls everything back. Yields something that
    supports `.execute(sql, params).fetchone()/.fetchall()` either way — see azure_sql_backend.TransactionCursor
    for what makes that true on the Azure SQL side (it translates SQLite's `?` placeholders on the fly)."""
    initialize()
    if azure_sql_backend.enabled():
        con = azure_sql_backend.connect_for_transaction()
        try:
            yield azure_sql_backend.TransactionCursor(con)
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()
        return
    con = sqlite3.connect(DB, timeout=30, isolation_level=None)
    try:
        con.execute('BEGIN IMMEDIATE')
        yield con
        con.execute('COMMIT')
    except BaseException:
        con.execute('ROLLBACK')
        raise
    finally:
        con.close()


def save_in(con, table, item):
    _not_moved(table)
    item = copy.deepcopy(item)
    item.setdefault('id', uid())
    item['updated_at'] = now()
    payload = json.dumps(item, ensure_ascii=False)
    if azure_sql_backend.enabled():
        con.upsert(table, item['id'], payload)
    else:
        con.execute(f'INSERT OR REPLACE INTO {table} VALUES (?,?)', (item['id'], payload))
    return item


def get_setting(name, default=None):
    setting = get('settings', name)
    return setting.get('value', default) if setting else default


def set_setting(name, value):
    save('settings', {'id': name, 'value': value})


# --------------------------------------------------------------------------- projects
# Projects moved to feid_quality.modules.projects (E4.1, ADR-0004 M3): this section keeps the v1 names and the
# v1 dict shape for its callers; writes go through capabilities (v2_bridge.invoke), reads through the facade.
# The v1 `projects` table is no longer written: it is only the source of the one-time migration (D2).

V1_CODE_TYPES = {'user_story': 'REQUIREMENT', 'criterion': 'ACCEPTANCE_CRITERION', 'test_case': 'TEST_SPECIFICATION'}
_V2_CODE_TYPES = {v: k for k, v in V1_CODE_TYPES.items()}


def _v2():
    from . import v2_bridge   # lazy: v2_bridge imports this module
    return v2_bridge


def _project_dict(project, counters=()):
    """A projects.Project (or a capability's ProjectOut dict) in the shape the v1 has always used."""
    if isinstance(project, dict):
        data, counters = project, [(c['artifact_type'], c['prefix'], c['next_value']) for c in project['codes']]
        status, settings = data['lifecycle_status'], data['settings']
        created_at, updated_at = data['created_at'], data['updated_at']
    else:
        data = {'id': project.id, 'name': project.name, 'description': project.description, 'version': project.version}
        counters = [(c.artifact_type.value, c.prefix, c.next_value) for c in counters]
        status, settings = project.lifecycle_status.value, project.settings
        created_at, updated_at = project.created_at.isoformat(), project.updated_at.isoformat()
    item = {'id': data['id'], 'name': data['name'], 'description': data['description'], 'version': data['version'],
            'disabled': status == 'ARCHIVED', 'created_at': created_at, 'updated_at': updated_at,
            'id_prefixes': {_V2_CODE_TYPES[t]: prefix for t, prefix, _ in counters if t in _V2_CODE_TYPES},
            'id_counters': {_V2_CODE_TYPES[t]: n - 1 for t, _, n in counters if t in _V2_CODE_TYPES}}
    if settings.get('default_templates'):
        item['default_templates'] = dict(settings['default_templates'])
    return item


def get_project(project_id):
    """The project as a v1 dict, or None."""
    if not project_id:
        return None
    from feid_quality.modules.projects import api as projects
    with _v2().reading() as connection:
        project = projects.get_project(connection, project_id)
        return _project_dict(project, projects.code_counters(connection, project_id)) if project else None


def list_projects():
    """Every project as v1 dicts, newest first (the order list_items always had)."""
    from feid_quality.modules.projects import api as projects
    with _v2().reading() as connection:
        return [_project_dict(p, projects.code_counters(connection, p.id)) for p in projects.list_projects(connection)]


def find_project_by_name(name):
    from feid_quality.modules.projects import api as projects
    with _v2().reading() as connection:
        project = projects.find_project(connection, name or '')
        return _project_dict(project, projects.code_counters(connection, project.id)) if project else None


def get_active_project_id():
    return get_setting('active_project_id')


def set_active_project(project_id):
    if project_id is not None:
        project = get_project(project_id)
        if project is None:
            raise ValueError('Proyecto inexistente')
        if project.get('disabled'):
            raise ValueError('Este proyecto está deshabilitado; habilítalo primero para seleccionarlo.')
    set_setting('active_project_id', project_id)


def set_project_enabled(project_id, enabled):
    project = get_project(project_id)
    if project is None:
        raise ValueError('Proyecto inexistente')
    if project['disabled'] == (not enabled):
        return project
    saved = _project_dict(_v2().invoke('projects.restore' if enabled else 'projects.archive', project_id=project_id))
    if not enabled and get_active_project_id() == project_id:
        set_active_project(None)
    return saved


def create_project(name, description='', *, project_id=None, actor=None):
    project = _project_dict(_v2().invoke('projects.create', {'name': name or '', 'description': description or '',
                                                             'id': project_id}, actor=actor))
    if get_active_project_id() is None:
        set_active_project(project['id'])
    return project   # built-in templates are shared schemas and documents now: nothing is copied (E5.4)


def update_project(project_id, name, description=''):
    if get_project(project_id) is None:
        raise ValueError('Proyecto inexistente')
    return _project_dict(_v2().invoke('projects.update', {'name': name or '', 'description': description or ''},
                                      project_id=project_id))


def _set_project_setting(project_id, key, value):
    """`value` None removes the key."""
    _v2().invoke('projects.update', {'settings': {key: value}}, project_id=project_id)


def project_stats(project_id):
    if get_project(project_id) is None:
        raise ValueError('Proyecto inexistente')
    stats = {
        table: sum(item.get('project_id') == project_id for item in list_items(table))
        for table in ('module_groups', 'modules', 'environments', 'cases', 'features', 'suites', 'schedules', 'taps', 'datasets', 'suite_groups', 'integrations')
    }
    stats['user_stories'] = len(list_stories(project_id))
    stats['test_case_specs'] = len(list_test_case_specs(project_id))
    return stats


PROJECT_RESOURCE_LABELS = {'module_groups': 'módulo(s)', 'modules': 'componente(s)', 'environments': 'ambiente(s)', 'cases': 'caso(s)',
                           'features': 'funcionalidad(es)', 'suites': 'flujo(s)', 'schedules': 'programación(es)', 'taps': 'tap(s) de observación',
                           'datasets': 'conjunto(s) de datos', 'suite_groups': 'suite(s)', 'integrations': 'integración(es)',
                           'user_stories': 'historia(s) de usuario', 'test_case_specs': 'caso(s) de prueba (especificación)'}


def _purge_project_history(project_id):
    """Removes a project's runs and observed interfaces (with the runs' evidence files). Not counted as
    'blocking' content in project_stats (a user doesn't consciously manage history the way they manage
    modules/cases), but leaving it behind as an orphan once the project is gone serves no one either. Adopted/
    own plantillas are the same story: auto-sembradas al crear el proyecto, nadie las gestiona a mano como para
    que bloqueen el borrado — pero sí hay que limpiarlas (nunca las globales, project_id=None, esas son de todos)."""
    for run in list_items('runs'):
        if run.get('project_id') != project_id:
            continue
        for name in (run.get('screenshot'), run.get('trace')):
            if name:
                path = ARTIFACTS / Path(name).name
                if path.is_file():
                    path.unlink()
        delete('runs', run['id'])
    for interface in list_items('interfaces'):
        if interface.get('project_id') == project_id:
            delete('interfaces', interface['id'])
    for tree in list_items('exploration_trees'):
        if tree.get('project_id') == project_id:
            delete('exploration_trees', tree['id'])


def delete_project(project_id):
    if get_project(project_id) is None:
        raise ValueError('Proyecto inexistente')
    stats = project_stats(project_id)
    blocking = {table: count for table, count in stats.items() if count}
    if blocking:
        detail = ', '.join(f'{count} {PROJECT_RESOURCE_LABELS.get(table, table)}' for table, count in blocking.items())
        raise ValueError(f'No se puede eliminar: tiene {detail}. Bórralos o muévelos a otro proyecto primero.')
    _purge_project_history(project_id)
    _v2().invoke('projects.delete', project_id=project_id)
    if get_active_project_id() == project_id:
        set_active_project(None)


CASCADE_TABLES = (
                  )   # features, taps, datasets, modules, components, environments, integrations, stories, specifications, implementations (cases included), flows, suites and the history live in the new database: projects.delete removes them


def delete_project_cascade(project_id):
    """Deletes the project AND every resource that belongs to it: irreversible, unlike the safe delete_project()
    above (which refuses when there is still content). Lab history is per-author, not per-project, so it is
    left untouched. The v1 resources go first, in one transaction; the project itself lives in the new database
    and is deleted right after, through its capability."""
    if get_project(project_id) is None:
        raise ValueError('Proyecto inexistente')
    _purge_project_history(project_id)
    with transaction() as con:
        for table in CASCADE_TABLES:
            ids = [item['id'] for item in list_items(table) if item.get('project_id') == project_id]
            for item_id in ids:
                con.execute(f'DELETE FROM {table} WHERE id=?', (item_id,))
    _v2().invoke('projects.delete', {'include_requirements': True}, project_id=project_id)
    if get_active_project_id() == project_id:
        set_active_project(None)


def adopt_unassigned(project_id):
    """Assigns legacy records that have no project to the given project."""
    if get_project(project_id) is None:
        raise ValueError('Proyecto inexistente')
    adopted = {}
    for table in ('module_groups', 'modules', 'environments', 'cases', 'features', 'suites', 'schedules', 'taps'):
        pending = [item for item in list_items(table) if not item.get('project_id')]
        for item in pending:
            item['project_id'] = project_id
            save(table, item)
        adopted[table] = len(pending)
    return adopted


# --------------------------------------------------------------------------- módulos (dominio/propiedad: agrupan componentes)

def _module_group_name_taken(name, project_id, exclude_id=None):
    return any(g['id'] != exclude_id and g.get('project_id') == project_id and g['name'].strip().lower() == name.lower()
               for g in list_items('module_groups'))


def create_module_group(name, project_id, description=''):
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre del módulo es obligatorio')
    if _module_group_name_taken(name, project_id):
        raise ValueError(f'Ya existe un módulo llamado «{name}» en este proyecto')
    item = {'name': name, 'description': (description or '').strip()}
    if project_id is not None:
        item['project_id'] = project_id
    return save('module_groups', item)


def update_module_group(group_id, name, description=''):
    group = get('module_groups', group_id)
    if group is None:
        raise ValueError('Módulo inexistente')
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre del módulo es obligatorio')
    if _module_group_name_taken(name, group.get('project_id'), exclude_id=group_id):
        raise ValueError(f'Ya existe un módulo llamado «{name}» en este proyecto')
    group.update({'name': name, 'description': (description or '').strip()})
    return save('module_groups', group)


def delete_module_group(group_id):
    if get('module_groups', group_id) is None:
        raise ValueError('Módulo inexistente')
    linked = [m for m in list_items('modules') if group_id in component_module_group_ids(m)]
    if linked:
        raise ValueError(f'No se puede eliminar: tiene {len(linked)} componente(s) ligado(s). Desvincúlalos primero.')
    delete('module_groups', group_id)


COMPONENT_STATUSES = ('development', 'qa', 'ready', 'production')
COMPONENT_STATUS_LABELS = {'development': 'Desarrollo', 'qa': 'En pruebas (QA)', 'ready': 'Listo para producción', 'production': 'En producción'}


def set_component_classification(component_id, module_group_ids=None, status=None):
    """Liga un componente (manual o importado) a uno o varios Módulos y/o fija su Estado de ciclo de vida.
    Un componente puede pertenecer a más de un Módulo a la vez (p. ej. un backend compartido entre dos
    dominios). A diferencia de update_component(), funciona sobre cualquier componente: esto es metadata de
    clasificación, no datos que el contrato declare."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    ids = list(dict.fromkeys(module_group_ids or []))
    for group_id in ids:
        group = get('module_groups', group_id)
        if group is None:
            raise ValueError('Módulo inexistente')
        if component.get('project_id') is not None and group.get('project_id') != component.get('project_id'):
            raise ValueError('El módulo no pertenece al proyecto activo')
    if status is not None and status not in COMPONENT_STATUSES:
        raise ValueError('Estado de componente inválido')
    component['module_group_ids'] = ids
    if status is not None:
        component['status'] = status
    return save('modules', component)


# --------------------------------------------------------------------------- funcionalidades (capacidad de negocio: agrupan suites/flujos)

def _feature_name_taken(name, project_id, exclude_id=None):
    return any(f['id'] != exclude_id and f.get('project_id') == project_id and f['name'].strip().lower() == name.lower()
               for f in list_items('features'))


def create_feature(name, project_id, description='', external_ref=''):
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre de la funcionalidad es obligatorio')
    if _feature_name_taken(name, project_id):
        raise ValueError(f'Ya existe una funcionalidad llamada «{name}» en este proyecto')
    item = {'name': name, 'description': (description or '').strip(), 'external_ref': (external_ref or '').strip()}
    if project_id is not None:
        item['project_id'] = project_id
    return save('features', item)


def update_feature(feature_id, name, description='', external_ref=''):
    feature = get('features', feature_id)
    if feature is None:
        raise ValueError('Funcionalidad inexistente')
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre de la funcionalidad es obligatorio')
    if _feature_name_taken(name, feature.get('project_id'), exclude_id=feature_id):
        raise ValueError(f'Ya existe una funcionalidad llamada «{name}» en este proyecto')
    feature.update({'name': name, 'description': (description or '').strip(), 'external_ref': (external_ref or '').strip()})
    return save('features', feature)


def delete_feature(feature_id):
    if get('features', feature_id) is None:
        raise ValueError('Funcionalidad inexistente')
    linked = [s for s in list_items('suites') if s.get('feature_id') == feature_id]
    if linked:
        raise ValueError(f'No se puede eliminar: tiene {len(linked)} suite(s) ligada(s). Desvincúlalas primero.')
    delete('features', feature_id)


def last_run_for_suite(suite_id):
    """El último run decisivo (no cancelado/omitido) de una suite, o None si nunca se ejecutó."""
    runs = [r for r in list_items('runs') if r.get('type') == 'suite' and r.get('suite_id') == suite_id and r.get('status') in ('passed', 'failed', 'error')]
    return max(runs, key=lambda r: r.get('started_at', '')) if runs else None


def last_run_for_case(case_id):
    """El último run decisivo (no cancelado/omitido) de un caso (API o UI), o None si nunca se ejecutó."""
    runs = [r for r in list_items('runs') if r.get('type') in ('api', 'ui') and r.get('case_id') == case_id and r.get('status') in ('passed', 'failed', 'error')]
    return max(runs, key=lambda r: r.get('started_at', '')) if runs else None


def last_run_for_suite_group(group_id):
    """El último run decisivo (no cancelado/omitido) de una suite (grupo), o None si nunca se ejecutó."""
    runs = [r for r in list_items('runs') if r.get('type') == 'suite_group' and r.get('group_id') == group_id and r.get('status') in ('passed', 'failed', 'error')]
    return max(runs, key=lambda r: r.get('started_at', '')) if runs else None


def feature_health(feature_id):
    """Para la trazabilidad de negocio: de las suites ligadas a la funcionalidad, cuántas pasan en su última corrida."""
    suites = [s for s in list_items('suites') if s.get('feature_id') == feature_id]
    rows = [{'suite': s, 'last_run': last_run_for_suite(s['id'])} for s in suites]
    passing = sum(1 for r in rows if r['last_run'] and r['last_run']['status'] == 'passed')
    return {'rows': rows, 'passing': passing, 'total': len(rows)}


# --------------------------------------------------------------------------- especificación: historias de usuario,
# casos de prueba (documento de planificación, antes de automatizar) y plantillas (biblioteca global + propias por
# proyecto). Nunca viven dentro de `cases` (eso es lo ejecutable) — `test_case_specs` solo se enlaza, opcionalmente,
# a un `cases` una vez automatizado (`linked_case_id`).

PRIORITIES = ('low', 'medium', 'high', 'critical')
PRIORITY_LABELS = {'low': 'Baja', 'medium': 'Media', 'high': 'Alta', 'critical': 'Crítica'}
STORY_SOURCES = ('manual', 'ai', 'import', 'agent')


# User stories moved to feid_quality.modules.requirements (E4.2, ADR-0004 M3): a story is a Requirement with the
# «Historia de usuario» schema. These functions keep the v1 names and the v1 dict shape for their callers; writes
# go through capabilities, reads through the facade. Team-process fields (definition of ready/done, story points,
# assignee) are not part of the requirement schemas (2026-11-27): they travel as custom fields.

STORY_PROCESS_FIELDS = ('definition_of_ready', 'definition_of_done', 'story_points', 'assigned_to')
_STATUS_TO_V1 = {'DRAFT': 'draft', 'IN_REVIEW': 'draft', 'APPROVED': 'ready', 'ACTIVE': 'done'}
_STATUS_FROM_V1 = {'draft': 'DRAFT', 'ready': 'APPROVED', 'done': 'ACTIVE'}


def _story_dict(r):
    """A requirements.Requirement (or a capability's RequirementOut dict) in the shape the v1 always used."""
    if not isinstance(r, dict):
        from feid_quality.modules.requirements import api as requirements
        from feid_quality.modules.traceability import api as traceability
        with _v2().reading() as connection:
            depends = [l.target_id for l in traceability.outgoing_links(
                connection, 'REQUIREMENT', r.id, traceability.LinkType.DEPENDS_ON)]
        r = {'id': r.id, 'project_id': r.project_id, 'code': r.code, 'title': r.title, 'description': r.description,
             'lifecycle_status': r.lifecycle_status.value, 'version': r.version, 'priority': r.priority.value,
             'feature_id': r.feature_id, 'attributes': r.attributes, 'depends_on': depends, 'schema_ref': r.schema_ref,
             'criteria': [{'id': c.id, 'code': c.code, 'text': c.text, 'attributes': c.attributes} for c in r.criteria],
             'created_at': r.created_at.isoformat(), 'updated_at': r.updated_at.isoformat()}
    # Since E5.2 every value is a flat field of the story's schema; the v1 screens still expect the built-in ones
    # by name and the rest in `custom_fields`, and the schema key as the story's input template.
    attributes = dict(r['attributes'])
    attributes.pop('legacy', None)
    process = {key: attributes.get(key) for key in STORY_PROCESS_FIELDS}
    custom = {k: v for k, v in attributes.items() if k not in _STORY_BUILTIN_KEYS}
    story = {'id': r['id'], 'project_id': r['project_id'], 'title': r['title'], 'content': r['description'],
             'priority': r['priority'].lower(), 'status': _STATUS_TO_V1.get(r['lifecycle_status'], r['lifecycle_status'].lower()),
             'version': r['version'], 'source': attributes.get('source') or 'manual',
             'input_template_id': r['schema_ref'], 'custom_fields': custom,
             'definition_of_ready': process['definition_of_ready'] or [], 'definition_of_done': process['definition_of_done'] or [],
             'story_points': process['story_points'], 'depends_on': list(r['depends_on']),
             'feature_id': r['feature_id'], 'assigned_to': process['assigned_to'] or None,
             'created_at': str(r['created_at']), 'updated_at': str(r['updated_at'])}
    for key in ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions', 'risks', 'out_of_scope'):
        story[key] = attributes.get(key) or ''
    story['criteria'] = []
    for c in r['criteria']:
        attrs = c['attributes'] or {}
        criterion = {'id': c['id'], 'text': c['text'], 'given': attrs.get('given', ''), 'when': attrs.get('when', ''),
                     'then': attrs.get('then', ''), 'status': (attrs.get('legacy') or {}).get('status', 'pending')}
        if c.get('code'):
            criterion['code'] = c['code']
        story['criteria'].append(criterion)
    if r.get('code'):
        story['code'] = r['code']
    return story


def get_story(story_id):
    """The user story as a v1 dict, or None."""
    if not story_id:
        return None
    from feid_quality.modules.requirements import api as requirements
    with _v2().reading() as connection:
        found = requirements.get_requirement(connection, story_id)
    return _story_dict(found) if found else None


def list_stories(project_id=None):
    """The stories of a project (every project without one), newest first, as v1 dicts."""
    from feid_quality.modules.requirements import api as requirements
    with _v2().reading() as connection:
        project_ids = [project_id] if project_id else [p['id'] for p in list_projects()]
        found = [r for pid in project_ids for r in requirements.list_requirements(connection, pid)]
    found.sort(key=lambda r: r.created_at, reverse=True)
    return [_story_dict(r) for r in found]


def _story_criteria(criteria):
    """v1 criteria -> the capability's CriterionIn. «met» is derived in the target model; the v1 value is kept
    as legacy so the v1 screens still show it."""
    result = []
    for entry in (criteria or []):
        if not isinstance(entry, dict):
            entry = {'text': str(entry)}
        item = {'text': entry.get('text') or '', 'given': entry.get('given') or '', 'when': entry.get('when') or '',
                'then': entry.get('then') or ''}
        if entry.get('id'):
            item['id'] = entry['id']
        if entry.get('status') and entry['status'] != 'pending':
            item['legacy'] = {'status': entry['status']}
        result.append(item)
    return result


_STORY_BUILTIN_KEYS = ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions', 'risks', 'out_of_scope', 'source',
                       *STORY_PROCESS_FIELDS)


def _story_schema(project_id, key, version=None):
    from feid_quality.modules.representation import api as representation
    with _v2().reading() as connection:
        try:
            return representation.resolve_schema(connection, project_id, key, version)
        except Exception:
            raise ValueError(f'Plantilla de entrada inexistente: {key}')


def _story_attributes(schema, as_a, i_want, so_that, business_rules, assumptions, risks, out_of_scope, source, custom_fields,
                      definition_of_ready, definition_of_done, story_points, assigned_to, legacy=None):
    """The v1 arguments as the flat attributes of `schema`. An empty value the schema does not declare is just not
    sent (the v1 always passes every argument); a non-empty one is, so validation names it."""
    values = {'as_a': as_a or '', 'i_want': i_want or '', 'so_that': so_that or '', 'business_rules': business_rules or '',
              'assumptions': assumptions or '', 'risks': risks or '', 'out_of_scope': out_of_scope or '',
              'source': source if source in STORY_SOURCES else 'manual',
              'definition_of_ready': _clean_checklist(definition_of_ready),
              'definition_of_done': _clean_checklist(definition_of_done),
              'story_points': _clean_story_points(story_points), 'assigned_to': assigned_to or None}
    values.update(_clean_custom_fields(custom_fields))
    declared = {f.key for f in schema.fields}
    attributes = {k: v for k, v in values.items() if k in declared or v not in (None, '', [], {})}
    if legacy:
        attributes['legacy'] = legacy
    return attributes


def _check_story_refs(feature_id, assigned_to):
    if feature_id and get('features', feature_id) is None:
        raise ValueError('Funcionalidad inexistente')
    if assigned_to and get('users', assigned_to) is None:
        raise ValueError('Usuario inexistente')


def create_user_story(title, project_id, as_a='', i_want='', so_that='', feature_id=None, priority='medium', criteria=None, source='manual',
                      definition_of_ready=None, definition_of_done=None, depends_on=None, story_points=None, assigned_to=None,
                      business_rules='', assumptions='', risks='', out_of_scope='', content='', custom_fields=None, input_template_id=None,
                      *, story_id=None, actor=None):
    if not (title or '').strip():
        raise ValueError('El título de la historia de usuario es obligatorio')
    _check_story_refs(feature_id, assigned_to)
    key = input_template_id or get_default_template_id(project_id, 'user_story') or 'user_story'
    schema = _story_schema(project_id, key)
    payload = {'title': title.strip(), 'description': (content or '').strip(),
               'priority': (priority if priority in PRIORITIES else 'medium').upper(), 'feature_id': feature_id or None,
               'attributes': _story_attributes(schema, as_a, i_want, so_that, business_rules, assumptions, risks, out_of_scope,
                                               source, custom_fields, definition_of_ready, definition_of_done,
                                               story_points, assigned_to),
               'criteria': _story_criteria(criteria), 'depends_on': list(depends_on or []), 'schema_ref': schema.key}
    if story_id:
        payload['id'] = story_id
    return _story_dict(_v2().invoke('requirements.create', payload, project_id=project_id, actor=actor))


def update_user_story(story_id, title, as_a='', i_want='', so_that='', feature_id=None, priority='medium', criteria=None, status=None,
                      definition_of_ready=None, definition_of_done=None, depends_on=None, story_points=None, assigned_to=None,
                      business_rules='', assumptions='', risks='', out_of_scope='', content='', custom_fields=None, input_template_id=None):
    story = get_story(story_id)
    if story is None:
        raise ValueError('Historia de usuario inexistente')
    if not (title or '').strip():
        raise ValueError('El título de la historia de usuario es obligatorio')
    _check_story_refs(feature_id, assigned_to)
    from feid_quality.modules.requirements import api as requirements
    with _v2().reading() as connection:
        stored = requirements.get_requirement(connection, story_id)
    # a story keeps the schema version it was captured with (its v1 screen cannot switch templates either)
    schema = _story_schema(stored.project_id, stored.schema_ref, stored.schema_version)
    payload = {'requirement_id': story_id, 'title': title.strip(), 'description': (content or '').strip(),
               'priority': (priority if priority in PRIORITIES else 'medium').upper(), 'feature_id': feature_id or None,
               'attributes': _story_attributes(schema, as_a, i_want, so_that, business_rules, assumptions, risks, out_of_scope,
                                               story['source'], custom_fields, definition_of_ready,
                                               definition_of_done, story_points, assigned_to, stored.attributes.get('legacy')),
               'criteria': _story_criteria(criteria), 'depends_on': list(depends_on or [])}
    pid = story['project_id']
    updated = _v2().invoke('requirements.update', payload, project_id=pid)
    if status and status != story['status'] and status in _STATUS_FROM_V1:
        target = _STATUS_FROM_V1[status]
        if target == 'APPROVED':
            updated = _v2().invoke('requirements.approve', {'requirement_id': story_id}, project_id=pid)
        else:
            updated = _v2().invoke('requirements.transition', {'requirement_id': story_id, 'to': target}, project_id=pid)
    return _story_dict(updated)


def delete_user_story(story_id):
    story = get_story(story_id)
    if story is None:
        raise ValueError('Historia de usuario inexistente')
    _v2().invoke('requirements.delete', {'requirement_id': story_id}, project_id=story['project_id'])


def _clean_checklist(items):
    """Definición de Listo / Definición de Hecho: una lista de {text, done} — sin ítems vacíos."""
    result = []
    for entry in (items or []):
        text = ((entry.get('text') if isinstance(entry, dict) else str(entry)) or '').strip()
        if not text:
            continue
        result.append({'text': text, 'done': bool(entry.get('done')) if isinstance(entry, dict) else False})
    return result


def _clean_depends_on(depends_on, project_id, exclude_id=None):
    """Otras Historias de las que esta depende — deben existir en el mismo proyecto; nunca de sí misma."""
    result = []
    for story_id in (depends_on or []):
        if story_id == exclude_id or story_id in result:
            continue
        other = get_story(story_id)
        if other and other.get('project_id') == project_id:
            result.append(story_id)
    return result


def _clean_story_points(value):
    if value in (None, ''):
        return None
    try:
        points = int(value)
    except (TypeError, ValueError):
        raise ValueError('Los story points deben ser un número entero')
    if points < 0:
        raise ValueError('Los story points no pueden ser negativos')
    return points


TEST_CASE_TYPES = ('functional', 'regression', 'smoke', 'exploratory')
TEST_CASE_STATUSES = ('draft', 'ready', 'automated')


def _clean_criteria_ids(criteria_ids, story):
    """Filtra a los ids de criterio que existan HOY en la Historia ligada — nunca se arrastra un id de otra
    Historia (si `story_id` cambió) ni uno que ya no exista (si se borró el criterio de la Historia); en
    cualquiera de esos dos casos el Caso de prueba simplemente deja de tenerlo marcado, sin error."""
    if story is None:
        return []
    valid = {c['id'] for c in (story.get('criteria') or [])}
    return [cid for cid in (criteria_ids or []) if cid in valid]


# Test case specifications moved to feid_quality.modules.test_design (E6.1, ADR-0004 M3), and how each of their
# steps is carried out to feid_quality.modules.materialization (E6.2a). These functions keep the v1 names and the
# v1 dict shape for their callers; writes go through capabilities, reads through the facades.

_SPEC_STATUS_TO_V1 = {'DRAFT': 'draft', 'IN_REVIEW': 'draft', 'APPROVED': 'ready', 'ACTIVE': 'ready',
                      'DEPRECATED': 'draft', 'ARCHIVED': 'draft'}
_KIND_TO_V1 = {'HTTP': 'api', 'UI': 'ui', 'CONVERSATION': 'chat', 'MANUAL': 'manual'}
_KIND_FROM_V1 = {'api': 'HTTP', 'ui': 'UI', 'chat': 'CONVERSATION', 'manual': 'MANUAL'}


def _spec_how(implementation, linked_case_id=None):
    """A specification's own implementation (domain object, capability output dict or None) and the standalone
    one that implements it, if any, as the v1 'how': {linked_case_id, steps: {test step id: {type, technical}}}."""
    if implementation is None:
        return {'linked_case_id': linked_case_id, 'steps': {}}
    if not isinstance(implementation, dict):
        implementation = {'steps': [s.snapshot() for s in implementation.steps]}
    return {'linked_case_id': linked_case_id,
            'steps': {s['test_step_id']: {'type': _KIND_TO_V1.get(s['kind'], 'manual'), 'technical': s['technical']}
                      for s in implementation.get('steps') or []}}


def _spec_dict(s, how=None):
    """A test_design.TestSpecification (or a capability's output dict) in the shape the v1 always used."""
    if not isinstance(s, dict):
        from feid_quality.modules.materialization import api as materialization
        from feid_quality.modules.traceability import api as traceability
        with _v2().reading() as connection:
            links = traceability.outgoing_links(connection, 'TEST_SPECIFICATION', s.id, traceability.LinkType.VERIFIES)
            if how is None:
                found = materialization.implementations_of(connection, s.id)
                how = _spec_how(next((i for i in found if materialization.is_own(i)), None),
                                _linked_case_of(found))
        s = {'id': s.id, 'project_id': s.project_id, 'code': s.code, 'title': s.title, 'preconditions': s.preconditions,
             'lifecycle_status': s.lifecycle_status.value, 'version': s.version, 'priority': s.priority.value,
             'test_type': s.test_type.value, 'feature_id': s.feature_id, 'schema_ref': s.schema_ref,
             'attributes': s.attributes, 'steps': [st.snapshot() for st in s.steps], 'source': s.source.value,
             'requirement_id': next((l.target_id for l in links if l.target_type == 'REQUIREMENT'), None),
             'criterion_ids': [l.target_id for l in links if l.target_type == 'ACCEPTANCE_CRITERION'],
             'created_at': s.created_at.isoformat(), 'updated_at': s.updated_at.isoformat()}
    how = how or _spec_how(None)
    attributes = dict(s['attributes'])
    attributes.pop('legacy', None)
    linked = how.get('linked_case_id')
    steps = []
    for step in s['steps']:
        step_how = (how.get('steps') or {}).get(step['id']) or {}
        steps.append({'id': step['id'], 'action': step['action'], 'expected': step['expected'],
                      'type': step_how.get('type') or 'manual', 'data': dict(step['data']),
                      'mapping': dict(step['mapping']), 'technical': copy.deepcopy(step_how.get('technical') or {})})
    spec = {'id': s['id'], 'project_id': s['project_id'], 'title': s['title'], 'preconditions': s['preconditions'],
            'steps': steps, 'priority': s['priority'].lower(), 'type': s['test_type'].lower(),
            'status': 'automated' if linked else _SPEC_STATUS_TO_V1.get(s['lifecycle_status'], 'draft'),
            'lifecycle_status': s['lifecycle_status'], 'version': s['version'],
            'source': (s.get('source') or 'MANUAL').lower(), 'custom_fields': attributes,
            'input_template_id': s['schema_ref'], 'criteria_ids': list(s['criterion_ids']),
            'story_id': s['requirement_id'], 'feature_id': s['feature_id'], 'linked_case_id': linked,
            'created_at': str(s['created_at']), 'updated_at': str(s['updated_at'])}
    if s.get('code'):
        spec['code'] = s['code']
    return spec


def get_test_case_spec(spec_id):
    """The test case specification as a v1 dict, or None."""
    if not spec_id:
        return None
    from feid_quality.modules.test_design import api as test_design
    with _v2().reading() as connection:
        found = test_design.get_specification(connection, spec_id)
    return _spec_dict(found) if found else None


def list_test_case_specs(project_id=None):
    """The specifications of a project (every project without one), newest first, as v1 dicts."""
    from feid_quality.modules.materialization import api as materialization
    from feid_quality.modules.test_design import api as test_design
    with _v2().reading() as connection:
        project_ids = [project_id] if project_id else [p['id'] for p in list_projects()]
        found = [s for pid in project_ids for s in test_design.list_specifications(connection, pid)]
        implementing = {}
        for pid in project_ids:
            for i in materialization.list_implementations(connection, pid):
                if i.specification_id:
                    implementing.setdefault(i.specification_id, []).append(i)
    hows = {spec_id: _spec_how(next((i for i in found_ if materialization.is_own(i)), None), _linked_case_of(found_))
            for spec_id, found_ in implementing.items()}
    found.sort(key=lambda s: s.created_at, reverse=True)
    return [_spec_dict(s, hows.get(s.id) or _spec_how(None)) for s in found]


def _linked_case_of(implementations):
    """The v1 'linked case' of a specification: the first standalone implementation that implements it."""
    standalone = sorted((i for i in implementations if not _materialization().is_own(i)), key=lambda i: i.created_at)
    return standalone[0].id if standalone else None


def _materialization():
    from feid_quality.modules.materialization import api as materialization
    return materialization


def _spec_schema_key(project_id, input_template_id):
    if input_template_id:
        template = get_input_template(input_template_id)
        if template is None:
            raise ValueError('Plantilla de entrada inexistente')
        return template['id']
    return get_default_template_id(project_id, 'test_case') or 'test_case_istqb'


def _spec_steps(steps):
    """v1 steps -> (the capability's steps, the how of each one, in the same order)."""
    content, how = [], []
    for entry in _clean_test_steps(steps):
        if not (entry['action'] or entry['expected'] or entry['data'] or entry['mapping']):
            continue   # only a technical part: there is no step to verify yet
        item = {'action': entry['action'], 'expected': entry['expected'], 'data': entry['data'], 'mapping': entry['mapping']}
        if entry.get('id'):
            item['id'] = entry['id']
        content.append(item)
        how.append({'type': entry['type'], 'technical': entry['technical']})
    return content, how


def save_spec_implementation(spec_id, project_id, how_by_step, linked_case_id):
    """How each step of a specification is carried out, through materialization: {test step id: {type, technical}}.
    Answers the v1 'how'."""
    steps = [{'test_step_id': step_id, 'kind': _KIND_FROM_V1.get(h.get('type') or 'manual', 'MANUAL'),
              'technical': h.get('technical') or {}} for step_id, h in (how_by_step or {}).items()]
    saved = _v2().invoke('materialization.implementations.save_for_specification',
                         {'specification_id': spec_id, 'steps': steps}, project_id=project_id)
    return _spec_how(saved['implementation'], _link_case(spec_id, project_id, linked_case_id or None))


def _link_case(spec_id, project_id, linked_case_id):
    """The v1 has one linked case per specification: the standalone implementation that implements it. Another
    one stops implementing it (it stays, on its own). Answers the linked case's id."""
    materialization = _materialization()
    with _v2().reading() as connection:
        current = _linked_case_of(materialization.implementations_of(connection, spec_id))
    if current == linked_case_id:
        return current
    if current:
        _v2().invoke('materialization.implementations.update', {'implementation_id': current, 'specification_id': None},
                     project_id=project_id)
    if linked_case_id:
        _v2().invoke('materialization.implementations.update',
                     {'implementation_id': linked_case_id, 'specification_id': spec_id}, project_id=project_id)
    return linked_case_id


# --------------------------------------------------------------------------- standalone executable cases (E6.2b)
# A v1 'case' (API, UI or conversation) is a standalone TestImplementation with the same id. These functions keep
# the v1 dict shape for the ~20 modules that read and write cases through get/save/delete/list_items.

_CASE_HTTP_KEYS = ('method', 'path', 'headers', 'query', 'variables', 'body', 'extract', 'assertions', 'timeout')
_CASE_UI_SETTINGS = ('timeout_ms', 'record_video', 'record_step_screenshots')
_CASE_KEYS = {'id', 'project_id', 'name', 'type', 'environment_id', 'tags', 'updated_at', 'steps', 'chat',
              *_CASE_HTTP_KEYS, *_CASE_UI_SETTINGS}


def case_parts(item):
    """A v1 case dict as the parts of an implementation: {title, steps, environment_id, tags, settings, attributes}.
    Whatever the case carried that has no field of its own (origin, notes, hints…) goes to the attributes."""
    if item.get('type') == 'ui':
        steps = [{'kind': 'UI', 'technical': dict(step)} for step in item.get('steps') or [] if isinstance(step, dict)]
        settings = {k: item[k] for k in _CASE_UI_SETTINGS if k in item}
    else:
        kind = 'CONVERSATION' if item.get('chat') else 'HTTP'
        technical = {k: item[k] for k in _CASE_HTTP_KEYS if k in item}
        if kind == 'CONVERSATION':
            technical['chat'] = item['chat']
        steps, settings = [{'kind': kind, 'technical': technical}], {}
    return {'title': (item.get('name') or '').strip(), 'steps': steps, 'environment_id': item.get('environment_id') or None,
            'tags': [t for t in (item.get('tags') or []) if isinstance(t, str)], 'settings': settings,
            'attributes': {k: v for k, v in item.items() if k not in _CASE_KEYS}}


def _iso(value):
    """One spelling for a timestamp, whether it comes from the facade (datetime) or a capability's JSON output
    ('…Z'): the v1 compares it as text to detect a concurrent edit."""
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    return value.isoformat()


def _case_dict(i):
    """A standalone implementation (domain object or capability output dict) as a v1 case dict."""
    if not isinstance(i, dict):
        i = {'id': i.id, 'project_id': i.project_id, 'title': i.title, 'kind': i.kind.value,
             'environment_id': i.environment_id, 'tags': list(i.tags), 'settings': i.settings,
             'attributes': i.attributes, 'steps': [s.snapshot() for s in i.steps], 'updated_at': i.updated_at}
    case = copy.deepcopy(i['attributes'] or {})
    case.update(id=i['id'], project_id=i['project_id'], name=i['title'])
    if i['kind'] == 'UI':
        case.update(type='ui', steps=[copy.deepcopy(s['technical']) for s in i['steps']], **copy.deepcopy(i['settings']))
    else:
        technical = copy.deepcopy(i['steps'][0]['technical']) if i['steps'] else {}
        case.update(type='api', method=technical.get('method', 'GET'), path=technical.get('path', ''),
                    headers=technical.get('headers') or {}, query=technical.get('query') or {},
                    variables=technical.get('variables') or {}, body=technical.get('body'),
                    assertions=technical.get('assertions') or [], extract=technical.get('extract') or [])
        if 'timeout' in technical:
            case['timeout'] = technical['timeout']
        if technical.get('chat'):
            case['chat'] = technical['chat']
    case.update(environment_id=i['environment_id'], tags=list(i['tags']), updated_at=_iso(i['updated_at']))
    return case


def _case_implementation(case_id):
    if not case_id:
        return None
    materialization = _materialization()
    with _v2().reading() as connection:
        found = materialization.get_implementation(connection, case_id)
    return None if found is None or materialization.is_own(found) else found


def _list_cases(project_id=None):
    """The standalone implementations of a project (every project without one), newest first."""
    materialization = _materialization()
    with _v2().reading() as connection:
        project_ids = [project_id] if project_id else [p['id'] for p in list_projects()]
        found = [i for pid in project_ids for i in materialization.list_implementations(connection, pid)
                 if not materialization.is_own(i)]
    found.sort(key=lambda i: i.created_at, reverse=True)
    return [_case_dict(i) for i in found]


def _get_case(case_id):
    found = _case_implementation(case_id)
    return _case_dict(found) if found else None


def _save_case(item, expected_updated_at=_UNSET):
    """Creates or replaces the case (as v1 save did), through the materialization capabilities."""
    item = copy.deepcopy(item)
    project_id = item.get('project_id')
    if not project_id:
        raise ValueError('El caso necesita un proyecto')
    current = _case_implementation(item.get('id'))
    if expected_updated_at is not _UNSET and (_iso(current.updated_at) if current else None) != expected_updated_at:
        raise ConflictError('Otra persona modificó este registro mientras lo editabas. Recarga la página y vuelve a aplicar tus cambios.')
    parts = case_parts(item)
    if current is None:
        payload = dict(parts, id=item['id']) if item.get('id') else parts
        saved = _v2().invoke('materialization.implementations.create', payload, project_id=project_id)
    else:
        if current.project_id != project_id:
            raise ValueError('Un caso no cambia de proyecto: duplícalo en el otro proyecto')
        for step, kept in zip(parts['steps'], current.steps):   # a step keeps its identity while it is edited
            step['id'] = kept.id
        saved = _v2().invoke('materialization.implementations.update', dict(parts, implementation_id=current.id),
                             project_id=project_id)
    return _case_dict(saved['implementation'])


def _delete_case(case_id):
    found = _case_implementation(case_id)
    if found is not None:
        _v2().invoke('materialization.implementations.delete', {'implementation_id': found.id},
                     project_id=found.project_id)


# --------------------------------------------------------------------------- run history (E6.3a: execution)
# A v1 record of type api/ui (and a hand capture: screenshot/video) is a TestExecution; a record of type
# suite/suite_group is a TestRun of target WORKFLOW/SUITE. The v1 shape is rebuilt from both, with every key the
# model does not name kept in `attributes`, so the history pages, reports and the agent read what they always did.

RUN_RECORD_TYPES = ('suite', 'suite_group')
_OUTCOMES = {'passed': 'PASSED', 'failed': 'FAILED', 'error': 'ERROR', 'skipped': 'SKIPPED', 'cancelled': 'CANCELLED'}
_V1_STATUS = {v: k for k, v in _OUTCOMES.items()}
_EVIDENCE_KINDS = {'screenshot': ('SCREENSHOT', 'image/png'), 'trace': ('TRACE', 'application/zip'),
                   'video': ('VIDEO', 'video/webm')}
_EXECUTION_KEYS = {'id', 'case_id', 'started_at', 'finished_at', 'environment_id', 'project_id', 'case_snapshot',
                   'status', 'error', 'executed_by', 'step_index', 'assertions', 'request', 'response', 'extracted',
                   'enriched', 'http_status', 'duration_ms', 'error_type', 'network_error', 'steps', 'screenshot',
                   'trace', 'video'}
_METRIC_KEYS = ('http_status', 'duration_ms', 'error_type', 'network_error')
_RUN_KEYS = {'id', 'project_id', 'started_at', 'finished_at', 'status', 'executed_by', 'case_runs', 'item_runs',
             'suite_id', 'group_id', 'parent_run_id'}


def _execution_api():
    from feid_quality.modules.execution import api as execution_api
    return execution_api


def _when(value):
    if not value:
        return None
    if not isinstance(value, dt.datetime):
        value = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)   # the v1 sometimes wrote it naive


def _trigger(executed_by):
    return {'scheduler': 'SCHEDULED', 'agent': 'AGENT'}.get(executed_by or '', 'MANUAL')


def _outcome_of(status):
    return _OUTCOMES.get(status)


def _evidence_entry(name, kind_key, step_position=None):
    kind, media_type = _EVIDENCE_KINDS[kind_key]
    path = ARTIFACTS / Path(name).name
    return {'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{name}:{step_position}')), 'kind': kind,
            'storage_path': Path(name).name, 'media_type': media_type, 'step_position': step_position,
            'size_bytes': path.stat().st_size if path.is_file() else None}


def run_record_parts(item, implementation=None):
    """A v1 record of type api/ui/screenshot/video as the payload of execution.executions.record (no run)."""
    status = item.get('status')
    execution_id = item['id']
    steps, evaluations, evidence = [], [], []
    if item.get('request') is not None or item.get('response') is not None:
        steps.append({'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{execution_id}:step:0')), 'position': 0,
                      'outcome': _outcome_of(status), 'request': item.get('request'), 'response': item.get('response'),
                      'extracted': item.get('extracted') or {}, 'duration_ms': item.get('duration_ms'),
                      'attributes': {'enriched': item.get('enriched') or []}})
    for index, result in enumerate(item.get('assertions') or []):
        evaluations.append({'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{execution_id}:evaluation:{index}')),
                            'position': index, 'step_position': 0 if steps else None, 'rule': result.get('rule') or {},
                            'passed': bool(result.get('passed')), 'actual': result.get('actual')})
    for index, step in enumerate(item.get('steps') or []):   # a browser test: one entry per action
        position = step.get('index', index) if isinstance(step.get('index'), int) else index
        steps.append({'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{execution_id}:step:{index}')), 'position': position,
                      'outcome': 'PASSED' if step.get('passed') else 'FAILED', 'attributes': dict(step)})
        if step.get('screenshot'):
            evidence.append(_evidence_entry(step['screenshot'], 'screenshot', position))
    for key in _EVIDENCE_KINDS:
        if item.get(key):
            evidence.append(_evidence_entry(item[key], key))
    started = _when(item.get('started_at')) or dt.datetime.now(dt.timezone.utc)
    finished = _when(item.get('finished_at'))
    duration = item.get('duration_ms')
    if duration is None and finished:
        duration = round((finished - started).total_seconds() * 1000, 2)
    return {
        'id': execution_id, 'run_id': execution_id, 'execution_status': 'FINISHED' if status else 'RUNNING',
        'outcome': _outcome_of(status), 'started_at': started, 'finished_at': finished, 'duration_ms': duration,
        'implementation_id': item.get('case_id'),
        'implementation_version': implementation.version if implementation else None,
        'specification_id': implementation.specification_id if implementation else None,
        'specification_version': implementation.specification_version if implementation else None,
        'environment_id': item.get('environment_id'), 'executed_by': item.get('executed_by'),
        'position': item.get('step_index') if isinstance(item.get('step_index'), int) else None,
        'effective_configuration': item.get('case_snapshot') or {}, 'error_message': item.get('error') or '',
        'metrics': {k: item[k] for k in _METRIC_KEYS if k in item},
        'attributes': {k: v for k, v in item.items() if k not in _EXECUTION_KEYS},
        'steps': steps, 'evaluations': evaluations, 'evidence': evidence}


def run_parts(item, target_type=None):
    """A v1 record of type suite/suite_group (or the placeholder of one still going) as execution.runs.record."""
    kind = item.get('type')
    target_type = target_type or ('SUITE' if kind == 'suite_group' else 'WORKFLOW')
    status = item.get('status')
    started = _when(item.get('started_at')) or dt.datetime.now(dt.timezone.utc)
    finished = _when(item.get('finished_at'))
    summary = {k: item[k] for k in ('case_runs', 'item_runs') if k in item}
    return {'id': item['id'], 'trigger': _trigger(item.get('executed_by')), 'target_type': target_type,
            'target_id': item.get('suite_id') or item.get('group_id'), 'parent_run_id': item.get('parent_run_id'),
            'requested_by': item.get('executed_by'), 'execution_status': 'FINISHED' if status else 'RUNNING',
            'outcome': _outcome_of(status), 'started_at': started, 'finished_at': finished,
            'duration_ms': round((finished - started).total_seconds() * 1000, 2) if finished else None,
            'correlation_id': item.get('parent_run_id') or item['id'], 'summary': summary,
            'attributes': {k: v for k, v in item.items() if k not in _RUN_KEYS}}


def _v1_time(value):
    return value.isoformat() if value else None


def _execution_record(e):
    """A TestExecution in the v1 record shape."""
    item = dict(e.attributes)
    item.update({'id': e.id, 'project_id': e.project_id, 'started_at': _v1_time(e.started_at)})
    if e.implementation_id is not None or 'case_name' in item:
        item['case_id'] = e.implementation_id
    if e.environment_id is not None:
        item['environment_id'] = e.environment_id
    if e.effective_configuration:
        item['case_snapshot'] = e.effective_configuration
    if e.outcome is not None:
        item['status'] = _V1_STATUS[e.outcome.value]
    if e.finished_at is not None:
        item['finished_at'] = _v1_time(e.finished_at)
    if e.executed_by is not None:
        item['executed_by'] = e.executed_by
    if e.position is not None:
        item['step_index'] = e.position
    if e.error_message:
        item['error'] = e.error_message
    item.update(e.metrics)
    exchange = next((s for s in e.steps if 'enriched' in s.attributes), None)
    if exchange is not None or e.evaluations:
        item['assertions'] = [{'rule': v.rule, 'passed': v.passed, 'actual': v.actual} for v in e.evaluations
                              if v.kind.value == 'DETERMINISTIC']
    if exchange is not None:
        item.update({'extracted': exchange.extracted, 'request': exchange.request,
                     'enriched': exchange.attributes.get('enriched') or [], 'response': exchange.response})
    browser = [s for s in e.steps if 'enriched' not in s.attributes]
    if browser:
        item['steps'] = [dict(s.attributes) for s in browser]
    for evidence in e.evidence:
        if evidence.step_position is None:
            key = {'SCREENSHOT': 'screenshot', 'TRACE': 'trace', 'VIDEO': 'video'}.get(evidence.kind.value)
            if key:
                item[key] = evidence.storage_path
    return item


def _run_record(r):
    item = dict(r.attributes)
    item.update({'id': r.id, 'project_id': r.project_id, 'started_at': _v1_time(r.started_at),
                 'executed_by': r.requested_by, **r.summary})
    item['suite_id' if r.target_type.value == 'WORKFLOW' else 'group_id'] = r.target_id
    if r.parent_run_id:
        item['parent_run_id'] = r.parent_run_id
    if r.outcome is not None:
        item['status'] = _V1_STATUS[r.outcome.value]
    if r.finished_at is not None:
        item['finished_at'] = _v1_time(r.finished_at)
    return item


def _history_record(r):
    return r.target_type.value in ('WORKFLOW', 'SUITE') and r.execution_status.value == 'FINISHED'


def _list_runs(project_id=None):
    """Executions and finished flow/suite runs, newest first (what the v1 table held)."""
    execution_api = _execution_api()
    with _v2().reading() as connection:
        executions = execution_api.list_executions(connection, project_id)
        runs = [r for r in execution_api.list_runs(connection, project_id) if _history_record(r)]
    items = [_execution_record(e) for e in executions] + [_run_record(r) for r in runs]
    items.sort(key=lambda i: i.get('started_at') or '', reverse=True)
    return items


def _get_run(run_id):
    if not run_id:
        return None
    execution_api = _execution_api()
    with _v2().reading() as connection:
        found = execution_api.get_execution(connection, run_id)
        if found is not None:
            return _execution_record(found)
        run = execution_api.get_run(connection, run_id)
    return _run_record(run) if run is not None and _history_record(run) else None


def _ensure_parent_run(connection, run_id, kind, item):
    """The run a step belongs to is recorded when it finishes; until then it is kept as RUNNING."""
    execution_api = _execution_api()
    if execution_api.get_run(connection, run_id) is not None:
        return None
    placeholder = {'id': run_id, 'type': kind, 'project_id': item.get('project_id'), 'started_at': item.get('started_at'),
                   'executed_by': item.get('executed_by'),
                   ('suite_id' if kind == 'suite' else 'group_id'): item.get('suite_id' if kind == 'suite' else 'suite_group_id')}
    return run_parts(placeholder)


def _run_project(item):
    """The project a v1 record belongs to: its own, or the one of what it ran (an explored request has no case
    yet, but it has its environment)."""
    if item.get('project_id'):
        return item['project_id']
    if (item.get('case_snapshot') or {}).get('project_id'):
        return item['case_snapshot']['project_id']
    for key, table in (('case_id', 'cases'), ('suite_id', 'suites'), ('group_id', 'suite_groups'),
                       ('environment_id', 'environments')):
        if item.get(key):
            owner = (get(table, item[key]) or {}).get('project_id')
            if owner:
                return owner
    return None


def _save_run(item):
    item = copy.deepcopy(item)
    item.setdefault('id', uid())
    item['updated_at'] = now()
    project_id = _run_project(item)
    if not project_id:
        raise ValueError('La ejecución necesita un proyecto')
    item['project_id'] = project_id
    execution_api = _execution_api()
    if item.get('type') in RUN_RECORD_TYPES:
        parts = run_parts(item)
        if item.get('parent_run_id'):
            with _v2().reading() as connection:
                parent = _ensure_parent_run(connection, item['parent_run_id'], 'suite_group',
                                            {**item, 'suite_group_id': None})
            if parent:
                _v2().invoke('execution.runs.record', parent, project_id=project_id)
        _v2().invoke('execution.runs.record', parts, project_id=project_id)
        return item
    with _v2().reading() as connection:
        implementation = _materialization().get_implementation(connection, item['case_id']) if item.get('case_id') else None
        parts = run_record_parts(item, implementation)
        run = None
        if item.get('suite_run_id'):
            parts['run_id'] = item['suite_run_id']
            run = _ensure_parent_run(connection, item['suite_run_id'], 'suite', item)
        elif item.get('suite_group_run_id'):
            parts['run_id'] = item['suite_group_run_id']
            run = _ensure_parent_run(connection, item['suite_group_run_id'], 'suite_group', item)
        else:
            run = {'id': item['id'], 'trigger': _trigger(item.get('executed_by')),
                   'target_type': 'CAPTURE' if item.get('type') in ('screenshot', 'video') else 'IMPLEMENTATION',
                   'target_id': item.get('case_id'), 'requested_by': item.get('executed_by'),
                   'environment_id': item.get('environment_id'), 'execution_status': parts['execution_status'],
                   'outcome': parts['outcome'], 'started_at': parts['started_at'], 'finished_at': parts['finished_at'],
                   'duration_ms': parts['duration_ms'], 'correlation_id': item['id']}
    payload = {'execution': parts}
    if run is not None:
        payload['run'] = run
    _v2().invoke('execution.executions.record', payload, project_id=project_id)
    return item


def _delete_run(run_id):
    execution_api = _execution_api()
    with _v2().reading() as connection:
        found = execution_api.get_execution(connection, run_id)
        run = None if found is not None else execution_api.get_run(connection, run_id)
    if found is not None:
        _v2().invoke('execution.executions.delete', {'execution_id': found.id}, project_id=found.project_id)
    elif run is not None:
        _v2().invoke('execution.runs.delete', {'run_id': run.id}, project_id=run.project_id)


# --------------------------------------------------------------------------- flows and suites (E6.3c-1)
# A v1 «Flujo» (table `suites`) is a materialization TestWorkflow and a v1 «Suite» (`suite_groups`) a test_design
# TestSuite, both with the same id. The v1 shape is rebuilt from them, with every key the model does not name kept
# in `attributes`.

V1_IMPLICIT_STEPS = 'v1_implicit_steps'   # a v1 flow saved with case_ids only: its steps are derived when read
_WORKFLOW_KEYS = {'id', 'name', 'project_id', 'environment_id', 'case_ids', 'steps', 'on_failure', 'retries',
                  'retry_delay_s', 'variables', 'seq_start', 'draws', 'updated_at'}
_SUITE_KEYS = {'id', 'name', 'project_id', 'environment_id', 'members', 'on_failure', 'updated_at'}
_MEMBER_TYPES = {'flow': 'WORKFLOW', 'case': 'IMPLEMENTATION'}
_V1_MEMBER_TYPES = {v: k for k, v in _MEMBER_TYPES.items()}


def _test_design():
    from feid_quality.modules.test_design import api as test_design
    return test_design


def _owner_project(item, references):
    """The project of a flow or suite saved without one: its environment's, or that of what it runs."""
    if item.get('project_id'):
        return item['project_id']
    for table, identifier in references:
        owner = (get(table, identifier) or {}).get('project_id') if identifier else None
        if owner:
            return owner
    return None


def workflow_parts(item, specification_id=None):
    """A v1 flow as the payload of materialization.workflows.create/update."""
    implicit = not item.get('steps')
    steps = suite_steps(item)
    attributes = {k: v for k, v in item.items() if k not in _WORKFLOW_KEYS}
    if implicit:
        attributes[V1_IMPLICIT_STEPS] = True
    return {'title': (item.get('name') or '').strip(), 'environment_id': item.get('environment_id') or None,
            'specification_id': specification_id,
            'on_failure': str(item.get('on_failure') or 'continue').upper(), 'retries': item.get('retries') or 0,
            'retry_delay_s': item.get('retry_delay_s') or 0, 'variables': item.get('variables') or {},
            'seq_start': item.get('seq_start'), 'draws': [{'alias': d['alias'], 'dataset': d['dataset']}
                                                         for d in item.get('draws') or []],
            'steps': [{'alias': s['alias'], 'implementation_id': s['case_id'],
                       'environment_id': s.get('environment_id') or None, 'enrich': s.get('enrich') or []}
                      for s in steps],
            'attributes': attributes}


def _workflow_dict(w):
    """A TestWorkflow (or its capability output) in the shape the v1 has always used."""
    data = w if isinstance(w, dict) else {
        'id': w.id, 'project_id': w.project_id, 'title': w.title, 'environment_id': w.environment_id,
        'on_failure': w.on_failure.value, 'retries': w.retries, 'retry_delay_s': w.retry_delay_s,
        'variables': w.variables, 'seq_start': w.seq_start,
        'draws': [{'alias': d.alias, 'dataset': d.dataset} for d in w.draws],
        'steps': [s.snapshot() for s in w.steps], 'attributes': w.attributes, 'updated_at': w.updated_at}
    attributes = dict(data['attributes'])
    implicit = attributes.pop(V1_IMPLICIT_STEPS, False)
    item = {**attributes, 'id': data['id'], 'name': data['title'], 'project_id': data['project_id'],
            'environment_id': data['environment_id'],
            'case_ids': [s['implementation_id'] for s in data['steps']],
            'on_failure': data['on_failure'].lower(), 'retries': data['retries'],
            'retry_delay_s': data['retry_delay_s'], 'variables': data['variables'], 'seq_start': data['seq_start'],
            'draws': [dict(d) for d in data['draws']], 'updated_at': _iso(data['updated_at'])}
    if not implicit:
        item['steps'] = [{'case_id': s['implementation_id'], 'alias': s['alias'],
                          'environment_id': s['environment_id'], 'enrich': copy.deepcopy(s['enrich'])}
                         for s in data['steps']]
    return item


def _workflow_of(workflow_id):
    if not workflow_id:
        return None
    with _v2().reading() as connection:
        return _materialization().get_workflow(connection, workflow_id)


def _list_workflows(project_id=None):
    materialization = _materialization()
    with _v2().reading() as connection:
        project_ids = [project_id] if project_id else [p['id'] for p in list_projects()]
        found = [w for pid in project_ids for w in materialization.list_workflows(connection, pid)]
    return [_workflow_dict(w) for w in found]


def _materialized_specification(project_id, code):
    """The test specification a flow was materialized from (`materialized_from` is its code)."""
    if not code:
        return None
    with _v2().reading() as connection:
        return _test_design().code_owner(connection, project_id, code)


def _save_workflow(item, expected_updated_at=_UNSET):
    item = copy.deepcopy(item)
    project_id = _owner_project(item, [('environments', item.get('environment_id'))] +
                                [('cases', c) for c in (item.get('case_ids') or [])[:1]])
    if not project_id:
        raise ValueError('El flujo necesita un proyecto')
    item['project_id'] = project_id
    current = _workflow_of(item.get('id'))
    if expected_updated_at is not _UNSET and (_iso(current.updated_at) if current else None) != expected_updated_at:
        raise ConflictError('Otra persona modificó este registro mientras lo editabas. Recarga la página y vuelve a aplicar tus cambios.')
    if current is not None and 'materialized_from' not in item and current.attributes.get('materialized_from'):
        item['materialized_from'] = current.attributes['materialized_from']   # an edit keeps what it implements
    parts = workflow_parts(item, _materialized_specification(project_id, item.get('materialized_from')))
    if current is None:
        payload = dict(parts, id=item['id']) if item.get('id') else parts
        saved = _v2().invoke('materialization.workflows.create', payload, project_id=project_id)
    else:
        if current.project_id != project_id:
            raise ValueError('Un flujo no cambia de proyecto: duplícalo en el otro proyecto')
        for step, kept in zip(parts['steps'], current.steps):   # a step keeps its identity while it is edited
            step['id'] = kept.id
        saved = _v2().invoke('materialization.workflows.update', dict(parts, workflow_id=current.id),
                             project_id=project_id)
    return _workflow_dict(saved['workflow'])


def _delete_workflow(workflow_id):
    found = _workflow_of(workflow_id)
    if found is not None:
        _v2().invoke('materialization.workflows.delete', {'workflow_id': found.id}, project_id=found.project_id)


def suite_parts(item):
    """A v1 suite (group of flows and cases) as the payload of test_design.suites.create/update."""
    return {'title': (item.get('name') or '').strip(), 'environment_id': item.get('environment_id') or None,
            'on_failure': str(item.get('on_failure') or 'continue').upper(),
            'members': [{'member_type': _MEMBER_TYPES.get(m.get('type'), str(m.get('type') or '')),
                         'member_id': m.get('id')} for m in item.get('members') or []],
            'attributes': {k: v for k, v in item.items() if k not in _SUITE_KEYS}}


def _suite_dict(s):
    data = s if isinstance(s, dict) else {
        'id': s.id, 'project_id': s.project_id, 'title': s.title, 'environment_id': s.environment_id,
        'on_failure': s.on_failure.value, 'attributes': s.attributes, 'updated_at': s.updated_at,
        'members': [{'member_type': m.member_type.value, 'member_id': m.member_id} for m in s.members]}
    return {**data['attributes'], 'id': data['id'], 'name': data['title'], 'project_id': data['project_id'],
            'environment_id': data['environment_id'], 'on_failure': data['on_failure'].lower(),
            'members': [{'type': _V1_MEMBER_TYPES[m['member_type']], 'id': m['member_id']} for m in data['members']],
            'updated_at': _iso(data['updated_at'])}


def _suite_of(suite_id):
    if not suite_id:
        return None
    with _v2().reading() as connection:
        return _test_design().get_suite(connection, suite_id)


def _list_suites(project_id=None):
    test_design = _test_design()
    with _v2().reading() as connection:
        project_ids = [project_id] if project_id else [p['id'] for p in list_projects()]
        found = [s for pid in project_ids for s in test_design.list_suites(connection, pid)]
    return [_suite_dict(s) for s in found]


def _save_suite_group(item, expected_updated_at=_UNSET):
    item = copy.deepcopy(item)
    first = next(iter(item.get('members') or []), {})
    project_id = _owner_project(item, [('environments', item.get('environment_id')),
                                       ('suites' if first.get('type') == 'flow' else 'cases', first.get('id'))])
    if not project_id:
        raise ValueError('La suite necesita un proyecto')
    current = _suite_of(item.get('id'))
    if expected_updated_at is not _UNSET and (_iso(current.updated_at) if current else None) != expected_updated_at:
        raise ConflictError('Otra persona modificó este registro mientras lo editabas. Recarga la página y vuelve a aplicar tus cambios.')
    parts = suite_parts(item)
    if current is None:
        payload = dict(parts, id=item['id']) if item.get('id') else parts
        saved = _v2().invoke('test_design.suites.create', payload, project_id=project_id)
    else:
        if current.project_id != project_id:
            raise ValueError('Una suite no cambia de proyecto: duplícala en el otro proyecto')
        saved = _v2().invoke('test_design.suites.update', dict(parts, suite_id=current.id), project_id=project_id)
    return _suite_dict(saved['suite'])


def _delete_suite_group(suite_id):
    found = _suite_of(suite_id)
    if found is not None:
        _v2().invoke('test_design.suites.delete', {'suite_id': found.id}, project_id=found.project_id)


# --------------------------------------------------------------------------- schedules (E6.3c-2)
# A v1 schedule is an execution Schedule with the same id; `suite_id` (the flow) is its workflow.

_SCHEDULE_KEYS = {'id', 'suite_id', 'project_id', 'frequency', 'time', 'timezone', 'weekday', 'enabled',
                  'missed_policy', 'run_at', 'interval_minutes', 'next_run_at', 'last_trigger_at', 'last_missed_at',
                  'last_outcome', 'updated_at'}
_SCHEDULE_TIMES = ('next_run_at', 'last_trigger_at', 'last_missed_at')


def schedule_parts(item):
    """A v1 schedule as the payload of execution.schedules.create/update."""
    parts = {'workflow_id': item.get('suite_id'), 'frequency': item.get('frequency'), 'time': item.get('time'),
             'weekday': int(item.get('weekday') or 0), 'run_at': item.get('run_at') or None,
             'interval_minutes': item.get('interval_minutes') or None, 'timezone': item.get('timezone') or 'UTC',
             'enabled': bool(item.get('enabled')), 'missed_policy': item.get('missed_policy') or 'run_once',
             'last_outcome': item.get('last_outcome') or '',
             'attributes': {k: v for k, v in item.items() if k not in _SCHEDULE_KEYS}}
    for key in _SCHEDULE_TIMES:
        parts[key] = _when(item.get(key))
    return parts


def _schedule_dict(found):
    data = found if isinstance(found, dict) else {
        **{k: getattr(found, k) for k in ('id', 'project_id', 'workflow_id', 'time', 'weekday', 'run_at',
                                          'interval_minutes', 'timezone', 'enabled', 'last_outcome', 'attributes',
                                          'updated_at') + _SCHEDULE_TIMES},
        'frequency': found.frequency.value, 'missed_policy': found.missed_policy.value}
    item = {**data['attributes'], 'id': data['id'], 'suite_id': data['workflow_id'], 'project_id': data['project_id'],
            'frequency': data['frequency'], 'time': data['time'], 'timezone': data['timezone'],
            'weekday': data['weekday'], 'enabled': data['enabled'], 'missed_policy': data['missed_policy'],
            'updated_at': _iso(data['updated_at'])}
    for key in ('run_at', 'interval_minutes'):
        if data.get(key):
            item[key] = data[key]
    for key in _SCHEDULE_TIMES:
        if data.get(key):
            item[key] = _iso(data[key])
    if data.get('last_outcome'):
        item['last_outcome'] = data['last_outcome']
    return item


def _schedule_of(schedule_id):
    if not schedule_id:
        return None
    with _v2().reading() as connection:
        return _execution_api().get_schedule(connection, schedule_id)


def _list_schedules(project_id=None):
    with _v2().reading() as connection:
        found = _execution_api().list_schedules(connection, project_id)
    return [_schedule_dict(s) for s in found]


def _save_schedule(item, expected_updated_at=_UNSET):
    item = copy.deepcopy(item)
    project_id = _owner_project(item, [('suites', item.get('suite_id'))])
    if not project_id:
        raise ValueError('La programación necesita un proyecto')
    current = _schedule_of(item.get('id'))
    if expected_updated_at is not _UNSET and (_iso(current.updated_at) if current else None) != expected_updated_at:
        raise ConflictError('Otra persona modificó este registro mientras lo editabas. Recarga la página y vuelve a aplicar tus cambios.')
    parts = schedule_parts(item)
    if current is None:
        payload = dict(parts, id=item['id']) if item.get('id') else parts
        saved = _v2().invoke('execution.schedules.create', payload, project_id=project_id)
    else:
        if current.project_id != project_id:
            raise ValueError('Una programación no cambia de proyecto')
        saved = _v2().invoke('execution.schedules.update', dict(parts, schedule_id=current.id), project_id=project_id)
    return _schedule_dict(saved['schedule'])


def _delete_schedule(schedule_id):
    found = _schedule_of(schedule_id)
    if found is not None:
        _v2().invoke('execution.schedules.delete', {'schedule_id': found.id}, project_id=found.project_id)


def get_spec_implementation(spec_id, project_id):
    """The capability's view of a specification's implementation: {implementation, specification_version, outdated}."""
    return _v2().invoke('materialization.implementations.for_specification', {'specification_id': spec_id},
                        project_id=project_id)


def _spec_payload(title, story_id, feature_id, preconditions, priority, type, custom_fields, criteria_ids, schema_key,
                  project_id):
    story = get_story(story_id)
    if story_id and story is None:
        raise ValueError('Historia de usuario inexistente')
    if feature_id and get('features', feature_id) is None:
        raise ValueError('Funcionalidad inexistente')
    from feid_quality.modules.representation import api as representation
    with _v2().reading() as connection:
        schema = representation.resolve_schema(connection, project_id, schema_key)
    declared = {f.key for f in schema.fields}
    custom = _clean_custom_fields(custom_fields)
    return {'title': title, 'preconditions': (preconditions or '').strip(),
            'priority': (priority if priority in PRIORITIES else 'medium').upper(),
            'test_type': (type if type in TEST_CASE_TYPES else 'functional').upper(), 'feature_id': feature_id or None,
            'attributes': {k: v for k, v in custom.items() if k in declared or v not in (None, '', [], {})},
            'verifies': {'requirement_id': story_id or None,
                         'criterion_ids': _clean_criteria_ids(criteria_ids, story)}}


def create_test_case_spec(title, project_id, story_id=None, feature_id=None, preconditions='', steps=None,
                          priority='medium', type='functional', linked_case_id=None, source='manual', custom_fields=None,
                          input_template_id=None, criteria_ids=None, *, spec_id=None, actor=None):
    title = (title or '').strip()
    if not title:
        raise ValueError('El título del caso de prueba es obligatorio')
    if linked_case_id and get('cases', linked_case_id) is None:
        raise ValueError('Caso API/UI inexistente')
    schema_key = _spec_schema_key(project_id, input_template_id)
    payload = _spec_payload(title, story_id, feature_id, preconditions, priority, type, custom_fields, criteria_ids,
                            schema_key, project_id)
    content, how = _spec_steps(steps)
    payload.update(steps=content, schema_ref=schema_key,
                   source=(source if source in STORY_SOURCES else 'manual').upper())
    if spec_id:
        payload['id'] = spec_id
    saved = _v2().invoke('test_design.specifications.create', payload, project_id=project_id, actor=actor)
    saved_how = save_spec_implementation(saved['id'], project_id,
                                         {step['id']: h for step, h in zip(saved['steps'], how)}, linked_case_id)
    return _spec_dict(saved, saved_how)


def update_test_case_spec(spec_id, title, story_id=None, feature_id=None, preconditions='', steps=None,
                          priority='medium', type='functional', linked_case_id=None, status=None, custom_fields=None,
                          input_template_id=None, criteria_ids=None):
    spec = get_test_case_spec(spec_id)
    if spec is None:
        raise ValueError('Caso de prueba inexistente')
    title = (title or '').strip()
    if not title:
        raise ValueError('El título del caso de prueba es obligatorio')
    if linked_case_id and get('cases', linked_case_id) is None:
        raise ValueError('Caso API/UI inexistente')
    pid = spec['project_id']
    # a specification keeps the schema it was captured with (as stories do)
    payload = _spec_payload(title, story_id, feature_id, preconditions, priority, type, custom_fields, criteria_ids,
                            spec['input_template_id'], pid)
    from feid_quality.modules.test_design import api as test_design
    with _v2().reading() as connection:
        stored_legacy = test_design.get_specification(connection, spec_id).attributes.get('legacy')
    if stored_legacy:
        payload['attributes']['legacy'] = stored_legacy
    content, how = _spec_steps(steps)
    payload.update(specification_id=spec_id, steps=content)
    saved = _v2().invoke('test_design.specifications.update', payload, project_id=pid)
    if status in ('draft', 'ready') and status != spec['status']:
        if status == 'ready' and saved['lifecycle_status'] != 'APPROVED':
            saved = _v2().invoke('test_design.specifications.approve', {'specification_id': spec_id}, project_id=pid)
        elif status == 'draft' and saved['lifecycle_status'] != 'DRAFT':
            saved = _v2().invoke('test_design.specifications.transition', {'specification_id': spec_id, 'to': 'DRAFT'},
                                 project_id=pid)
    saved_how = save_spec_implementation(spec_id, pid, {step['id']: h for step, h in zip(saved['steps'], how)},
                                         linked_case_id)
    return _spec_dict(saved, saved_how)


def delete_test_case_spec(spec_id):
    """Its implementation goes with it (the capability removes both)."""
    spec = get_test_case_spec(spec_id)
    if spec is None:
        raise ValueError('Caso de prueba inexistente')
    _v2().invoke('test_design.specifications.delete', {'specification_id': spec_id}, project_id=spec['project_id'])


def _last_run_for_test_case_spec(spec):
    """Estado de la última corrida de un Caso de prueba de Especificación: si está ligado a mano a un Caso
    API/UI (`linked_case_id`), el de ese caso; si no, el del Flujo que se haya materializado solo (steps API
    probados con éxito, ver materialize_spec_steps_as_flow) — `suites.materialized_from == spec['code']`. Un
    Caso de prueba puede llegar a tener los dos caminos; el enlace manual manda si existe."""
    if spec.get('linked_case_id'):
        return last_run_for_case(spec['linked_case_id']), True
    code = spec.get('code')
    if not code:
        return None, False
    flow = next((f for f in list_project_items('suites', spec['project_id']) if f.get('materialized_from') == code), None)
    return (last_run_for_suite(flow['id']), True) if flow else (None, False)


def story_coverage(story_id):
    """Matriz de pruebas de una HU: sus Casos de prueba y, para los que ya están automatizados (ligados a mano
    a un Caso API/UI, o con un Flujo materializado desde sus propios steps), el estado de su última corrida —
    mismo espíritu que feature_health, a nivel de Historia."""
    story = get_story(story_id)
    if story is None:
        raise ValueError('Historia de usuario inexistente')
    specs = [s for s in list_test_case_specs(story['project_id']) if s.get('story_id') == story_id]
    rows = []
    for s in specs:
        last_run, automated = _last_run_for_test_case_spec(s)
        rows.append({'spec': s, 'last_run': last_run, 'automated': automated})
    automated = sum(1 for r in rows if r['automated'])
    passing = sum(1 for r in rows if r['last_run'] and r['last_run']['status'] == 'passed')
    return {'story': story, 'rows': rows, 'total': len(rows), 'automated': automated, 'passing': passing}


STEP_TYPES = ('manual', 'api', 'ui')


def _clean_step_kv(value):
    """Mismo criterio que _clean_custom_fields: dict str->str, descarta claves vacías. Para los pares de
    negocio (`data`) y el mapping (campo de negocio -> ubicación técnica) de un step."""
    result = {}
    for key, v in (value or {}).items():
        key = (key or '').strip()
        if key:
            result[key] = v
    return result


def _clean_step_technical(value, step_type):
    """La parte «técnica» de un step (ver pages/test_case_specs.py: step_config_dialog) — reusa el MISMO
    esquema que ya usan los Casos ejecutables (ver cases.py/ui_cases.py), nunca uno inventado aparte: un step
    con su técnica completa es, literalmente, un Caso ejecutable en borrador. No valida nada acá (la
    validación en vivo ya la hace assertion_rows/validate_assertion_rule en el editor — igual que un Caso real
    tampoco se valida centralizado en core.py). Nunca importa `automation` acá (automation.py ya importa
    core.py — importarlo de vuelta sería un ciclo); por eso la limpieza del lado UI es genérica, no la valida
    contra STEP_ACTIONS (esa validación vive en automation.validate_steps, del lado de la UI)."""
    value = value if isinstance(value, dict) else {}
    if step_type == 'api':
        cleaned = {'method': value.get('method') if value.get('method') in HTTP_METHODS else 'GET',
                  'path': (value.get('path') or '').strip(),
                  'headers': _clean_step_kv(value.get('headers')), 'query': _clean_step_kv(value.get('query')),
                  'variables': _clean_step_kv(value.get('variables')), 'body': value.get('body'),
                  'extract': value.get('extract') if isinstance(value.get('extract'), list) else [],
                  'assertions': value.get('assertions') if isinstance(value.get('assertions'), list) else []}
        # «Prueba de éxito» de la última ejecución (ver pages/test_case_specs.py: run_step) — internos, nunca
        # editados a mano, por eso se preservan tal cual si vienen, sin validar su forma. Sirven para que
        # materialize_spec_steps_as_flow sepa qué steps ya se probaron y con qué ambiente, y para invalidar esa
        # prueba por snapshot (ver _step_is_proven) en vez de tener que resetearla a mano en cada widget que
        # edita la técnica.
        if value.get('last_run_status') == 'passed':
            cleaned['last_run_status'] = 'passed'
            cleaned['last_run_environment_id'] = value.get('last_run_environment_id')
            cleaned['last_run_snapshot'] = value.get('last_run_snapshot')
        return cleaned
    if step_type == 'ui':
        action = (value.get('action') or '').strip()
        if not action:
            return {}
        cleaned = {'action': action}
        locator = value.get('locator')
        if isinstance(locator, dict) and (locator.get('by') or '').strip():
            cleaned['locator'] = {'by': locator['by'].strip(), 'value': (locator.get('value') or '').strip(),
                                  'role': (locator.get('role') or '').strip()}
        for key in ('value', 'expected', 'url'):
            v = (value.get(key) or '').strip()
            if v:
                cleaned[key] = v
        return cleaned
    return {}   # 'manual': sin sección técnica


def _clean_test_steps(steps):
    result = []
    for entry in (steps or []):
        if not isinstance(entry, dict):
            continue
        action = (entry.get('action') or '').strip()
        expected = (entry.get('expected') or '').strip()
        step_type = entry.get('type') if entry.get('type') in STEP_TYPES else 'manual'
        data = _clean_step_kv(entry.get('data'))
        mapping = _clean_step_kv(entry.get('mapping'))
        technical = _clean_step_technical(entry.get('technical'), step_type)
        if not (action or expected or data or mapping or technical):
            continue
        step = {'action': action, 'expected': expected, 'type': step_type, 'data': data, 'mapping': mapping,
                'technical': technical}
        if entry.get('id'):
            step['id'] = entry['id']
        result.append(step)
    return result


STEP_TECHNICAL_API_KEYS = ('method', 'path', 'headers', 'query', 'variables', 'body', 'extract', 'assertions')


def _step_is_proven(technical):
    """Un step API cuenta como «ya probado» solo si la ÚLTIMA ejecución exitosa (ver run_step en
    pages/test_case_specs.py) coincide EXACTAMENTE con la técnica actual — si se editó cualquier cosa después
    de probarlo (method/path/headers/body/aserciones/...), el snapshot ya no calza y deja de contar, sin que
    haga falta invalidar el flag a mano en cada widget que edita la técnica."""
    if technical.get('last_run_status') != 'passed':
        return False
    snapshot = technical.get('last_run_snapshot')
    current = {k: technical.get(k) for k in STEP_TECHNICAL_API_KEYS}
    return snapshot == current


def _upsert_by_field(table, project_id, field, value, fields):
    """Como `import_spec` en app/agent.py (ltw.spec/1), pero busca por un campo estable propio (`field`) en
    vez de por `name` — así el `name` visible puede volverse más descriptivo con el tiempo (p. ej. si cambia
    el texto del step) sin que se pierda la identidad del registro ya materializado y se duplique."""
    existing = next((item for item in list_project_items(table, project_id) if item.get(field) == value), None)
    merged = {**(existing or {}), **fields}
    if existing:
        merged['id'] = existing['id']
    return merged


def _truncate_label(text, limit=30):
    """Trunca un texto a ~`limit` caracteres (con '…') para que un nombre compuesto siga siendo corto."""
    text = (text or '').strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def _step_short_label(step):
    """Resumen corto y legible del step (su `action`) para usar en el nombre del Caso materializado."""
    return _truncate_label(step.get('action'))


def _materialized_step_name(tc, story, index, step):
    """HU · Criterio · TC · Paso N · resumen corto del step — cada segmento se omite si no aplica (sin
    Historia ligada, sin criterio ligado, o sin texto de step). `story` ya viene resuelta (o None)."""
    parts = []
    if story and story.get('code'):
        parts.append(story['code'])
    criteria_ids = tc.get('criteria_ids') or []
    if story and criteria_ids:
        criterion = next((c for c in (story.get('criteria') or []) if c['id'] == criteria_ids[0]), None)
        if criterion and criterion.get('code'):
            parts.append(criterion['code'])
    parts.append(tc['code'])
    parts.append(f'Paso {index}')
    label = _step_short_label(step)
    if label:
        parts.append(label)
    return ' · '.join(parts)


def materialize_spec_steps_as_flow(tc):
    """Upsertea (nunca duplica) un Caso API por cada step `type == 'api'` de este Caso de prueba que ya se
    haya ejecutado con éxito (ver _step_is_proven), y los agrupa en un Flujo — este SIEMPRE mapea contra un
    contenedor (un Flujo), nunca contra un Caso suelto, incluso con un único step técnico. El nombre visible
    de cada Caso/Flujo es descriptivo (HU/Criterio/TC/Paso/resumen, ver _materialized_step_name) pero la
    identidad para no duplicar es un campo estable aparte (`materialized_from`), para que ese nombre pueda
    cambiar (p. ej. si se edita el texto del step) sin perder el registro ya materializado. Devuelve el
    Flujo guardado, o None si no aplica (sin `code`, o ningún step probado). Pensado para llamarse justo
    después de guardar el Caso de prueba (ver pages/test_case_specs.py: save()), nunca desde
    create/update_test_case_spec — toca otras tablas, es un efecto aparte, explícito."""
    code = tc.get('code')
    if not code:
        return None
    project_id = tc['project_id']
    story = get_story(tc.get('story_id'))
    case_ids, first_environment_id = [], None
    for index, step in enumerate((tc.get('steps') or []), start=1):
        technical = step.get('technical') or {}
        if step.get('type') != 'api' or not _step_is_proven(technical):
            continue
        origin = f'{code}#{index}'
        existing = next((c for c in list_project_items('cases', project_id) if c.get('materialized_from') == origin), None)
        existing_tags = set(existing.get('tags') or []) if existing else set()
        doc = _upsert_by_field('cases', project_id, 'materialized_from', origin, {
            'name': _materialized_step_name(tc, story, index, step), 'type': 'api', 'project_id': project_id,
            'materialized_from': origin,
            'method': technical.get('method', 'GET'), 'path': technical.get('path', ''),
            'headers': technical.get('headers', {}), 'query': technical.get('query', {}),
            'variables': technical.get('variables', {}), 'body': technical.get('body'),
            'extract': technical.get('extract', []), 'assertions': technical.get('assertions', []),
            'tags': sorted(existing_tags | {'especificación'})})
        saved_case = save('cases', doc)
        case_ids.append(saved_case['id'])
        if first_environment_id is None:
            first_environment_id = technical.get('last_run_environment_id')
    if not case_ids:
        return None
    flow_steps = [{'case_id': cid, 'alias': f'paso-{n}', 'environment_id': None, 'enrich': []}
                 for n, cid in enumerate(case_ids, start=1)]
    flow_parts = [story['code']] if story and story.get('code') else []
    flow_parts.append(code)
    title_label = _truncate_label(tc.get('title'))
    if title_label:
        flow_parts.append(title_label)
    flow_name = ' · '.join(flow_parts)
    existing_suite = next((s for s in list_project_items('suites', project_id) if s.get('materialized_from') == code), None)
    suite = save_suite(flow_name, first_environment_id, [], project_id, id=(existing_suite or {}).get('id'), steps=flow_steps,
                       on_failure='continue', retries=0, retry_delay_s=0, variables={}, feature_id=None, draws=[])
    suite['materialized_from'] = code
    return save('suites', suite)


# --------------------------------------------------------------------------- plantillas (biblioteca global +
# propias por proyecto): `project_id=None` = global. `body` es un ÁRBOL ordenado de nodos — nunca un motor de
# plantillas tipo Jinja, no hace falta para esto. Cada nodo:
#   {'id', 'kind': 'field'|'group', 'label', 'width': 'full'|'half' (solo con efecto en plantillas de salida),
#    # kind == 'field':
#    'field_key', 'field_type': None | uno de CUSTOM_FIELD_TYPES
#       # field_type es None SOLO para un campo FIJO conocido (KNOWN_FIELDS_BY_APPLIES_TO) — ese sigue usando su
#       # editor/renderer especializado ya construido (as_a/i_want/so_that, criterios Gherkin, DoR/DoD, pasos de
#       # Caso de prueba, ...). Para un campo NUEVO que la plantilla define, field_type es obligatorio.
#    # kind == 'group' (una sección o subsección — anidable sin límite de profundidad):
#    'as_tab': bool,   # solo con efecto en plantillas de salida: True => pestaña propia en el visor interactivo
#    'children': [...]}  # nodos del mismo tipo
# Una plantilla vieja (antes de este esquema) solo tenía `{'field': clave, 'label': etiqueta}` planos — `_clean_
# template_body` los sigue aceptando y los sube de versión automáticamente (ver abajo), así que no hace falta
# ninguna migración de datos.

TEMPLATE_KINDS = ('input', 'output')
TEMPLATE_APPLIES_TO = ('user_story', 'test_case', 'report')


                                              # atributo de la Historia (la relación ya vive en test_case_specs.
                                              # story_id), solo una sección que una plantilla de entrada puede
                                              # ubicar en su árbol, igual que 'given'/'when'/'then' no aplican a
                                              # todas las plantillas de HU.

# Las 7 plantillas globales por defecto viven en default_spec_templates.json (al lado de este archivo, NO en
# ROOT/data — ese es el directorio de datos de runtime, gitignored) — versionado, legible y editable sin tocar
# Python. seed_default_spec_templates() las sincroniza en SQLite sin condición en cada arranque (ver abajo); el
# JSON es la fuente de verdad real, la fila en la base es solo una copia materializada para que las páginas la
# consulten igual que a cualquier plantilla propia de un proyecto (mismo core.list_items/core.get).
DEFAULT_SPEC_TEMPLATES = []   # every built-in template moved to feid_quality.modules.representation (E5.2-E5.4)




def _clean_linked_story_fields(value, applies_to, project_id):
    """Solo tiene sentido en una plantilla de ENTRADA de Caso de prueba: por cada plantilla «padre» de
    Historia de usuario elegida, qué campos suyos se traen al previsualizador del Caso de prueba (ver
    pages/test_case_specs.py). Se descarta por completo si la plantilla no es de ese tipo, y dentro de lo que
    queda, se descarta cualquier plantilla padre que ya no sea visible para el proyecto y cualquier
    field_key que ya no exista en el body ACTUAL de esa plantilla padre — así nunca queda apuntando a algo
    borrado. No se propaga al promover/adoptar (ver promote_template/adopt_template): referencia plantillas de
    ESTE proyecto, y un proyecto distinto (u otro nivel, global) no tiene ese mismo «padre» disponible."""
    if applies_to != 'test_case' or not value:
        return {}
    parents = {t['id']: t for t in visible_templates('input', 'user_story', project_id)}
    result = {}
    for parent_id, field_keys in (value or {}).items():
        parent = parents.get(parent_id)
        if parent is None:
            continue
        valid_keys = template_field_keys(parent.get('body'))
        kept = [k for k in (field_keys or []) if k in valid_keys]
        if kept:
            result[parent_id] = kept
    return result










def get_default_template_id(project_id, applies_to):
    """La plantilla de ENTRADA que usan, por defecto, las Historias/Casos de prueba NUEVOS de este proyecto
    para `applies_to` ('user_story'|'test_case') — None si el proyecto no fijó ninguna (ver set_default_template),
    en cuyo caso el caller sigue con su heurístico de siempre (ver user_stories.py/test_case_specs.py)."""
    project = get_project(project_id)
    return (project or {}).get('default_templates', {}).get(applies_to)


def set_default_template(project_id, applies_to, template_id):
    """Fija la plantilla por defecto de este proyecto para `applies_to` — un solo default activo a la vez por
    tipo (fijar uno nuevo reemplaza al anterior, no hace falta "quitarlo" antes). Solo Historias de usuario y
    Casos de prueba tienen default (ver get_default_template_id); un Reporte se elige a mano cada vez que se
    exporta/visualiza, nunca queda ligado a un registro, así que "por defecto" no aplica ahí."""
    if applies_to not in ('user_story', 'test_case'):
        raise ValueError('Solo Historias de usuario y Casos de prueba tienen plantilla por defecto')
    project = get_project(project_id)
    if project is None:
        raise ValueError('Proyecto inexistente')
    template = get_input_template(template_id)
    if template is None or template.get('kind') != 'input' or template.get('applies_to') != applies_to:
        raise ValueError('Plantilla inválida para este tipo')
    if not any(t['id'] == template_id for t in visible_input_templates(applies_to, project_id)):
        raise ValueError('Esa plantilla no está disponible para este proyecto')
    defaults = dict(project.get('default_templates') or {})
    defaults[applies_to] = template_id
    _set_project_setting(project_id, 'default_templates', defaults)


CODE_APPLIES_TO_TABLE = {'user_story': 'user_stories', 'test_case': 'test_case_specs'}
CODE_APPLIES_TO = ('user_story', 'test_case', 'criterion')


def get_id_prefix(project_id, applies_to):
    """Prefijo de identificador ('HU', 'TC', 'CA', ...) que este proyecto usa para `applies_to`
    ('user_story'|'test_case'|'criterion') — None si el proyecto nunca lo configuró (entonces sus registros
    no tienen `code`, ver next_record_code)."""
    project = get_project(project_id)
    return (project or {}).get('id_prefixes', {}).get(applies_to)


def set_id_prefix(project_id, applies_to, prefix):
    """Fija el prefijo de identificador del proyecto para `applies_to` y, la PRIMERA vez que se fija, numera
    retroactivamente (por orden de creación) los registros que ya existan sin `code`. Una vez que el proyecto
    ya tiene algún registro con `code` asignado para este tipo, el prefijo queda bloqueado — no se puede
    cambiar ni re-disparar el backfill, para no mezclar dos prefijos distintos en el mismo proyecto/tipo.
    `criterion` no tiene tabla propia (vive anidado en `criteria` de cada Historia) — se numera recorriendo
    las Historias del proyecto por orden de creación y, dentro de cada una, sus criterios en orden."""
    if applies_to not in CODE_APPLIES_TO:
        raise ValueError('Solo Historias de usuario, Casos de prueba y Criterios tienen identificador')
    prefix = (prefix or '').strip().upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9-]{0,9}', prefix or ''):
        raise ValueError('El prefijo debe tener entre 1 y 10 caracteres: letras, números o guión')
    project = get_project(project_id)
    if project is None:
        raise ValueError('Proyecto inexistente')
    if project['id_counters'].get(applies_to, 0) > 0:
        raise ValueError('El identificador de este tipo ya está en uso en este proyecto — no se puede cambiar el prefijo')
    if applies_to in ('user_story', 'criterion'):
        # Stories and criteria live in the new database: the capability sets the prefix and numbers what exists.
        _v2().invoke('requirements.codes.configure', {'artifact_type': V1_CODE_TYPES[applies_to], 'prefix': prefix},
                     project_id=project_id)
        return
    _v2().invoke('test_design.codes.configure', {'prefix': prefix}, project_id=project_id)   # so do test cases (E6.1)


def next_record_code(project_id, applies_to):
    """Código a asignar a un registro NUEVO ('HU-004', ...) — None si el proyecto no configuró prefijo para
    `applies_to` (ver set_id_prefix), en cuyo caso el registro simplemente no tiene `code`."""
    project = get_project(project_id)
    if not (project or {}).get('id_prefixes', {}).get(applies_to):
        return None
    codes = _v2().invoke('projects.codes.next', {'artifact_type': V1_CODE_TYPES[applies_to]}, project_id=project_id)['codes']
    return codes[0] if codes else None




















_SCHEMA_TYPE_OF = {'user_story': 'REQUIREMENT', 'test_case': 'TEST_SPECIFICATION'}
_APPLIES_TO_OF = {v: k for k, v in _SCHEMA_TYPE_OF.items()}


def _schema_templates(project_id, applies_to):
    """Input templates (stories E5.2, test cases E5.4): the schemas the project sees, in the v1 template shape."""
    from feid_quality.modules.representation import api as representation
    from feid_quality.shared_kernel.artifacts import ArtifactType
    from . import v2_templates
    with _v2().reading() as connection:
        found = representation.list_schemas(connection, project_id, ArtifactType(_SCHEMA_TYPE_OF[applies_to]))
    return [v2_templates.template_from_schema(s, applies_to) for s in found if s.status.value != 'ARCHIVED']


def _story_schema_templates(project_id):
    return _schema_templates(project_id, 'user_story')


def _with_story_schema_keys(template):
    """A test case template names, in `linked_story_fields`, the story templates whose fields it echoes; since E5.2
    stories record their schema key, so a v1 template id there is translated with the migration map."""
    linked = (template or {}).get('linked_story_fields')
    if not linked:
        return template
    mapping = ((_v2().ledger().get('schemas') or {}).get('template_map') or {})
    return dict(template, linked_story_fields={mapping.get(k, k): v for k, v in linked.items()})


def _output_templates(project_id):
    """Output templates (E5.3): the document templates the project sees, in the v1 template shape."""
    from feid_quality.modules.representation import api as representation
    from . import v2_templates
    with _v2().reading() as connection:
        found = representation.list_documents(connection, project_id)
    return [v2_templates.template_from_document(d) for d in found
            if d.status.value == 'ACTIVE' and d.target.value == 'SPECIFICATION']


def get_output_template(template_id, project_id=None):
    """An output template by its id: a document key since E5.3."""
    if not template_id:
        return None
    project_id = project_id or get_active_project_id()
    return next((t for t in _output_templates(project_id) if t['id'] == template_id), None)


def _is_schema_key(template_id):
    """Schema keys are snake_case; v1 template ids are UUIDs (always with dashes)."""
    return bool(template_id) and '-' not in template_id


def visible_templates(kind, applies_to, project_id):
    """Plantillas que un selector (de entrada o de salida) debe ofrecer para ESTE proyecto: las propias del
    proyecto, más las globales que todavía no adoptó (ver adopt_template) — create_project() adopta de entrada
    cada plantilla global `is_builtin`, así que sin este filtro cada una aparecería DOS veces (la global y la
    copia propia recién clonada, con el mismo nombre) apenas se crea un proyecto."""
    if kind == 'input' and applies_to in _SCHEMA_TYPE_OF:
        return _schema_templates(project_id, applies_to)
    if kind == 'output':
        return _output_templates(project_id)
    return []   # every template is a schema or a document since E5.4: nothing else to offer




def visible_input_templates(applies_to, project_id):
    """Plantillas de ENTRADA visibles para Historias/Casos de prueba: unión de las clásicas (spec_templates,
    kind='input' -- su editor dedicado ya no existe, quedan como dato de solo lectura) y las nuevas
    (Diseñador, ver _domain_input_templates). Mismo shape legacy en ambas, así el resto de user_stories.py/
    test_case_specs.py/common.render_template_tree no distingue el origen."""
    return visible_templates('input', applies_to, project_id)


def get_input_template(template_id):
    """Una Plantilla de ENTRADA por id, sea cual sea su origen -- usar donde antes se hacía
    `get('spec_templates', id)` para resolver la Plantilla de entrada de una Historia/Caso de prueba ya
    guardado (`input_template_id`, que puede apuntar a cualquiera de los dos orígenes)."""
    if not template_id:
        return None
    if not _is_schema_key(template_id):   # a v1 template id kept by a v1 record: the schema it became
        template_id = ((_v2().ledger().get('schemas') or {}).get('template_map') or {}).get(template_id, template_id)
    if _is_schema_key(template_id):   # input templates are schemas since E5.2/E5.4: the id is the schema key
        from feid_quality.modules.representation import api as representation
        from . import v2_templates
        with _v2().reading() as connection:
            found = representation.list_schemas(connection, None) + [
                s for p in list_projects() for s in representation.list_schemas(connection, p['id']) if s.project_id]
        match = next((s for s in found if s.key == template_id), None)
        return v2_templates.template_from_schema(match, _APPLIES_TO_OF[match.artifact_type.value]) if match else None
    return None   # an unknown v1 template: the v1 template tables are no longer read (E5.4)


def template_top_level_groups(body):
    """Normaliza el PRIMER NIVEL de un `body` ya limpio a una lista de grupos — cada uno garantizado
    `{'id', 'kind': 'group', 'label', 'icon', 'children'}` — para que una página (Historia de usuario, Caso de
    prueba) pueda construir un riel de pestañas dinámico, una por grupo de primer nivel. Los campos sueltos de
    la raíz (una plantilla vieja, o cualquiera que no envuelva sus campos en secciones) se AGRUPAN consecutivos
    en un único grupo implícito «General» — no uno por campo — para que una plantilla totalmente plana siga
    viéndose como un solo panel, igual que el comportamiento de siempre; solo una plantilla que de verdad
    declara varias secciones (`kind: 'group'`) obtiene varias pestañas. Los grupos ANIDADOS (no de primer
    nivel) no se tocan: siguen siendo subtítulos visuales dentro de su pestaña, vía render_template_tree."""
    groups = []
    pending = []

    def flush():
        if pending:
            groups.append({'id': f'__implicit_{len(groups)}__', 'kind': 'group', 'label': 'General',
                           'icon': None, 'children': list(pending)})
            pending.clear()

    for node in (body or []):
        if not isinstance(node, dict):
            continue
        if node.get('kind') == 'group':
            flush()
            groups.append({'id': node.get('id'), 'kind': 'group', 'label': node.get('label') or 'Sección',
                           'icon': node.get('icon'), 'children': node.get('children') or []})
        elif node.get('kind') == 'field':
            pending.append(node)
    flush()
    return groups


def pair_rows(nodes):
    """Agrupa nodos HERMANOS consecutivos con `width == 'half'` de dos en dos (fila de 2 columnas); el resto,
    uno por fila — layout compartido por el documento EXPORTADO (spec_report._render_sections_html) y por el
    panel de Campos en vivo (pages/common.render_template_tree): el mismo `width` de un nodo decide lo mismo
    en los dos lugares, no son dos conceptos separados."""
    rows, i = [], 0
    while i < len(nodes):
        node = nodes[i]
        if node.get('width') == 'half' and i + 1 < len(nodes) and nodes[i + 1].get('width') == 'half':
            rows.append([node, nodes[i + 1]])
            i += 2
        else:
            rows.append([node])
            i += 1
    return rows


_WIDTH_TO_COL_SPAN = {'full': 12, 'half': 6}


# The 12-column grid moved to the document engine (E5.3); the v1 keeps these names.
def node_col_span(node):
    return rendering.col_span(node)


def pack_grid_rows(nodes, columns=12):
    return rendering.pack_grid_rows(nodes, columns)




























def save_custom_field_file(raw_bytes, filename, content_type=None):
    """Guarda el archivo de un campo custom tipo imagen/adjunto en core.ARTIFACTS (la misma carpeta que ya usan
    capturas/videos de evidencia) — nunca el blob inline en el registro. El nombre arranca con un uid propio
    (no reutiliza ningún run_id de 'runs') para que evidence_path lo pueda servir vía /evidence/{id}/{filename}
    exigiendo solo que el nombre de archivo empiece con ese id, igual que ya hace con las capturas de pantalla."""
    initialize()
    file_id = uid()
    safe_name = re.sub(r'[\\/:*?"<>|]+', '_', filename or 'archivo').strip() or 'archivo'
    target = ARTIFACTS / f'{file_id}-{safe_name}'
    target.write_bytes(raw_bytes)
    return {'id': file_id, 'filename': safe_name, 'content_type': content_type or '', 'size': len(raw_bytes)}


def _clean_custom_fields(custom_fields):
    """Valores de los campos custom definidos por la plantilla de entrada activa — el tipo con el que se
    editaron viaja implícito en la FORMA del valor (string/lista/tabla/referencia de archivo), nunca se vuelve a
    inferir de ninguna plantilla en particular al leer: si una plantilla distinta define esa misma field_key con
    otro tipo, el renderer que la lee es quien decide tratar una forma inesperada como vacía (ver spec_report.py
    y render_template_tree en pages/common.py) — nunca asume la forma, nunca revienta."""
    result = {}
    for key, value in (custom_fields or {}).items():
        key = (key or '').strip()
        if key:
            result[key] = value
    return result






def suite_steps(suite):
    """The suite's ordered steps. Suites saved without explicit steps get one default step per case."""
    if suite.get('steps'):
        return copy.deepcopy(suite['steps'])
    taken, steps = [], []
    for case_id in suite.get('case_ids', []):
        alias = slugify_alias((get('cases', case_id) or {}).get('name') or 'paso', taken)
        taken.append(alias)
        steps.append({'case_id': case_id, 'alias': alias, 'environment_id': None, 'enrich': []})
    return steps


def save_suite(name, environment_id, case_ids, project_id=None, **options):
    """Creates/updates a suite after checking that environment and cases share its project.

    options: id, on_failure ('continue'|'stop'), retries, retry_delay_s, variables, feature_id (qué capacidad de
             negocio valida este flujo; opcional),
             steps (list of {case_id, alias, environment_id, enrich}: a flow across modules; replaces case_ids),
             created_by (id de `users` que lo creó; quien llama decide si preservarlo en una edición o asignarlo
             recién, igual que ya hace con `id`), expected_updated_at (refuse the write if someone else saved
             the suite meanwhile), chat (el mapeo {message_path, thread_request_path, thread_response_path,
             reply_path, options_path} con el que se grabó, si este Flujo salió de una conversación — así
             «Retomar un Flujo guardado» funciona sin depender de qué chat esté abierto en pantalla; si no se
             pasa en una edición, se conserva el que ya tenía guardado).
    """
    steps = options.get('steps')
    if steps is not None:
        case_ids = [step.get('case_id') for step in steps]
    if not (name or '').strip():
        raise ValueError('El nombre de la suite es obligatorio')
    environment = get('environments', environment_id)
    if environment is None:
        raise ValueError('Ambiente inexistente')
    if not case_ids:
        raise ValueError('Selecciona al menos un caso')
    if project_id is not None and environment.get('project_id') != project_id:
        raise ValueError('El ambiente no pertenece al proyecto activo')
    for case_id in case_ids:
        case = get('cases', case_id)
        if case is None:
            raise ValueError('Caso inexistente')
        if project_id is not None and case.get('project_id') != project_id:
            raise ValueError('Un caso no pertenece al proyecto activo')
    on_failure = options.get('on_failure', 'continue')
    if on_failure not in ('continue', 'stop'):
        raise ValueError('Política de fallo inválida')
    retries = int(options.get('retries', 0))
    if not 0 <= retries <= 5:
        raise ValueError('Los reintentos deben estar entre 0 y 5')
    delay = float(options.get('retry_delay_s', 0))
    if not 0 <= delay <= 300:
        raise ValueError('La espera entre reintentos debe estar entre 0 y 300 s')
    variables = options.get('variables') or {}
    if not isinstance(variables, dict):
        raise ValueError('Las variables de suite deben ser un objeto')
    seq_start = options.get('seq_start')
    if seq_start not in (None, ''):
        try:
            seq_start = int(seq_start)
        except (TypeError, ValueError):
            raise ValueError('El consecutivo inicial debe ser un número entero')
    else:
        seq_start = None
    feature_id = options.get('feature_id') or None
    if feature_id:
        feature = get('features', feature_id)
        if feature is None:
            raise ValueError('Funcionalidad inexistente')
        if project_id is not None and feature.get('project_id') != project_id:
            raise ValueError('La funcionalidad no pertenece al proyecto activo')
    draws = _validated_draws(options.get('draws') or [], project_id)
    item = {'name': name.strip(), 'environment_id': environment_id, 'case_ids': list(case_ids),
            'on_failure': on_failure, 'retries': retries, 'retry_delay_s': delay, 'variables': variables,
            'seq_start': seq_start, 'feature_id': feature_id, 'draws': draws, 'created_by': options.get('created_by')}
    if steps is not None:
        item['steps'] = _validated_steps(steps, environment, project_id)
    if options.get('id'):
        item['id'] = options['id']
        if 'chat' in options:
            item['chat'] = options['chat']
        else:
            existing = get('suites', options['id'])
            if existing and existing.get('chat'):
                item['chat'] = existing['chat']
    elif options.get('chat'):
        item['chat'] = options['chat']
    if project_id is not None:
        item['project_id'] = project_id
    if 'expected_updated_at' in options:
        return save('suites', item, expected_updated_at=options['expected_updated_at'])
    return save('suites', item)


def _validated_steps(steps, default_environment, project_id):
    clean, taken = [], []
    for index, step in enumerate(steps, 1):
        alias = (step.get('alias') or '').strip() or slugify_alias((get('cases', step['case_id']) or {}).get('name') or 'paso', taken)
        if not ALIAS_RE.fullmatch(alias):
            raise ValueError(f'Paso {index}: el nombre «{alias}» no es válido (letras, números, _ y -; máx. 41)')
        if alias in taken:
            raise ValueError(f'Paso {index}: el nombre «{alias}» está repetido en la suite')
        env_id = step.get('environment_id') or None
        if env_id:
            env = get('environments', env_id)
            if env is None:
                raise ValueError(f'Paso {index}: ambiente inexistente')
            if project_id is not None and env.get('project_id') != project_id:
                raise ValueError(f'Paso {index}: el ambiente no pertenece al proyecto de la suite')
        problems = validate_enrichment(step.get('enrich') or [], taken)
        if problems:
            raise ValueError(f'Paso {index} («{alias}»): ' + '; '.join(problems))
        taken.append(alias)
        clean.append({'case_id': step['case_id'], 'alias': alias, 'environment_id': env_id, 'enrich': copy.deepcopy(step.get('enrich') or [])})
    return clean


def _validated_draws(draws, project_id):
    """Sorteos de la suite: una fila al azar de un conjunto de datos, elegida UNA vez por corrida y compartida por
    todos los pasos como {{draw:alias.columna}} — para que, por ejemplo, el nombre y el RFC de «la misma persona»
    no cambien de un paso al otro dentro de la misma conversación. Distinto de {{random:conjunto.columna}}, que
    sortea de nuevo en cada request."""
    clean, taken = [], []
    for index, draw in enumerate(draws, 1):
        alias = (draw.get('alias') or '').strip()
        if not ALIAS_RE.fullmatch(alias):
            raise ValueError(f'Sorteo {index}: el nombre «{alias}» no es válido (letras, números, _ y -; máx. 41)')
        if alias in taken:
            raise ValueError(f'Sorteo {index}: el nombre «{alias}» está repetido')
        dataset_name = (draw.get('dataset') or '').strip()
        if not dataset_name:
            raise ValueError(f'Sorteo {index} («{alias}»): elige un conjunto de datos')
        if not [d for d in list_project_items('datasets', project_id) if d['name'].strip().lower() == dataset_name.lower()]:
            raise ValueError(f'Sorteo {index} («{alias}»): el conjunto de datos «{dataset_name}» no existe en este proyecto')
        taken.append(alias)
        clean.append({'alias': alias, 'dataset': dataset_name})
    return clean


def materialize_suite_variants(suite, count):
    """Crea `count` copias de la suite con sus Sorteos ya resueltos a valores fijos (en vez de volver a sortear en
    cada corrida) — un lote de conversaciones ya armadas, cada una revisable y re-ejecutable como cualquier otra
    suite. No toca un {{random:conjunto.columna}} suelto dentro de un caso: eso sigue sorteando en cada envío,
    venga o no de una suite materializada así (es un valor independiente por diseño, no ligado a esta suite)."""
    if count < 1:
        raise ValueError('La cantidad debe ser al menos 1')
    base_name = (suite.get('name') or 'Flujo').strip()
    steps = suite_steps(suite)
    created = []
    for index in range(1, count + 1):
        frozen = dict(suite.get('variables') or {})
        for draw in suite.get('draws') or []:
            row = dataset_sample(draw['dataset'], suite.get('project_id'))
            if row is None:
                raise ValueError(f'El conjunto de datos «{draw["dataset"]}» del sorteo «{draw["alias"]}» no tiene filas')
            for column, value in row.items():
                frozen[f'draw:{draw["alias"]}.{column}'] = value
        created.append(save_suite(f'{base_name} #{index}', suite['environment_id'], [], suite.get('project_id'),
                                   on_failure=suite.get('on_failure', 'continue'), retries=suite.get('retries', 0),
                                   retry_delay_s=suite.get('retry_delay_s', 0), variables=frozen,
                                   seq_start=suite.get('seq_start'), feature_id=suite.get('feature_id'),
                                   steps=copy.deepcopy(steps), draws=[]))
    return created


# --------------------------------------------------------------------------- árboles de exploración (Chat → Fase 4:
# ramificar en las opciones que el bot ofreció y no se tomaron, para poder correrlas todas después)

def _match_tree_child(node, step):
    for child in node['children']:
        if child['message'] == step['message'] and child.get('option') == step.get('option'):
            return child
    return None


def _merge_exploration_path(node, path):
    """Inserta/reusa, turno a turno, la secuencia `path` (lista de {message, option, bot_reply, options_offered},
    en orden desde el primer turno) dentro del árbol que cuelga de `node` — un turno ya presente (mismo mensaje y
    misma opción en el mismo punto) se reusa tal cual, conservando lo que ya colgaba de él (sus propios hijos,
    su `suite_id`); uno nuevo se agrega como hijo. Devuelve el nodo hoja donde terminó este camino — las ramas
    PENDIENTES en cualquier punto del árbol son, en cualquier momento, `options_offered` del nodo menos las
    opciones que ya tienen un hijo propio (no hace falta guardar un `explored` aparte: se deduce de los datos)."""
    current = node
    for step in path:
        child = _match_tree_child(current, step)
        if child is None:
            child = {'message': step['message'], 'option': step.get('option'), 'bot_reply': step.get('bot_reply') or '',
                      'options_offered': step.get('options_offered') or [], 'suite_id': None, 'children': []}
            current['children'].append(child)
        else:
            # la respuesta del bot a un mismo mensaje puede variar de una corrida a otra (no es determinístico) —
            # se actualiza con la más reciente, sin tocar lo que ya colgaba de este nodo.
            child['bot_reply'] = step.get('bot_reply') or child['bot_reply']
            child['options_offered'] = step.get('options_offered') or child['options_offered']
        current = child
    return current


def save_exploration_tree(case_id, project_id, path, suite_id=None, name=None, instructions=None, data_goals=None):
    """Upsert por `case_id` (un árbol por caso de chat, que va creciendo con cada corrida): fusiona `path` dentro
    del árbol existente para ese caso, o crea uno nuevo si no había. `suite_id`, si se pasa, se marca en el nodo
    HOJA de este camino — ese recorrido completo ya quedó guardado como ese Flujo. `path` vacío no hace nada."""
    if not path:
        return None
    existing = next((t for t in list_project_items('exploration_trees', project_id) if t.get('case_id') == case_id), None)
    tree = existing or {'project_id': project_id, 'case_id': case_id, 'name': name or 'Árbol de exploración',
                         'instructions': '', 'data_goals': [],
                         'root': {'message': None, 'option': None, 'bot_reply': None, 'options_offered': [], 'suite_id': None, 'children': []}}
    if existing:
        tree = copy.deepcopy(existing)
    if name:
        tree['name'] = name
    if instructions:
        tree['instructions'] = instructions
    if data_goals:
        tree['data_goals'] = data_goals
    leaf = _merge_exploration_path(tree['root'], path)
    if suite_id:
        leaf['suite_id'] = suite_id
    return save('exploration_trees', tree)


def exploration_tree_for_case(case_id, project_id):
    return next((t for t in list_project_items('exploration_trees', project_id) if t.get('case_id') == case_id), None)


def pending_branches(node):
    """[(camino_hasta_el_padre, opción_pendiente), ...] — todo punto de decisión del árbol, en cualquier
    profundidad, donde el bot ofreció una opción que ningún hijo tomó todavía. `camino_hasta_el_padre` es la
    lista de nodos desde la raíz (sin incluir la raíz) hasta (e incluyendo) el nodo cuya respuesta ofreció esas
    opciones — reproducir esos turnos tal cual, y mandar la opción pendiente, es cómo se arranca esa rama."""
    found = []

    def walk(current, path):
        taken = {child.get('option') for child in current['children']}
        for option in current.get('options_offered') or []:
            if option not in taken:
                found.append((path, option))
        for child in current['children']:
            walk(child, path + [child])
    walk(node, [])
    return found


# --------------------------------------------------------------------------- suite groups ("Suites": grupos de Flujos/Casos)

def save_suite_group(name, project_id, members, **options):
    """Una Suite: un grupo que junta varios Flujos y/o Casos sueltos para correrlos todos de una vez y sacar un
    solo reporte combinado — a diferencia de un Flujo (tabla `suites`), que es UNA secuencia ordenada de pasos
    encadenados. Cada miembro es {'type': 'flow'|'case', 'id': ...}; el orden de la lista es el orden de corrida.
    `environment_id` es el ambiente que usan los miembros tipo 'case' (un Flujo ya trae el suyo propio)."""
    if not (name or '').strip():
        raise ValueError('El nombre de la suite es obligatorio')
    if not members:
        raise ValueError('Selecciona al menos un flujo o caso')
    clean = []
    for index, member in enumerate(members, 1):
        kind, member_id = member.get('type'), member.get('id')
        if kind not in ('flow', 'case'):
            raise ValueError(f'Miembro {index}: tipo inválido')
        item = get('suites' if kind == 'flow' else 'cases', member_id)
        if item is None:
            raise ValueError(f'Miembro {index}: {"flujo" if kind == "flow" else "caso"} inexistente')
        if project_id is not None and item.get('project_id') != project_id:
            raise ValueError(f'Miembro {index}: no pertenece al proyecto activo')
        clean.append({'type': kind, 'id': member_id})
    on_failure = options.get('on_failure', 'continue')
    if on_failure not in ('continue', 'stop'):
        raise ValueError('Política de fallo inválida')
    environment_id = options.get('environment_id') or None
    if environment_id:
        env = get('environments', environment_id)
        if env is None:
            raise ValueError('Ambiente inexistente')
        if project_id is not None and env.get('project_id') != project_id:
            raise ValueError('El ambiente no pertenece al proyecto activo')
    elif any(m['type'] == 'case' for m in clean):
        raise ValueError('Elige un ambiente: lo necesitan los casos sueltos del grupo')
    item = {'name': name.strip(), 'members': clean, 'on_failure': on_failure, 'environment_id': environment_id,
            'created_by': options.get('created_by')}
    if options.get('id'):
        item['id'] = options['id']
    if project_id is not None:
        item['project_id'] = project_id
    if 'expected_updated_at' in options:
        return save('suite_groups', item, expected_updated_at=options['expected_updated_at'])
    return save('suite_groups', item)


def suite_group_members(group):
    return copy.deepcopy(group.get('members') or [])


# --------------------------------------------------------------------------- integrations (Jira / Azure DevOps)

INTEGRATION_PLATFORMS = {'jira': 'Jira (Cloud)', 'azdo': 'Azure DevOps'}
# Since E6.4b an integration is a connector of the installation (governance) plus the project's policy for it; these
# answer the v1 shape {id (the policy), name, platform, config, project_id} so «Enviar evidencia a un ticket» and the
# portable export keep working.
_PROVIDERS = {'azdo': 'azure_devops', 'jira': 'jira'}
_PLATFORMS = {v: k for k, v in _PROVIDERS.items()}


def _integration_dict(connector, policy):
    config = {'secret': connector.secret_ref or ''}
    if connector.provider == 'jira':
        config.update(site_url=connector.settings.get('site_url') or '', email=connector.settings.get('email') or '')
    else:
        config.update(organization=connector.settings.get('organization') or '', project=policy.settings.get('target') or '')
    return {'id': policy.id, 'name': policy.settings.get('v1_name') or connector.name,
            'platform': _PLATFORMS.get(connector.provider, connector.provider), 'config': config,
            'project_id': policy.project_id, 'connector_id': connector.id,
            'updated_at': _iso(policy.updated_at) if policy.updated_at else None}


def _list_integrations(project_id=None):
    from feid_quality.modules.governance import api as governance
    with _v2().reading() as connection:
        return [_integration_dict(c, p) for c, p in governance.project_policies(connection, project_id)]


def _get_integration(identifier):
    from feid_quality.modules.governance import api as governance
    with _v2().reading() as connection:
        found = governance.get_policy(connection, identifier)
    return _integration_dict(*found) if found and found[1].project_id else None


def _delete_integration(identifier):
    """Removes the project's policy for that connector (the connector stays: it belongs to the installation)."""
    from feid_quality.modules.governance import api as governance
    with _v2().runtime().engine.begin() as connection:
        governance.delete_policy(connection, identifier)


def _save_integration(item):
    """A v1 integration (e.g. from a portable import): a connector of the installation and this project's destination."""
    config = item.get('config') or {}
    provider = _PROVIDERS.get(item.get('platform'))
    if provider is None:
        raise ValueError('Plataforma inválida (jira o azdo)')
    settings = {'site_url': config.get('site_url'), 'email': config.get('email')} if provider == 'jira' \
        else {'organization': config.get('organization')}
    created = _v2().invoke('governance.connectors.create', {'provider': provider, 'name': item.get('name') or provider,
                                                           'secret_ref': config.get('secret') or '', 'settings': settings})
    target = config.get('project') or ''
    if item.get('project_id') and target:
        _v2().invoke('governance.defect_destination.set', {'connector_id': created['connector']['id'], 'target': target},
                     project_id=item['project_id'])
    found = [i for i in _list_integrations(item.get('project_id')) if i['connector_id'] == created['connector']['id']]
    return found[0] if found else {**item, 'id': created['connector']['id']}
# --------------------------------------------------------------------------- modules, components, environments (CR-5 to CR-7)
# A v1 «módulo» (module_groups) is a TestItem of kind SYSTEM and a «componente» (modules) one of kind COMPONENT,
# with the same id; a v1 environment is an execution Environment with the same id. Every key the model does not
# name travels in `definition` / `attributes`, so every v1 reader keeps seeing the record it always saw.

ITEM_KINDS = {'module_groups': 'SYSTEM', 'modules': 'COMPONENT'}
V2_CONFIG_TABLES = ('module_groups', 'modules', 'environments')
_RECORD_KEYS = {'id', 'project_id', 'updated_at'}
_ENVIRONMENT_FIELDS = ('name', 'base_url', 'ui_base_url', 'variables', 'auth')


def item_parts(item):
    """A v1 module/component as the fields of a TestItem."""
    rest = {k: copy.deepcopy(v) for k, v in item.items() if k not in _RECORD_KEYS | {'name', 'description'}}
    return {'name': (item.get('name') or '').strip(), 'description': item.get('description') or '', 'definition': rest}


def environment_parts(item):
    """A v1 environment as the fields of an Environment."""
    rest = {k: copy.deepcopy(v) for k, v in item.items() if k not in _RECORD_KEYS | set(_ENVIRONMENT_FIELDS)}
    variables = item.get('variables') or {}
    if not isinstance(variables, dict):
        rest['variables_v1'] = variables
        variables = {}
    return {'name': (item.get('name') or '').strip(), 'base_url': item.get('base_url') or '',
            'ui_base_url': item.get('ui_base_url') or '', 'variables': copy.deepcopy(variables),
            'auth': copy.deepcopy(item.get('auth') or {}), 'attributes': rest}


def _item_record(i):
    """A TestItem (domain object or capability output dict) as the v1 record."""
    if not isinstance(i, dict):
        i = {'id': i.id, 'project_id': i.project_id, 'name': i.name, 'description': i.description,
             'definition': i.definition, 'updated_at': i.updated_at}
    record = copy.deepcopy(i['definition'] or {})
    record.update(id=i['id'], project_id=i['project_id'], name=i['name'], updated_at=_iso(i['updated_at']))
    if i.get('description'):
        record['description'] = i['description']
    return record


def _environment_record(e):
    if not isinstance(e, dict):
        e = {k: getattr(e, k) for k in ('id', 'project_id', 'updated_at', 'attributes') + _ENVIRONMENT_FIELDS}
    record = copy.deepcopy(e['attributes'] or {})
    variables = record.pop('variables_v1', None)
    record.update(id=e['id'], project_id=e['project_id'], name=e['name'], base_url=e['base_url'],
                  variables=copy.deepcopy(variables if variables is not None else e['variables']),
                  auth=copy.deepcopy(e['auth']), updated_at=_iso(e['updated_at']))
    if e['ui_base_url']:
        record['ui_base_url'] = e['ui_base_url']
    return record


def _config_found(table, identifier):
    """The domain object behind a v1 id, or None (also when the id is of the other kind)."""
    if not identifier:
        return None
    with _v2().reading() as connection:
        if table == 'environments':
            from feid_quality.modules.execution import api as execution
            return execution.get_environment(connection, identifier)
        from feid_quality.modules.test_items import api as test_items
        found = test_items.get_item(connection, identifier)
    return found if found is not None and found.kind.value == ITEM_KINDS[table] else None


def _list_config(table, project_id=None):
    with _v2().reading() as connection:
        if table == 'environments':
            from feid_quality.modules.execution import api as execution
            return [_environment_record(e) for e in execution.list_environments(connection, project_id)]
        from feid_quality.modules.test_items import api as test_items
        kind = test_items.TestItemKind(ITEM_KINDS[table])
        return [_item_record(i) for i in test_items.list_items(connection, project_id, kind)]


def _get_config(table, identifier):
    found = _config_found(table, identifier)
    if found is None:
        return None
    return _environment_record(found) if table == 'environments' else _item_record(found)


def _save_config(table, item, expected_updated_at=_UNSET):
    """Creates or replaces the record (as the v1 save did), through the capabilities of its context."""
    item = copy.deepcopy(item)
    project_id = item.get('project_id')
    if not project_id:
        raise ValueError('Necesita un proyecto: elige el proyecto activo primero')
    current = _config_found(table, item.get('id'))
    if expected_updated_at is not _UNSET and (_iso(current.updated_at) if current else None) != expected_updated_at:
        raise ConflictError('Otra persona modificó este registro mientras lo editabas. Recarga la página y vuelve a aplicar tus cambios.')
    if current is not None and current.project_id != project_id:
        raise ValueError('No cambia de proyecto: créalo de nuevo en el otro proyecto')
    if table == 'environments':
        parts = environment_parts(item)
        if current is None:
            saved = _v2().invoke('execution.environments.create', dict(parts, id=item.get('id')), project_id=project_id)
        else:
            saved = _v2().invoke('execution.environments.update', dict(parts, environment_id=current.id),
                                 project_id=project_id)
        return _environment_record(saved['environment'])
    parts = item_parts(item)
    if current is None:
        saved = _v2().invoke('test_items.items.create', dict(parts, id=item.get('id'), kind=ITEM_KINDS[table]),
                             project_id=project_id)
    else:
        saved = _v2().invoke('test_items.items.update', dict(parts, test_item_id=current.id), project_id=project_id)
    return _item_record(saved['item'])


def _delete_config(table, identifier):
    found = _config_found(table, identifier)
    if found is None:
        return
    if table == 'environments':
        _v2().invoke('execution.environments.delete', {'environment_id': found.id}, project_id=found.project_id)
    else:
        _v2().invoke('test_items.items.delete', {'test_item_id': found.id}, project_id=found.project_id)


# --------------------------------------------------------------------------- records moved as they were (CR-12 to CR-27)
# features, sequences, datasets, taps, interfaces, exploration trees, model profiles, users and settings: each one
# is a record of its v2 module with the same id; the v1 record travels in `attributes` (and its name in `name`).

V2_RECORDS = {
    'features': ('projects', 'features', 'feature', 'projects.features', True, True),
    'sequences': ('projects', 'sequences', 'sequence', 'projects.sequences', False, False),
    'datasets': ('execution', 'datasets', 'dataset', 'execution.datasets', True, True),
    'taps': ('exploration', 'taps', 'tap', 'exploration.taps', True, True),
    'interfaces': ('exploration', 'interfaces', 'interface', 'exploration.interfaces', True, False),
    'exploration_trees': ('exploration', 'conversations', 'conversation', 'exploration.conversations', True, True),
    'llm_profiles': ('governance', 'model_profiles', 'model_profile', 'governance.model_profiles', False, True),
    'users': ('governance', 'users', 'user', 'governance.users', False, False),
    'settings': ('governance', 'settings', 'setting', 'governance.settings', False, False),
}


def _records_facade(module):
    import importlib
    return importlib.import_module(f'feid_quality.modules.{module}.api')


def _record_dict(table, r):
    has_name = V2_RECORDS[table][5]
    if isinstance(r, dict):
        attributes, rid, project_id, name, updated_at = r['attributes'], r['id'], r['project_id'], r['name'], r['updated_at']
    else:
        attributes, rid, project_id, name, updated_at = r.attributes, r.id, r.project_id, r.name, r.updated_at
    record = copy.deepcopy(attributes or {})
    record['id'] = rid
    if project_id is not None:
        record['project_id'] = project_id
    if has_name:
        record['name'] = name
    record['updated_at'] = _iso(updated_at)
    return record


def _record_parts(table, item):
    has_name = V2_RECORDS[table][5]
    rest = {k: copy.deepcopy(v) for k, v in item.items() if k not in ('id', 'project_id', 'updated_at')}
    name = ''
    if has_name:
        name = str(rest.pop('name', '') or '')[:255]
    return {'name': name, 'attributes': rest}


def _record_found(table, identifier):
    if not identifier:
        return None
    module, noun, one, *_ = V2_RECORDS[table]
    with _v2().reading() as connection:
        return getattr(_records_facade(module), f'get_{one}')(connection, identifier)


def _list_records(table, project_id=None):
    module, noun, *_ = V2_RECORDS[table]
    with _v2().reading() as connection:
        found = getattr(_records_facade(module), f'list_{noun}')(connection, project_id)
    return [_record_dict(table, r) for r in found]


def _get_record(table, identifier):
    found = _record_found(table, identifier)
    return _record_dict(table, found) if found is not None else None


def _save_record(table, item, expected_updated_at=_UNSET):
    """Creates or replaces the record (as the v1 save did), through the capabilities of its module."""
    item = copy.deepcopy(item)
    module, noun, one, prefix, scoped, has_name = V2_RECORDS[table]
    project_id = item.get('project_id') if scoped else None
    if scoped and not project_id:
        raise ValueError('Necesita un proyecto: elige el proyecto activo primero')
    current = _record_found(table, item.get('id'))
    if expected_updated_at is not _UNSET and (_iso(current.updated_at) if current else None) != expected_updated_at:
        raise ConflictError('Otra persona modificó este registro mientras lo editabas. Recarga la página y vuelve a aplicar tus cambios.')
    if current is not None and scoped and current.project_id != project_id:
        raise ValueError('No cambia de proyecto: créalo de nuevo en el otro proyecto')
    parts = _record_parts(table, item)
    if current is None:
        item.setdefault('id', uid())
        saved = _v2().invoke(f'{prefix}.create', dict(parts, id=item['id']), project_id=project_id)
    else:
        saved = _v2().invoke(f'{prefix}.update', dict(parts, record_id=current.id), project_id=project_id)
    found = _record_found(table, saved['record']['id'])   # the facade's copy: a capability masks secrets
    return _record_dict(table, found)


def _delete_record(table, identifier):
    found = _record_found(table, identifier)
    if found is None:
        return
    module, noun, one, prefix, scoped, has_name = V2_RECORDS[table]
    _v2().invoke(f'{prefix}.delete', {'record_id': found.id}, project_id=found.project_id if scoped else None)


INTEGRATION_FIELDS = {'jira': ('site_url', 'email', 'secret'), 'azdo': ('organization', 'project', 'secret')}


def save_integration(name, project_id, platform, config, **options):
    """Config NO sensible de una integración: solo el NOMBRE del secreto (token API de Jira o PAT de Azure
    DevOps), nunca su valor — vive en el almacén del sistema (secret_set/secret_get), igual que la
    autenticación de un Ambiente. `platform` es 'jira' o 'azdo'; cada una exige sus propios campos."""
    if not (name or '').strip():
        raise ValueError('El nombre de la integración es obligatorio')
    if platform not in INTEGRATION_PLATFORMS:
        raise ValueError('Plataforma inválida (jira o azdo)')
    config = {k: (v or '').strip() for k, v in (config or {}).items()}
    missing = [f for f in INTEGRATION_FIELDS[platform] if not config.get(f)]
    if missing:
        raise ValueError(f'{INTEGRATION_PLATFORMS[platform]}: falta ' + ', '.join(missing))
    item = {'name': name.strip(), 'platform': platform, 'config': config}
    if options.get('id'):
        item['id'] = options['id']
    if project_id is not None:
        item['project_id'] = project_id
    if 'expected_updated_at' in options:
        return save('integrations', item, expected_updated_at=options['expected_updated_at'])
    return save('integrations', item)


# --------------------------------------------------------------------------- OpenAPI

MAX_SPEC_BYTES = 10_000_000
MAX_REF_DEPTH = 200  # a non-cyclic $ref chain deeper than this would otherwise risk Python's own RecursionError


def parse_openapi(raw):
    if isinstance(raw, str) and len(raw.encode('utf-8', errors='ignore')) > MAX_SPEC_BYTES:
        raise ValueError(f'El contrato supera el límite de {MAX_SPEC_BYTES // 1_000_000} MB.')
    data = yaml.safe_load(raw)
    if not isinstance(data, dict) or not (data.get('openapi') or data.get('swagger')) or not isinstance(data.get('paths'), dict):
        raise ValueError('Se requiere un documento OpenAPI/Swagger válido con paths.')

    def resolve(value, stack=()):
        if len(stack) > MAX_REF_DEPTH:
            raise ValueError(f'La cadena de referencias $ref es demasiado profunda (más de {MAX_REF_DEPTH} niveles).')
        if isinstance(value, dict) and '$ref' in value:
            reference = value['$ref']
            if not isinstance(reference, str) or not reference.startswith('#/'):
                raise ValueError('Solo se permiten referencias $ref locales.')
            if reference in stack:                                                  # recursive models (trees, comments with replies…) are normal: cut the loop here
                return {'description': f'Estructura recursiva ({reference.rsplit("/", 1)[-1]}): se detiene aquí', 'x-ltw-recursive': reference}
            target = data
            try:
                for part in reference[2:].split('/'):
                    target = target[part.replace('~1', '/').replace('~0', '~')]
            except (KeyError, IndexError, TypeError):
                raise ValueError(f'Referencia $ref inexistente: {reference}')
            resolved = resolve(copy.deepcopy(target), stack + (reference,))
            extras = {key: resolve(item, stack) for key, item in value.items() if key != '$ref'}
            if isinstance(resolved, dict):
                resolved.update(extras)
            return resolved
        if isinstance(value, dict):
            return {key: resolve(item, stack) for key, item in value.items()}
        if isinstance(value, list):
            return [resolve(item, stack) for item in value]
        return value

    data = resolve(data)
    operations = []
    for path, methods in data['paths'].items():
        if not isinstance(methods, dict):
            continue
        for method, spec in methods.items():
            if method.lower() not in ('get', 'post', 'put', 'patch', 'delete', 'head', 'options') or not isinstance(spec, dict):
                continue
            operations.append({'method': method.upper(), 'path': path, 'summary': spec.get('summary', ''), 'parameters': spec.get('parameters', []),
                               'requestBody': spec.get('requestBody', {}), 'responses': spec.get('responses', {}), 'tags': spec.get('tags') or []})
    servers = data.get('servers') or []
    if not servers and data.get('host'):                                              # Swagger 2.0 declares host + basePath + schemes instead of servers
        schemes = data.get('schemes') or ['https']
        servers = [{'url': f'{"https" if "https" in schemes else schemes[0]}://{data["host"]}{data.get("basePath", "")}'.rstrip('/')}]
    return {'name': data.get('info', {}).get('title', 'API importada'), 'version': str(data.get('info', {}).get('version', '')), 'operations': operations, 'servers': servers, 'source_spec': data}


def import_openapi(raw, project_id=None, source_url=None):
    module = parse_openapi(raw)
    module['id'] = uid()
    module['is_backend'] = True    # an OpenAPI/Swagger contract always describes a backend
    module['is_frontend'] = False
    module['manual'] = False
    if source_url:
        module['source_url'] = source_url
    if project_id is not None:
        module['project_id'] = project_id
    return save('modules', module)


def component_flags(component):
    """(is_backend, is_frontend): a component can be both at once — a full-stack monolith (Next.js with API
    routes, Django/Rails serving HTML and API from one process) is ONE deployable unit that does both, not
    two. Tolerant of records saved before this existed, which only had an exclusive `type` ('backend'|'frontend')."""
    if 'is_backend' in component or 'is_frontend' in component:
        return bool(component.get('is_backend')), bool(component.get('is_frontend'))
    legacy = component.get('type', 'backend')
    return legacy != 'frontend', legacy == 'frontend'


def component_kind_label(component):
    backend, frontend = component_flags(component)
    if backend and frontend:
        return 'Backend + Frontend'
    return 'Frontend' if frontend else 'Backend'


def component_module_group_ids(component):
    """Los Módulos de un componente. Tolerante de registros guardados antes de que un componente pudiera
    pertenecer a más de uno a la vez (que solo tenían `module_group_id`, singular)."""
    if 'module_group_ids' in component:
        return list(component['module_group_ids'] or [])
    legacy = component.get('module_group_id')
    return [legacy] if legacy else []


def environment_flags(env):
    """(is_backend, is_frontend): what this environment is meant to be used for. Unset (any environment saved
    before this existed) defaults to both — unrestricted, exactly the old behavior — so nothing that already
    worked silently stops being offered; narrowing it (e.g. a pure frontend dev server like :4200 that has no
    API of its own) is an explicit, opt-in choice."""
    return bool(env.get('is_backend', True)), bool(env.get('is_frontend', True))


def environment_kind_label(env):
    backend, frontend = environment_flags(env)
    if backend and frontend:
        return 'Backend + Frontend'
    if frontend:
        return 'Frontend'
    return 'Backend' if backend else 'Sin uso declarado'


def create_component(name, project_id, is_backend=True, is_frontend=False, environment_ids=None, module_group_ids=None):
    """A component with no OpenAPI contract: just an inventory entry (name, what it exposes, optionally linked
    to one or more environments and Módulos) for a piece of the solution with nothing to import — typically a
    frontend, a backend you haven't documented yet, or a full-stack component that is both at once. No
    operations catalog: exploración automática and per-operation case creation don't apply (there is nothing
    to read). Use import_openapi() instead when there is a contract."""
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre es obligatorio')
    if not is_backend and not is_frontend:
        raise ValueError('El componente debe exponer backend, frontend, o ambos')
    env_ids = _validated_environment_ids(environment_ids, project_id)
    group_ids = list(dict.fromkeys(module_group_ids or []))
    for group_id in group_ids:
        group = get('module_groups', group_id)
        if group is None:
            raise ValueError('Módulo inexistente')
        if project_id is not None and group.get('project_id') != project_id:
            raise ValueError('El módulo no pertenece al proyecto activo')
    item = {'name': name, 'is_backend': bool(is_backend), 'is_frontend': bool(is_frontend), 'operations': [], 'servers': [], 'version': '',
            'manual': True, 'environment_ids': env_ids, 'module_group_ids': group_ids, 'status': 'development'}
    if project_id is not None:
        item['project_id'] = project_id
    return save('modules', item)


def _validated_environment_ids(environment_ids, project_id):
    ids = list(dict.fromkeys(environment_ids or []))   # de-dup, keep order
    for env_id in ids:
        env = get('environments', env_id)
        if env is None:
            raise ValueError('Ambiente inexistente')
        if project_id is not None and env.get('project_id') != project_id:
            raise ValueError('Un ambiente no pertenece al proyecto activo')
    return ids


def update_component(component_id, name, is_backend, is_frontend, environment_ids=None):
    """Renames a component and/or changes what it exposes, for any component (manual or imported): the display
    name and the backend/frontend classification are the user's own judgment, not something the contract
    dictates. Never touches operations/version/servers/source_url — those stay exactly as the contract (or a
    later re-import) declares them; re-importing the same source always creates a separate record, so renaming
    here is never silently overwritten."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre es obligatorio')
    if not is_backend and not is_frontend:
        raise ValueError('El componente debe exponer backend, frontend, o ambos')
    env_ids = _validated_environment_ids(environment_ids, component.get('project_id'))
    component.update({'name': name, 'is_backend': bool(is_backend), 'is_frontend': bool(is_frontend), 'environment_ids': env_ids})
    component.pop('type', None)
    return save('modules', component)


def move_component_to_project(component_id, project_id):
    """Moves a component to a different project — the fix for 'se creó bajo el proyecto activo equivocado',
    ya que hoy no hay selector de proyecto por formulario (el activo del encabezado decide siempre). Bloqueado
    si el componente ya tiene Casos: moverlos también es una operación mayor, fuera del alcance de deshacer un
    clic equivocado — hay que moverlos o borrarlos primero. Los Ambientes y Módulos ligados pertenecen al
    proyecto anterior y no tendrían sentido en el nuevo, así que se desligan (nunca se transfieren)."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    project = get_project(project_id)
    if project is None:
        raise ValueError('Proyecto inexistente')
    if component.get('project_id') == project_id:
        raise ValueError('El componente ya pertenece a ese proyecto')
    used = [c for c in list_items('cases') if c.get('module_id') == component_id]
    if used:
        raise ValueError(f'No se puede mover: {len(used)} caso(s) lo usan. Muévelos o bórralos primero.')
    cleared = {'environments': len(component.get('environment_ids') or []), 'modules': len(component.get('module_group_ids') or [])}
    component['project_id'] = project_id
    component['environment_ids'] = []
    component['module_group_ids'] = []
    return save('modules', component), cleared


def set_component_environments(component_id, environment_ids):
    """Links any component (manual or imported) to the set of environments where it is known to run —
    typically one per stage of the pipeline (dev/QA/staging/producción), since it's the same deployable
    promoted across all of them, not a single fixed place."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    component['environment_ids'] = _validated_environment_ids(environment_ids, component.get('project_id'))
    return save('modules', component)


def link_component_environment(component_id, environment_id):
    """Adds one environment to a component's known environments, idempotently (used right after a contract
    import registers/reuses an environment, so the link survives instead of relying only on URL matching)."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    ids = list(component.get('environment_ids') or [])
    if environment_id not in ids:
        ids.append(environment_id)
        component['environment_ids'] = ids
        save('modules', component)
    return component


def component_tags(component):
    """Las etiquetas (`tags`) que el propio contrato OpenAPI declara en sus operaciones — la misma
    clasificación que agrupa los endpoints en Swagger UI — para filtrar un catálogo grande sin inventar
    una jerarquía nueva encima."""
    seen = []
    for op in component.get('operations') or []:
        for tag in op.get('tags') or []:
            if tag not in seen:
                seen.append(tag)
    return sorted(seen)


def component_environments(component):
    """Every environment this component is known to run in: explicitly linked ones (any component can have
    several — the same deployable promoted through dev/QA/staging/producción), plus, for components saved
    before explicit linking existed, any environment whose base_url still matches the contract's declared
    server (so they keep resolving without needing to be re-linked by hand)."""
    ids = list(component.get('environment_ids') or ([component['environment_id']] if component.get('environment_id') else []))
    envs = [e for e in (get('environments', i) for i in ids) if e]
    base = module_base_url(component)
    if base and component.get('project_id') is not None:
        for env in list_project_items('environments', component['project_id']):
            if env['id'] not in ids and env.get('base_url', '').rstrip('/') == base.rstrip('/'):
                envs.append(env)
    return envs


def component_environment(component):
    """The single 'default' environment of a component (first of component_environments()), for call sites
    that only need one — e.g. preselecting exploración automática. None if it has none linked/resolvable."""
    envs = component_environments(component)
    return envs[0] if envs else None


def component_features(component_id):
    """Funcionalidades que dependen de este componente: cualquier Suite con un paso contra un Caso de este
    componente, a través de su Funcionalidad (si la tiene) — la traza inversa de Funcionalidad → Suite."""
    cases_here = {c['id'] for c in list_items('cases') if c.get('module_id') == component_id}
    if not cases_here:
        return []
    feature_ids = []
    for suite in list_items('suites'):
        if not suite.get('feature_id') or suite['feature_id'] in feature_ids:
            continue
        if any(step.get('case_id') in cases_here for step in suite_steps(suite)):
            feature_ids.append(suite['feature_id'])
    return [f for f in (get('features', fid) for fid in feature_ids) if f]


SPEC_GUESSES = ('openapi.json', 'openapi.yaml', 'swagger.json', 'swagger.yaml', 'v3/api-docs', 'v2/api-docs', 'api-docs', 'swagger/v1/swagger.json',
                'docs/openapi.json', 'api/openapi.json', 'api/swagger.json')
SWAGGER_DEMO_SPEC = 'petstore.swagger.io/v2/swagger.json'                            # the default baked into an unconfigured Swagger UI distribution
MAX_SPEC_FETCHES = 14


def normalize_spec_url(url):
    """GitHub page links (…/blob/branch/file) become raw links; anything else is returned as typed."""
    url = (url or '').strip()
    match = re.match(r'^https?://github\.com/([^/]+)/([^/]+)/blob/(.+)$', url)
    if match:
        return f'https://raw.githubusercontent.com/{match.group(1)}/{match.group(2)}/{match.group(3)}'
    return url


def looks_like_openapi(text):
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    return isinstance(data, dict) and bool(data.get('openapi') or data.get('swagger')) and isinstance(data.get('paths'), dict)


def spec_links_in_page(text, page_url):
    """Where a Swagger UI / Redoc / docs page says its contract lives (initializer scripts, `url:` settings, `spec-url`, links to .json/.yaml)."""
    found = []
    patterns = (r'["\']?url["\']?\s*:\s*["\']([^"\']+)["\']', r'spec-url\s*=\s*["\']([^"\']+)["\']', r'data-url\s*=\s*["\']([^"\']+)["\']',
                r'href\s*=\s*["\']([^"\']*(?:openapi|swagger|api-docs)[^"\']*)["\']', r'["\']([^"\'\s]+\.(?:json|ya?ml))["\']',
                r'(https?://[^\s"\'`,<>]+\.(?:json|ya?ml))')   # last two: scripts that name the file in a variable or in a host → URL map
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.I):
            candidate = urljoin(page_url, match.group(1).strip())
            if candidate.startswith(('http://', 'https://')) and candidate not in found and not re.search(r'\.(css|js|png|ico|html)(\?|$)', candidate):
                found.append(candidate)
    scripts = [urljoin(page_url, m.group(1)) for m in re.finditer(r'<script[^>]+src\s*=\s*["\']([^"\']*(?:initializer|swagger-config|config)[^"\']*)["\']', text, flags=re.I)]
    return found, scripts


def _rank_links(links, page_url):
    """Links on the page's own host first; the Swagger UI demo contract only as a last resort."""
    host = urlparse(page_url).netloc
    return sorted(links, key=lambda u: (urlparse(u).netloc != host, SWAGGER_DEMO_SPEC in u))


def fetch_openapi(url, client=None):
    """Downloads a contract from a direct link, a GitHub page, or a Swagger UI/Redoc/docs page (the contract is looked up from it).
    Returns {'raw', 'source_url', 'tried'}; raises ValueError listing what was tried."""
    start = normalize_spec_url(url)
    parsed = urlparse(start)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('URL inválida: debe empezar por http:// o https://')
    own = client is None
    client = client or _httpx_client(timeout=20, follow_redirects=True, trust_env=False, headers={'User-Agent': 'local-test-workspace', 'Accept': 'application/json, application/yaml, text/html;q=0.8, */*;q=0.5'})
    tried = []

    def get(target):
        if len(tried) >= MAX_SPEC_FETCHES:
            return None
        tried.append(target)
        try:
            with client.stream('GET', target) as response:
                if response.status_code >= 400:
                    return None
                body = b''
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_SPEC_BYTES:
                        raise ValueError('El contrato supera 10 MB')
                return body.decode('utf-8', 'replace')
        except httpx.HTTPError:
            return None
    try:
        first = get(start)
        if first is not None and looks_like_openapi(first):
            return {'raw': first, 'source_url': start, 'tried': tried}
        links, scripts = spec_links_in_page(first or '', start)                       # a 404 on the typed address (e.g. an API root) still allows the well-known paths
        for script in scripts[:3]:
            body = get(script)
            if body:
                more, _ = spec_links_in_page(body, script)
                links += [m for m in more if m not in links]
        links = _rank_links(links, start)
        origin = f'{parsed.scheme}://{parsed.netloc}'
        base = start.rstrip('/') + '/'
        guesses = [urljoin(origin + '/', g) for g in SPEC_GUESSES] + [urljoin(base, g) for g in SPEC_GUESSES[:4]]
        for candidate in links + [g for g in guesses if g not in links]:
            body = get(candidate)
            if body and looks_like_openapi(body):
                return {'raw': body, 'source_url': candidate, 'tried': tried}
        if first is None:
            raise ValueError(f'No se encontró un contrato en {start}: la dirección no responde con contenido y tampoco las rutas habituales ({len(tried)} probadas). '
                             '¿Está el servicio levantado? Si conoces la URL exacta del contrato, pégala.')
        raise ValueError(f'La dirección no es un contrato OpenAPI/Swagger y no encontré uno enlazado desde la página. Probé {len(tried)} dirección(es); '
                         'pega la URL directa del archivo (.json/.yaml) o súbelo.')
    finally:
        if own:
            client.close()


def import_openapi_url(url, project_id=None, client=None):
    fetched = fetch_openapi(url, client)
    return import_openapi(fetched['raw'], project_id, source_url=fetched['source_url'])


MAX_URL_TEXT_BYTES = 2_000_000


def _html_to_text(html):
    """Liviano a propósito: saca <script>/<style>, tags y entidades comunes, colapsa espacios — alcanza para
    darle al modelo texto legible de una página, no reemplaza un parser HTML completo."""
    html = re.sub(r'<(script|style)\b[^>]*>.*?</\1>', ' ', html, flags=re.I | re.S)
    html = re.sub(r'<[^>]+>', ' ', html)
    for entity, char in (('&nbsp;', ' '), ('&amp;', '&'), ('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'), ('&#39;', "'")):
        html = html.replace(entity, char)
    return re.sub(r'\s+', ' ', html).strip()


def fetch_url_text(url, client=None):
    """Trae el texto visible de UNA URL cualquiera (HTML limpiado de tags, o el cuerpo tal cual si ya es texto
    plano/markdown) — para «importar desde una URL» en Especificación. Mismo cliente y mismo espíritu de límites
    que fetch_openapi, pero sin su búsqueda de contrato: una sola petición, a la URL dada tal cual."""
    url = (url or '').strip()
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('URL inválida: debe empezar por http:// o https://')
    own = client is None
    client = client or _httpx_client(timeout=20, follow_redirects=True, trust_env=False,
                                     headers={'User-Agent': 'local-test-workspace', 'Accept': 'text/html,text/plain,text/markdown;q=0.9,*/*;q=0.5'})
    try:
        try:
            with client.stream('GET', url) as response:
                if response.status_code >= 400:
                    raise ValueError(f'La URL respondió HTTP {response.status_code}')
                content_type = response.headers.get('content-type', '')
                body = b''
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_URL_TEXT_BYTES:
                        raise ValueError(f'La página supera el límite de {MAX_URL_TEXT_BYTES // 1_000_000} MB.')
                text = body.decode('utf-8', 'replace')
        except httpx.HTTPError as exc:
            raise ValueError(f'No se pudo traer la URL: {exc}') from exc
    finally:
        if own:
            client.close()
    if 'html' in content_type or text.lstrip().startswith('<'):
        text = _html_to_text(text)
    if not text.strip():
        raise ValueError('La URL no devolvió texto para importar.')
    return text.strip()


def contract_tags(raw):
    """Las etiquetas distintas que un contrato declara en sus operaciones, para poder elegir cuáles importar
    antes de guardar nada (p. ej. un contrato con 500 operaciones del que solo interesan 10)."""
    parsed = parse_openapi(raw)
    seen = []
    for op in parsed['operations']:
        for tag in op.get('tags') or []:
            if tag not in seen:
                seen.append(tag)
    return sorted(seen)


def attach_contract(component_id, raw, source_url=None, tags=None):
    """Enriches an EXISTING component with a contract's operations/version/servers, instead of creating a new
    record: the component is registered first (name, lo que expone, ambientes) and the contract is an optional,
    later step — only meaningful for a component that exposes backend. Never touches name, classification,
    module or environment links: those are the user's own, set at registration time. With `tags`, only keeps
    the operations that declare at least one of those tags — e.g. importing 10 of a contract's 500 operations
    instead of all of it; the rest of the contract (version, servers) is still read normally."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    if not component_flags(component)[0]:
        raise ValueError('Este componente no expone backend; actívalo en Identidad antes de importar un contrato.')
    parsed = parse_openapi(raw)
    operations = parsed['operations']
    wanted = set(tags or [])
    if wanted:
        operations = [op for op in operations if wanted & set(op.get('tags') or [])]
        if not operations:
            raise ValueError('Ninguna operación del contrato tiene esas etiquetas.')
    component.update({'operations': operations, 'version': parsed['version'], 'servers': parsed['servers'],
                      'source_spec': parsed['source_spec'], 'manual': False})
    if source_url:
        component['source_url'] = source_url
    return save('modules', component)


def attach_contract_from_url(component_id, url, client=None, tags=None):
    fetched = fetch_openapi(url, client)
    return attach_contract(component_id, fetched['raw'], source_url=fetched['source_url'], tags=tags)


HTTP_METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS')


def add_manual_operation(component_id, method, path, summary=''):
    """Cataloga un endpoint a mano en un componente backend, sin contrato: antes de escribir un Caso (con sus
    aserciones), a veces solo hace falta dejar constancia de que el endpoint existe y cómo se llama. Se agrega
    a la misma lista `operations` que usa un contrato importado, así que la tabla de operaciones y «Crear
    caso» funcionan igual para ambos — lo único que falta son los detalles que solo un contrato declara
    (parámetros, schema de respuesta)."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    if not component_flags(component)[0]:
        raise ValueError('Este componente no expone backend.')
    method = (method or '').strip().upper()
    if method not in HTTP_METHODS:
        raise ValueError('Método HTTP inválido')
    path = (path or '').strip()
    if not path:
        raise ValueError('La ruta es obligatoria')
    operations = list(component.get('operations') or [])
    operations.append({'method': method, 'path': path, 'summary': (summary or '').strip(), 'parameters': [], 'requestBody': {},
                       'responses': {}, 'tags': [], 'manual': True})
    component['operations'] = operations
    return save('modules', component)


def update_operation(component_id, index, method, path, summary=''):
    """Edita cualquier operación del catálogo, venga del contrato o agregada a mano. Si viene del contrato, el
    cambio no persiste al reimportar: `attach_contract` reemplaza todo el catálogo por lo que el contrato diga
    en ese momento, para que el catálogo siga reflejando fielmente al contrato."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    operations = list(component.get('operations') or [])
    if not (0 <= index < len(operations)):
        raise ValueError('Operación inexistente')
    method = (method or '').strip().upper()
    if method not in HTTP_METHODS:
        raise ValueError('Método HTTP inválido')
    path = (path or '').strip()
    if not path:
        raise ValueError('La ruta es obligatoria')
    operations[index] = {**operations[index], 'method': method, 'path': path, 'summary': (summary or '').strip()}
    component['operations'] = operations
    return save('modules', component)


def remove_operation(component_id, index):
    """Quita cualquier operación del catálogo, venga del contrato o agregada a mano. Si viene del contrato,
    reaparece al reimportarlo (ver `update_operation`): para excluirla de forma permanente, importa solo las
    etiquetas que sí quieras."""
    return remove_operations(component_id, [index])


def remove_operations(component_id, indices):
    """Igual que `remove_operation`, pero quita varias de una sola vez (p. ej. limpiar de golpe lo que dejó una
    exploración o un contrato con ruido) — un único guardado en vez de uno por fila."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    operations = list(component.get('operations') or [])
    wanted = set(indices)
    if not wanted or any(not (0 <= i < len(operations)) for i in wanted):
        raise ValueError('Operación inexistente')
    component['operations'] = [op for i, op in enumerate(operations) if i not in wanted]
    return save('modules', component)


def add_component_view(component_id, name, path=''):
    """Cataloga una vista/pantalla a mano en un componente frontend — el equivalente a un endpoint, del lado
    de la UI: antes de grabar un Caso UI completo, deja constancia de que esa pantalla existe y dónde vive."""
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    if not component_flags(component)[1]:
        raise ValueError('Este componente no expone frontend.')
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre es obligatorio')
    views = list(component.get('views') or [])
    views.append({'name': name, 'path': (path or '').strip()})
    component['views'] = views
    return save('modules', component)


def remove_component_view(component_id, index):
    component = get('modules', component_id)
    if component is None:
        raise ValueError('Componente inexistente')
    views = list(component.get('views') or [])
    if not (0 <= index < len(views)):
        raise ValueError('Vista inexistente')
    views.pop(index)
    component['views'] = views
    return save('modules', component)


# --------------------------------------------------------------------------- token refresh

def token_needs_refresh(environment):
    """True if the environment has a refresh configured and either has no token yet or it is at/past
    its known expiry (30s safety margin). With no known expiry, a token already present is trusted
    as-is (refreshing it is then only reactive, on a 401)."""
    auth = environment.get('auth') or {}
    refresh = auth.get('refresh')
    if not refresh or not refresh.get('enabled', True):
        return False
    secret_name = auth.get('secret') or auth.get('env_var', '')
    if not (secret_name and secret_get(secret_name)):
        return True
    expires_at = auth.get('token_expires_at')
    if not expires_at:
        return False
    try:
        return dt.datetime.now(dt.timezone.utc) >= dt.datetime.fromisoformat(expires_at) - dt.timedelta(seconds=30)
    except ValueError:
        return False


def refresh_token(environment, variables=None):
    """Runs an environment's configured token refresh (an HTTP request or a local command) and writes
    the result into the secret it targets. Remembers when the new token expires if the refresh declares
    it (`expires_path`), so future calls know whether to refresh proactively. Raises ValueError with a
    clear reason on any failure; never writes a partial or empty token."""
    auth = environment.get('auth') or {}
    cfg = auth.get('refresh')
    if not cfg:
        raise ValueError('Este ambiente no tiene configurada una actualización automática de token.')
    target = (cfg.get('target_secret') or '').strip() or auth.get('secret') or auth.get('env_var')
    if not target:
        raise ValueError('No hay un secreto de destino para guardar el token actualizado.')
    variables = {**environment.get('variables', {}), **(variables or {})}
    secrets_used = set()
    expires_in = None
    mode = cfg.get('mode', 'http')
    if mode == 'command':
        command = (cfg.get('command') or '').strip()
        if not command:
            raise ValueError('Falta el comando para actualizar el token.')
        import subprocess
        try:
            result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=cfg.get('timeout', 30))
        except subprocess.TimeoutExpired:
            raise ValueError('El comando de actualización de token tardó demasiado (se agotó el tiempo).')
        if result.returncode != 0:
            raise ValueError(f'El comando de actualización terminó con error ({result.returncode}): {(result.stderr or result.stdout or "").strip()[:300]}')
        token = result.stdout.strip()
    else:
        url = substitute(cfg.get('url', ''), variables, secrets_used)
        headers = substitute(cfg.get('headers') or {}, variables, secrets_used)
        body = substitute(cfg.get('body'), variables, secrets_used)
        missing = find_unresolved(url, headers, body)
        if missing:
            raise ValueError('Variables sin resolver en la actualización de token: ' + ', '.join(missing))
        validate_base_url(url)
        try:
            with _httpx_client(timeout=cfg.get('timeout', 20), trust_env=False) as client:
                response = client.request(cfg.get('method', 'POST'), url, headers=headers, json=body if body is not None else None)
        except httpx.HTTPError as exc:
            raise ValueError(f'No se pudo contactar el endpoint de actualización de token: {exc}')
        if response.status_code >= 400:
            raise ValueError(f'La actualización de token respondió {response.status_code}: {response.text[:300]}')
        try:
            payload = response.json()
        except ValueError:
            raise ValueError('La respuesta de actualización de token no es JSON.')
        try:
            token = extract_path(payload, cfg.get('token_path', '$.access_token'))
        except Exception:
            raise ValueError(f'No se pudo extraer el token con la ruta «{cfg.get("token_path", "$.access_token")}».')
        if cfg.get('expires_path'):
            try:
                expires_in = float(extract_path(payload, cfg['expires_path']))
            except Exception:
                expires_in = None
    if not isinstance(token, str) or not token.strip():
        raise ValueError('La actualización de token no devolvió un texto válido.')
    token = token.strip()
    secret_set(target, token)
    saved = copy.deepcopy(environment)
    saved.setdefault('auth', {})['token_refreshed_at'] = now()
    if expires_in is not None:
        saved['auth']['token_expires_at'] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=expires_in)).isoformat()
    else:
        saved['auth'].pop('token_expires_at', None)
    save('environments', saved)
    return token


def module_base_url(module):
    """Absolute base URL a module declares (relative servers are resolved against where the contract came from); None if it cannot be known."""
    for server in module.get('servers') or []:
        target = (server or {}).get('url', '')
        if '{' in target:
            continue
        if target.startswith(('http://', 'https://')):
            return target.rstrip('/')
        if module.get('source_url') and target:
            return urljoin(module['source_url'], target).rstrip('/')
    if not module.get('servers') and module.get('source_url'):                       # e.g. FastAPI declares none: the service lives where its contract was served
        parts = urlparse(module['source_url'])
        return f'{parts.scheme}://{parts.netloc}'
    return None


def ensure_environment_for_module(project_id, module):
    """Finds (by exact base_url match) or creates the project's environment for a module's declared server.
    Unlike ensure_environment_for_url, keeps any path prefix the server declares (e.g. /v1): a whole
    contract commonly lives under one. Returns (environment, created); (None, False) if the module doesn't
    resolve to an absolute base URL (relative server with no source_url, or unresolved {variables})."""
    base = module_base_url(module)
    if not base:
        return None, False
    normalized = base.rstrip('/')
    for env in list_project_items('environments', project_id):
        if env.get('base_url', '').rstrip('/') == normalized:
            return env, False
    env = save('environments', {'name': module['name'][:60], 'project_id': project_id, 'base_url': normalized,
                                'auth': {'type': 'none', 'secret': '', 'env_var': '', 'header': 'X-API-Key'}, 'variables': {},
                                'is_backend': True, 'is_frontend': False})   # always comes from an OpenAPI contract: unambiguously a backend
    return env, True


def operation_response_schema(operation, status='200'):
    """JSON Schema declared by the contract for a response, if any (OpenAPI 3 / Swagger 2)."""
    response = (operation.get('responses') or {}).get(str(status)) or {}
    for media in (response.get('content') or {}).values():
        if isinstance(media, dict) and isinstance(media.get('schema'), dict):
            return media['schema']
    return response.get('schema') if isinstance(response.get('schema'), dict) else None


# --------------------------------------------------------------------------- secrets

def secret_names():
    return sorted(get_setting('secret_names', []) or [])


def secret_set(name, value):
    _SECRETS.set(name, value)  # validates name and value (feid_quality.platform.secrets)
    names = set(secret_names()); names.add(name)
    set_setting('secret_names', sorted(names))


def secret_get(name):
    """OS credential store first; environment variable with the same name as fallback."""
    return _SECRETS.get(name)


def secret_delete(name):
    _SECRETS.delete(name)
    set_setting('secret_names', [n for n in secret_names() if n != name])


# --------------------------------------------------------------------------- users & auth

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
AUTH_METHODS = ('password', 'windows')
# Corridas sin sesión de navegador (programadas, o disparadas por el CLI/API de agente) no tienen un `users.id`
# real para `executed_by` — estos dos valores de texto cubren esos casos; user_display_name() los resuelve igual
# que resolvería un id real.
AUTH_SENTINELS = {'scheduler': 'Programación automática', 'agent': 'Agente (CLI / API)'}
PBKDF2_ITERATIONS = 260_000


def hash_password(password):
    salt = secrets_module.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, PBKDF2_ITERATIONS)
    return f'pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}'


def verify_password(password, stored):
    try:
        algo, iterations, salt_hex, hash_hex = (stored or '').split('$')
        if algo != 'pbkdf2_sha256':
            return False
        digest = hashlib.pbkdf2_hmac('sha256', (password or '').encode('utf-8'), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def get_user_by_email(email):
    email = (email or '').strip().lower()
    return next((u for u in list_items('users') if (u.get('email') or '').strip().lower() == email), None)


def get_user_by_windows_username(username):
    username = (username or '').strip().lower()
    return next((u for u in list_items('users') if (u.get('windows_username') or '').strip().lower() == username), None)


def create_user(first_name, last_name, email, auth_method, password=None, windows_username=None):
    """Una cuenta mínima: nombre, apellidos y correo, con uno de dos métodos de login — 'password' (hash
    PBKDF2-HMAC-SHA256, sin dependencia nueva) o 'windows' (confía en el usuario del SO, sin contraseña)."""
    first_name, last_name, email = (first_name or '').strip(), (last_name or '').strip(), (email or '').strip()
    if not first_name or not last_name:
        raise ValueError('Nombre y apellidos son obligatorios')
    if not EMAIL_RE.match(email):
        raise ValueError('Correo inválido')
    if auth_method not in AUTH_METHODS:
        raise ValueError('Método de autenticación inválido')
    if get_user_by_email(email):
        raise ValueError(f'Ya existe una cuenta con el correo «{email}»')
    item = {'first_name': first_name, 'last_name': last_name, 'email': email, 'auth_method': auth_method, 'created_at': now()}
    if auth_method == 'password':
        if not password or len(password) < 8:
            raise ValueError('La contraseña debe tener al menos 8 caracteres')
        item['password_hash'] = hash_password(password)
    else:
        windows_username = (windows_username or '').strip()
        if not windows_username:
            raise ValueError('Falta el usuario de Windows')
        if get_user_by_windows_username(windows_username):
            raise ValueError(f'Ya existe una cuenta para el usuario de Windows «{windows_username}»')
        item['windows_username'] = windows_username
    return save('users', item)


def authenticate_password(email, password):
    user = get_user_by_email(email)
    if user and user.get('auth_method') == 'password' and verify_password(password, user.get('password_hash', '')):
        return user
    return None


def delete_user(user_id):
    if len(list_items('users')) <= 1:
        raise ValueError('No se puede eliminar el último usuario: nadie podría volver a entrar')
    delete('users', user_id)


def user_display_name(value):
    """Resuelve un created_by/executed_by: un id de `users`, uno de los AUTH_SENTINELS (corrida sin sesión de
    navegador), o vacío."""
    if not value:
        return '—'
    if value in AUTH_SENTINELS:
        return AUTH_SENTINELS[value]
    user = get('users', value)
    if user:
        return f'{user.get("first_name", "")} {user.get("last_name", "")}'.strip()
    return '(usuario eliminado)'


# --------------------------------------------------------------------------- variables

VAR_RE = _execution.VAR_RE
SEQ_SETTING = 'variable_sequence'


def next_sequence():
    """Consecutivo global, persistido entre ejecuciones: cada envío lo avanza en uno (se use o no {{seq}} en ese
    caso puntual) — igual de simple que {{uuid}}, y de sobra para distinguir peticiones de prueba entre sí."""
    value = int(get_setting(SEQ_SETTING, 0)) + 1
    set_setting(SEQ_SETTING, value)
    return value


def next_named_sequence(name):
    """Un consecutivo propio, identificado por nombre ({{seq:nombre}}) y persistido en su propia fila (tabla
    `sequences`) — a diferencia de {{seq}} (uno solo, compartido por toda la app) o el de una suite (se reinicia
    en cada corrida), este sigue exactamente donde quedó la última vez que se usó ESE nombre, sea en un caso
    suelto, en una suite, o en cualquier combinación de los dos."""
    name = (name or '').strip()
    if not name:
        raise ValueError('El consecutivo con nombre necesita un nombre: {{seq:nombre}}')
    current = get('sequences', name)
    value = (current['value'] if current else 0) + 1
    save('sequences', {'id': name, 'value': value})
    return value


def peek_named_sequence(name):
    """El valor actual de un consecutivo con nombre, sin avanzarlo — para mostrarlo en pantalla."""
    current = get('sequences', (name or '').strip())
    return current['value'] if current else 0


def reset_named_sequence(name, value=0):
    name = (name or '').strip()
    if not name:
        raise ValueError('Falta el nombre del consecutivo')
    save('sequences', {'id': name, 'value': int(value)})


def list_named_sequences():
    """Todos los {{seq:nombre}} usados hasta ahora, por nombre — para mostrarlos y ajustarlos a mano en pantalla."""
    return sorted(({'name': s['id'], 'value': s['value']} for s in list_items('sequences')), key=lambda s: s['name'].lower())


def current_sequence():
    """El valor actual de {{seq}} (global), sin avanzarlo."""
    return int(get_setting(SEQ_SETTING, 0))


def set_sequence(value):
    set_setting(SEQ_SETTING, int(value))


def dynamic_variables():
    """Valores integrados que no tiene sentido escribir a mano ni dejar fijos en un caso: fecha/hora actuales,
    un identificador único y un consecutivo. Se resuelven de nuevo en cada envío y tienen la prioridad más baja:
    una variable del ambiente, del caso o pasada por la suite con el mismo nombre la pisa sin aviso."""
    stamp = dt.datetime.now(dt.timezone.utc)
    return {'now_date': stamp.strftime('%Y-%m-%d'), 'now_time': stamp.strftime('%H:%M:%S'), 'now_iso': stamp.isoformat(),
            'now_epoch': str(int(stamp.timestamp())), 'uuid': uid(), 'seq': str(next_sequence())}


# --------------------------------------------------------------------------- datasets ({{random:nombre.columna}})

MAX_DATASET_ROWS = 20_000
MAX_DATASET_BYTES = 10_000_000


def parse_dataset_file(filename, content_bytes):
    """(columnas, filas) desde un .txt/.csv/.json subido. .txt: un valor por línea -> una sola columna «valor».
    .csv: primera fila son los encabezados. .json: una lista de objetos (sus claves son las columnas) o una lista
    de valores sueltos -> una sola columna «valor». Nunca interpreta tipos: todo queda como texto."""
    if len(content_bytes) > MAX_DATASET_BYTES:
        raise ValueError(f'El archivo supera el máximo de {MAX_DATASET_BYTES // 1_000_000} MB.')
    try:
        text = content_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('El archivo debe estar en texto UTF-8.')
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext == 'json':
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ValueError(f'El JSON no es válido: {exc}')
        if not isinstance(data, list) or not data:
            raise ValueError('El JSON debe ser una lista no vacía de objetos o de valores.')
        if isinstance(data[0], dict):
            columns = sorted({k for row in data for k in row if isinstance(row, dict)})
            if not columns:
                raise ValueError('Los objetos de la lista no tienen campos.')
            rows = [{c: str(row.get(c, '')) for c in columns} for row in data if isinstance(row, dict)]
        else:
            columns, rows = ['valor'], [{'valor': str(v)} for v in data]
    elif ext == 'csv':
        parsed = list(csv.reader(io.StringIO(text)))
        parsed = [row for row in parsed if row]
        if not parsed:
            raise ValueError('El CSV está vacío.')
        columns = [c.strip() for c in parsed[0]]
        if not any(columns):
            raise ValueError('La primera fila del CSV debe traer los nombres de columna.')
        rows = [{columns[i]: (row[i].strip() if i < len(row) else '') for i in range(len(columns))} for row in parsed[1:]]
    else:   # .txt u otra extensión de texto: un valor por línea
        values = [line.strip() for line in text.splitlines() if line.strip()]
        columns, rows = ['valor'], [{'valor': v} for v in values]
    if not rows:
        raise ValueError('El archivo no tiene filas de datos (más allá del encabezado, si aplica).')
    if len(rows) > MAX_DATASET_ROWS:
        raise ValueError(f'El archivo supera el máximo de {MAX_DATASET_ROWS} filas.')
    return columns, rows


def save_dataset(name, project_id, columns, rows, id=None):
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre del conjunto de datos es obligatorio')
    if not columns or not rows:
        raise ValueError('El conjunto de datos necesita al menos una columna y una fila')
    others = [d for d in list_project_items('datasets', project_id) if d['name'].strip().lower() == name.lower() and d['id'] != id]
    if others:
        raise ValueError(f'Ya existe un conjunto de datos llamado «{name}» en este proyecto')
    item = {'name': name, 'project_id': project_id, 'columns': list(columns), 'rows': rows}
    if id:
        item['id'] = id
    return save('datasets', item)


def dataset_sample(name, project_id):
    """Una fila al azar del conjunto de datos con ese nombre en el proyecto, o None si no existe. Cuando el mismo
    nombre se reutiliza en varios proyectos, cada proyecto tiene el suyo (igual que un ambiente o un caso)."""
    name = (name or '').strip()
    candidates = [d for d in list_project_items('datasets', project_id) if d['name'].strip().lower() == name.lower()]
    if not candidates or not candidates[0].get('rows'):
        return None
    return random.choice(candidates[0]['rows'])


def substitute(value, variables, secrets_used=None):
    """Replaces {{name}} and {{secret:NAME}}; unknown names are left untouched (moved to execution, E6.3a)."""
    return _execution.substitute(value, variables, secrets_used, lambda name: secret_get(name))


find_unresolved = _execution.find_unresolved
scrub = _execution.scrub
redact_headers = _execution.redact_headers

# --------------------------------------------------------------------------- JSON paths (moved to execution, E6.3a)

PathError = _execution.PathError
extract_path = _execution.extract_path
remove_path = _execution.remove_path
json_diff = _execution.json_diff
_tokens = _execution.tokens
_prune_schema_path = _execution.prune_schema_path
JSON_TYPES = _execution.JSON_TYPES

# ASSERTION_TYPES and their validation live in materialization (E6.2b), their evaluation in execution (E6.3a).
validate_assertion_rule = assertion_problem


class _HttpxView:
    """An httpx.Response seen as the engine's HttpResponse: `elapsed` is read only when a rule needs it."""

    def __init__(self, response):
        self._response = response
        self.status_code, self.headers = response.status_code, response.headers

    @property
    def text(self):
        return self._response.text

    @property
    def elapsed_ms(self):
        return self._response.elapsed.total_seconds() * 1000

    def json(self):
        return self._response.json()


def _response_view(response):
    return _HttpxView(response) if isinstance(response, httpx.Response) else response


def check_assertions(response, assertions, duration_ms=None):
    return _execution.check_assertions(_response_view(response), assertions, duration_ms)


_VOLATILE_KEY = re.compile(r'created|updated|modified|timestamp|expires|date|time|nonce|trace|request_?id|session|token|uuid|etag', re.I)
_VOLATILE_VALUE = re.compile(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}|^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)
MAX_SUGGESTED_PATHS = 500


def _path_segment(key):
    return f'.{key}' if re.fullmatch(r'[A-Za-z_][\w-]*', key) else f"['{key}']"


def suggest_volatile_paths(data):
    """Paths whose values usually change between calls (dates, uuids, tokens, epoch times): candidates to ignore."""
    found = set()

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, path + _path_segment(str(key)))
        elif isinstance(node, list):
            if node:
                walk(node[0], path + '[*]')
        else:
            key = re.split(r'[.\[\]\']+', path.rstrip(']'))[-1] if path else ''
            if isinstance(node, str) and _VOLATILE_VALUE.search(node):
                found.add(path)
            elif isinstance(node, (int, float)) and not isinstance(node, bool) and (node >= 10 ** 12 or (_VOLATILE_KEY.search(key) and node >= 10 ** 9)):
                found.add(path)
            elif isinstance(node, str) and _VOLATILE_KEY.search(key) and re.search(r'token|nonce|session|etag|trace', key, re.I):
                found.add(path)
    walk(data, '$')
    return sorted(found)


def json_paths(data, limit=MAX_SUGGESTED_PATHS):
    """Every JSONPath reachable in a sample value, with a short preview of what's there — so a path can be picked
    from what a response (or request) actually contains instead of typed from memory. Document order; `$` itself
    is left out since assertions always target something inside it."""
    found = []

    def preview(value):
        if isinstance(value, str):
            text = json.dumps(value, ensure_ascii=False)
            return text if len(text) <= 60 else text[:57] + '…"'
        if isinstance(value, bool) or value is None:
            return json.dumps(value)
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, list):
            return f'[{len(value)} elemento{"s" if len(value) != 1 else ""}]'
        return f'{{{len(value)} campo{"s" if len(value) != 1 else ""}}}'

    def walk(node, path):
        if len(found) >= limit:
            return
        if path != '$':
            found.append((path, preview(node)))
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, path + _path_segment(str(key)))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f'{path}[{index}]')
    walk(data, '$')
    return found


def infer_schema(value):
    """Small JSON Schema describing the structure (types, required keys, first array item)."""
    if isinstance(value, bool):
        return {'type': 'boolean'}
    if isinstance(value, int):
        return {'type': 'integer'}
    if isinstance(value, float):
        return {'type': 'number'}
    if isinstance(value, str):
        return {'type': 'string'}
    if value is None:
        return {'type': 'null'}
    if isinstance(value, list):
        schema = {'type': 'array'}
        if value:
            schema['items'] = infer_schema(value[0])
        return schema
    return {'type': 'object', 'required': sorted(value), 'properties': {k: infer_schema(v) for k, v in value.items()}}


def sample_value_for_schema(schema):
    """Un valor plausible para un fragmento de JSON Schema: prioriza 'example'/'default'/'enum' si el contrato
    los declara, si no cae a un placeholder según el tipo. No adivina el significado de negocio — solo deja
    la petición lista para completar en vez de vacía."""
    if not isinstance(schema, dict):
        return ''
    if 'example' in schema:
        return schema['example']
    if 'default' in schema:
        return schema['default']
    if schema.get('enum'):
        return schema['enum'][0]
    kind = schema.get('type')
    if kind in ('integer', 'number'):
        return 0
    if kind == 'boolean':
        return False
    if kind == 'array':
        item = sample_value_for_schema(schema.get('items') or {})
        return [item] if item not in ('', None) else []
    if kind == 'object' or schema.get('properties'):
        return {k: sample_value_for_schema(v) for k, v in (schema.get('properties') or {}).items()}
    return ''


def sample_request_for_operation(operation):
    """Query params (con sus nombres, listos para completar) y un body de ejemplo armados desde lo que el
    contrato OpenAPI declara para esta operación — para que «Probar» no abra una petición vacía que el propio
    endpoint va a rechazar por faltarle lo mínimo que exige."""
    query = {}
    for param in operation.get('parameters') or []:
        if param.get('in') == 'query':
            query[param['name']] = sample_value_for_schema(param.get('schema') or {})
    body = None
    content = (operation.get('requestBody') or {}).get('content') or {}
    json_schema = (content.get('application/json') or {}).get('schema')
    if json_schema:
        body = sample_value_for_schema(json_schema)
    return {'query': query, 'body': body}


def snapshot_assertions(status, body_text, mode='exact', ignore=()):
    """Turns an observed response into deterministic assertions.

    mode: 'status' (only the HTTP code), 'structure' (code + inferred JSON Schema), 'exact' (code + identical body).
    """
    if mode not in ('status', 'structure', 'exact'):
        raise ValueError('Modo de respuesta esperada inválido')
    rules = [{'type': 'status', 'expected': int(status)}]
    if mode == 'status':
        return rules
    try:
        parsed = json.loads(body_text)
    except (TypeError, ValueError):
        parsed = None
        is_json = False
    else:
        is_json = True
    if mode == 'structure':
        if not is_json:
            raise ValueError('La respuesta no es JSON: usa «exacta» o «solo código»')
        rules.append({'type': 'json_schema', 'schema': infer_schema(parsed)})
    elif is_json:
        wanted = copy.deepcopy(parsed)
        paths = [p for p in ignore if p]
        for path in paths:
            remove_path(wanted, path)
        rules.append({'type': 'json_matches', 'expected': wanted, 'ignore': paths})
    else:
        rules.append({'type': 'body_equals', 'expected': body_text})
    return rules


def normalize_url(value, scheme='https'):
    """'google.com/x' -> 'https://google.com/x'. Values that already carry http(s):// are returned untouched."""
    value = (value or '').strip()
    if not value or '://' in value:
        return value
    if scheme not in ('http', 'https'):
        raise ValueError('Protocolo inválido (http o https)')
    return f'{scheme}://{value.lstrip("/")}'


def validate_base_url(url, required=True):
    """Same rule as split_url (http/https, hostname, no embedded user:pass) without discarding the path/query."""
    value = (url or '').strip()
    if not value:
        if required:
            raise ValueError('URL base inválida (use http:// o https:// sin usuario/clave)')
        return value
    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('URL base inválida (use http:// o https:// sin usuario/clave)')
    return value


def validate_hostname(value):
    """A bare hostname (no scheme, no path, no port needed) for `environments.trusted_hosts` — un host de SSO
    al que un Caso UI puede navegar además de la URL base (ver automation.execute_ui)."""
    value = (value or '').strip()
    if not value or '/' in value or ' ' in value or urlparse('http://' + value).hostname != value.lower():
        raise ValueError(f'«{value}» no es un host válido (sin http://, sin ruta — solo el dominio, p. ej. auth.miempresa.com)')
    return value.lower()


def ui_session_secret_name(environment_id):
    return f'LTW_UI_SESSION_{environment_id}'


def save_ui_session(environment_id, storage_state):
    """Guarda la sesión (cookies/localStorage) que alguien capturó a mano iniciando sesión en un navegador real
    — pensado para SSO/MFA (PingID y similares) que ningún Caso UI puede completar solo, porque la aprobación
    por push al teléfono no la puede scriptear ninguna herramienta. Un Caso UI que corre contra este ambiente
    arranca ya con esa sesión cargada, sin pasar por el login. Ver recorder.capture_session()."""
    environment = get('environments', environment_id)
    if environment is None:
        raise ValueError('Ambiente inexistente')
    secret_set(ui_session_secret_name(environment_id), json.dumps(storage_state, ensure_ascii=False))
    save('environments', {**environment, 'ui_session_saved_at': now()})


def get_ui_session(environment_id):
    raw = secret_get(ui_session_secret_name(environment_id))
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def clear_ui_session(environment_id):
    environment = get('environments', environment_id)
    if environment is None:
        raise ValueError('Ambiente inexistente')
    secret_delete(ui_session_secret_name(environment_id))
    env = dict(environment)
    env.pop('ui_session_saved_at', None)
    save('environments', env)


def split_url(url):
    """'https://h:8443/a/b?x=1' -> ('https://h:8443', '/a/b?x=1'); raises ValueError on invalid URLs."""
    parsed = urlparse((url or '').strip())
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('URL inválida (use http:// o https:// sin usuario/clave)')
    path = parsed.path or '/'
    return f'{parsed.scheme}://{parsed.netloc}', path + (f'?{parsed.query}' if parsed.query else '')


def ensure_environment_for_url(project_id, url):
    """Finds (or creates) the project's environment for the URL origin. Returns (environment, path)."""
    origin, path = split_url(url)
    for env in list_project_items('environments', project_id):
        if env.get('base_url', '').rstrip('/') == origin:
            return env, path
    env = save('environments', {'name': urlparse(origin).netloc, 'project_id': project_id, 'base_url': origin,
                                'auth': {'type': 'none'}, 'variables': {}})
    return env, path


def environment_for_project(env, project_id):
    """The environment itself if it belongs to the project; otherwise the project's environment for the same base URL (created as a copy if missing)."""
    if env.get('project_id') == project_id:
        return env
    for existing in list_project_items('environments', project_id):
        if existing.get('base_url', '').rstrip('/') == env['base_url'].rstrip('/'):
            return existing
    clone = {k: copy.deepcopy(v) for k, v in env.items() if k not in ('id', 'updated_at')}
    clone['project_id'] = project_id
    return save('environments', clone)


def check_suite_origin(suite_id, origin):
    """Cases only run against the suite's environment: refuse adding a case aimed at another host."""
    suite = get('suites', suite_id)
    if suite is None:
        raise ValueError('Suite inexistente')
    env = get('environments', suite.get('environment_id'))
    if env is None:
        raise ValueError('La suite no tiene un ambiente válido')
    if env.get('base_url', '').rstrip('/') != origin.rstrip('/'):
        raise ValueError(f'La suite «{suite["name"]}» se ejecuta contra «{env["name"]}» ({env["base_url"]}); '
                         f'este destino es {origin}. Elige otra suite o guarda sin agregar a una suite.')
    return suite


def add_cases_to_suite(suite_id, case_ids, origin=None):
    """Appends cases (once) to an existing suite, keeping its policies and variables."""
    suite = check_suite_origin(suite_id, origin) if origin else get('suites', suite_id)
    if suite is None:
        raise ValueError('Suite inexistente')
    ids = list(suite['case_ids']) + [c for c in case_ids if c not in suite['case_ids']]
    extra = {}
    if suite.get('steps'):                       # keep the flow definition; new cases join as plain steps
        steps = suite_steps(suite)
        taken = [s['alias'] for s in steps]
        for case_id in ids[len(suite['case_ids']):]:
            alias = slugify_alias((get('cases', case_id) or {}).get('name') or 'paso', taken)
            taken.append(alias)
            steps.append({'case_id': case_id, 'alias': alias, 'environment_id': None, 'enrich': []})
        extra['steps'] = steps
    return save_suite(suite['name'], suite['environment_id'], ids, suite.get('project_id'), id=suite['id'],
                      on_failure=suite.get('on_failure', 'continue'), retries=suite.get('retries', 0),
                      retry_delay_s=suite.get('retry_delay_s', 0), variables=suite.get('variables'), feature_id=suite.get('feature_id'), **extra)


def check_connectivity(url, timeout=5.0):
    """DNS -> TCP -> TLS -> HTTP probe of a URL. Never raises for network failures; reports each step."""
    origin, path = split_url(url)
    parsed = urlparse(origin)
    host, https = parsed.hostname, parsed.scheme == 'https'
    port = parsed.port or (443 if https else 80)
    steps = []

    def step(name, ok, ms, detail):
        steps.append({'name': name, 'ok': ok, 'ms': round(ms, 1), 'detail': detail})
        return ok

    started = time.perf_counter()
    try:
        addresses = sorted({info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
        step('DNS', True, (time.perf_counter() - started) * 1000, ', '.join(addresses[:3]))
    except OSError as exc:
        step('DNS', False, (time.perf_counter() - started) * 1000, f'No se pudo resolver «{host}»: {exc}')
        return {'url': url, 'ok': False, 'steps': steps}
    started = time.perf_counter()
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        step('TCP', True, (time.perf_counter() - started) * 1000, f'Conexión al puerto {port}')
    except OSError as exc:
        step('TCP', False, (time.perf_counter() - started) * 1000, f'Puerto {port} inaccesible: {exc}')
        return {'url': url, 'ok': False, 'steps': steps}
    try:
        if https:
            started = time.perf_counter()
            try:
                with ssl.create_default_context().wrap_socket(sock, server_hostname=host) as tls:
                    cert = tls.getpeercert() or {}
                    step('TLS', True, (time.perf_counter() - started) * 1000, f'{tls.version()} · vence {cert.get("notAfter", "n/d")}')
            except (ssl.SSLError, OSError) as exc:
                step('TLS', False, (time.perf_counter() - started) * 1000, f'Certificado/handshake: {exc}')
                return {'url': url, 'ok': False, 'steps': steps}
    finally:
        sock.close()
    started = time.perf_counter()
    try:
        with _httpx_client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = client.get(origin + path)
        step('HTTP', True, (time.perf_counter() - started) * 1000,
             f'{response.status_code} {response.reason_phrase} · {len(response.content)} bytes' + (f' · {response.headers["server"]}' if 'server' in response.headers else ''))
    except httpx.HTTPError as exc:
        step('HTTP', False, (time.perf_counter() - started) * 1000, str(exc)[:200] or type(exc).__name__)
    return {'url': url, 'ok': all(item['ok'] for item in steps), 'steps': steps}


def dataset_cases(template, rows, project_id, mode='exact', ignore=()):
    """One deterministic case per parameter row.

    template: case dict using {{placeholders}}; rows: [{'name', 'variables': {..}, 'status': int|None, 'body': text|None}].
    When a row carries an observed response (status/body) the assertions are snapshotted from it (see snapshot_assertions);
    otherwise the template's own assertions are used.
    """
    if not rows:
        raise ValueError('Agrega al menos una fila de parámetros')
    cases = []
    for index, row in enumerate(rows, 1):
        variables = {k: v for k, v in (row.get('variables') or {}).items()}
        item = {k: copy.deepcopy(v) for k, v in template.items() if k not in ('id', 'updated_at')}
        item.update({'name': f'{template.get("name", "Caso")} · {row.get("name") or index}', 'type': 'api',
                     'project_id': project_id, 'variables': variables})
        if row.get('status') is not None:
            item['assertions'] = snapshot_assertions(row['status'], row.get('body') or '', mode, ignore)
        cases.append(item)
    return [save('cases', item) for item in cases]


# --------------------------------------------------------------------------- enrichment between steps

EnrichmentError = _execution.EnrichmentError


ALIAS_RE = re.compile(r'^[A-Za-z_][\w-]{0,40}$')
ENRICH_TARGETS = {'body': 'Body', 'headers': 'Header', 'query': 'Query', 'path': 'Ruta'}
ENRICH_ACTIONS = {'set': 'Asignar / agregar', 'remove': 'Quitar', 'merge': 'Combinar objeto'}
SOURCE_TYPES = {'literal': 'Valor fijo', 'step': 'Respuesta de un paso anterior', 'var': 'Variable', 'template': 'Texto con referencias'}
STEP_REF = _execution.STEP_REF


def slugify_alias(name, taken=()):
    base = re.sub(r'[^A-Za-z0-9_]+', '_', (name or 'paso').strip()).strip('_') or 'paso'
    if base[0].isdigit():
        base = 'p_' + base
    base = base[:36]
    alias, number = base, 2
    while alias in taken:
        alias, number = f'{base}_{number}', number + 1
    return alias


set_path = _execution.set_path
describe_enrichment = _execution.describe_enrichment


def resolve_source(source, context, variables):
    return _execution.resolve_source(source, context, variables, lambda name: secret_get(name))


def apply_enrichment(request, ops, context, variables=None, strict=True):
    """Modifies request {'path','headers','query','body'} in place. Returns (applied, problems). Moved to execution."""
    return _execution.apply_enrichment(request, ops, context, variables, strict, lambda name: secret_get(name))


def validate_enrichment(ops, previous_aliases):
    """Static checks for the editor and for save_suite. References may only point at EARLIER steps."""
    problems = []
    if not isinstance(ops, list):
        return ['las reglas de enriquecimiento deben ser una lista']
    for number, op in enumerate(ops, 1):
        label = f'regla {number}'
        if not isinstance(op, dict) or op.get('action') not in ENRICH_ACTIONS or op.get('target') not in ENRICH_TARGETS:
            problems.append(f'{label}: acción o destino inválidos')
            continue
        action, target, key = op['action'], op['target'], (op.get('path') or '').strip()
        if target in ('headers', 'query') and action != 'merge' and not key:
            problems.append(f'{label}: indica el nombre del {"header" if target == "headers" else "parámetro"}')
        if target == 'path' and action != 'set':
            problems.append(f'{label}: la ruta solo admite «Asignar»')
        if target == 'body' and action == 'remove' and not key:
            problems.append(f'{label}: indica qué campo quitar')
        if target == 'body' and key and not key.startswith('$'):
            problems.append(f'{label}: la ruta del body debe empezar con $ (p. ej. $.cliente.id)')
        if action == 'remove':
            continue
        source = op.get('source') or {}
        kind = source.get('type')
        if kind not in SOURCE_TYPES:
            problems.append(f'{label}: elige el origen del valor')
        elif kind == 'literal' and 'value' not in source:
            problems.append(f'{label}: falta el valor fijo')
        elif kind == 'var' and not (source.get('name') or '').strip():
            problems.append(f'{label}: falta el nombre de la variable')
        elif kind == 'step' and source.get('step') not in previous_aliases:
            problems.append(f'{label}: el paso «{source.get("step")}» no existe o no es anterior a este')
        elif kind == 'template':
            for alias in STEP_REF.findall(str(source.get('value', ''))):
                if alias[0] not in previous_aliases:
                    problems.append(f'{label}: el paso «{alias[0]}» no existe o no es anterior a este')
    return problems


def _parse_body(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def history_context(steps):
    """Response of the latest recorded run of each step's case (what a preview can use without calling anything)."""
    runs = list_items('runs')
    context = {}
    for step in steps:
        for run in runs:
            if run.get('case_id') == step['case_id'] and run.get('type') == 'api' and run.get('response') is not None:
                context[step['alias']] = {'http_status': run.get('http_status'), 'headers': run['response'].get('headers', {}),
                                          'body': _parse_body(run['response'].get('body'))}
                break
    return context


def preview_step(suite_or_steps, index, extra_context=None):
    """What step `index` would send after its enrichment, using recorded responses of earlier steps."""
    steps = suite_steps(suite_or_steps) if isinstance(suite_or_steps, dict) else suite_or_steps
    step = steps[index]
    case = get('cases', step['case_id'])
    if case is None:
        raise ValueError('El caso del paso ya no existe')
    context = {**history_context(steps[:index]), **(extra_context or {})}
    request = {'path': case.get('path', ''), 'headers': redact_headers(copy.deepcopy(case.get('headers') or {})),
               'query': copy.deepcopy(case.get('query') or {}), 'body': copy.deepcopy(case.get('body'))}
    variables = {**(case.get('variables') or {})}
    applied, problems = apply_enrichment(request, step.get('enrich') or [], context, variables, strict=False)
    request['headers'] = redact_headers(request['headers'])          # same as the history: tokens are never displayed
    waiting = [s['alias'] for s in steps[:index] if s['alias'] not in context]
    return {'method': case.get('method'), 'request': request, 'applied': applied, 'problems': problems, 'without_history': waiting}


def run_extractions(response, rules):
    """Pulls named values out of a response for chaining. Returns (values, errors). Moved to execution."""
    return _execution.run_extractions(_response_view(response), rules)


# --------------------------------------------------------------------------- API execution

def _resolve_dynamic(name, project_id):
    """{{seq:name}} and {{random:set.column}}: the v1 stores sequences and datasets until they move."""
    if name.startswith('seq:'):
        return str(next_named_sequence(name[4:].strip()))
    dataset_name, _, column = name[len('random:'):].strip().partition('.')
    row = dataset_sample(dataset_name, project_id)
    if row is None:
        return None
    column = column.strip()
    if column:
        return row.get(column)
    return next(iter(row.values())) if len(row) == 1 else None


def http_ports():
    """The engine's ports over the v1: looked up on every call, so tests can patch any of these names."""
    return _execution.HttpPorts(
        transport=_execution.HttpxTransport(lambda **kwargs: _httpx_client(**kwargs)),
        resolve_secret=lambda name: secret_get(name), builtin_variables=lambda: dynamic_variables(),
        resolve_dynamic=_resolve_dynamic, needs_refresh=lambda environment: token_needs_refresh(environment),
        refresh=lambda environment, variables: refresh_token(environment, variables))


def execute_api(case, environment, variables=None, persist=True, context=None, enrich=None, meta=None):
    """Runs only explicitly selected cases; callers must control allowed target hosts. The engine is
    execution.run_http (E6.3a); this keeps the v1 record and decides whether it enters the history.

    Variable precedence (low -> high): environment, case.variables, values passed by the caller (suite / chaining).
    persist=False is used by the Laboratory for ad-hoc requests that must not enter the history.
    context/enrich: responses of earlier steps of a flow and the rules that add or modify fields of THIS request
    (applied after variable substitution; a failing rule aborts before anything is sent).
    """
    run = {'id': uid(), 'case_id': case.get('id'), 'case_name': case.get('name', ''), 'type': 'api', 'started_at': now(),
           'environment_id': environment['id'], 'project_id': case.get('project_id'), 'case_snapshot': case, **(meta or {})}
    outcome = _execution.run_http(case, environment, http_ports(), variables=variables, context=context, enrich=enrich,
                                  project_id=case.get('project_id'))
    run.update(outcome.fields)
    run = scrub(run, outcome.secrets_used)
    run['finished_at'] = now()
    from . import logs
    logs.event('run.finished', run_id=run['id'], case=run['case_name'], status=run['status'], type='api', persisted=persist)
    return save('runs', run) if persist else run


# --------------------------------------------------------------------------- evidence

EVIDENCE_FOLDER_SETTING = 'evidence_folder'


def evidence_folder():
    return get_setting(EVIDENCE_FOLDER_SETTING)


def set_evidence_folder(path):
    """Valida que sea una carpeta existente y escribible antes de guardarla — se configura una sola vez,
    desde Configuraciones → Base de datos; después, «Guardar en mi carpeta» solo la lee."""
    value = (path or '').strip()
    if not value:
        raise ValueError('Indica una carpeta')
    folder = Path(value)
    if not folder.is_dir():
        raise ValueError(f'«{value}» no es una carpeta existente')
    if not os.access(folder, os.W_OK):
        raise ValueError(f'No se puede escribir en «{value}»')
    set_setting(EVIDENCE_FOLDER_SETTING, str(folder))
    return str(folder)


def save_evidence_file(filename, content):
    """Escribe `content` (str o bytes) en la carpeta de evidencia configurada, con un nombre legible — sin
    pisar un archivo existente (agrega un sufijo numérico si hace falta). Siempre a demanda: nunca se llama
    sola después de una corrida."""
    folder = evidence_folder()
    if not folder:
        raise ValueError('Todavía no configuraste una carpeta de evidencia (Configuraciones → Base de datos)')
    folder_path = Path(folder)
    # `filename` suele venir del nombre de un caso/flujo (p. ej. «GET /api/users/2»): / y \ se tratan como
    # separadores de carpeta tanto en Windows como en pathlib, así que sin sanear aquí se intentaría escribir
    # en una subcarpeta que no existe (o, peor, fuera de la carpeta configurada) en vez de guardar un archivo.
    safe_name = re.sub(r'[\\/:*?"<>|]+', '_', filename).strip() or 'evidencia'
    stem, suffix = Path(safe_name).stem, Path(safe_name).suffix
    target = folder_path / safe_name
    n = 1
    while target.exists():
        target = folder_path / f'{stem}-{n}{suffix}'
        n += 1
    if isinstance(content, (bytes, bytearray)):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding='utf-8')
    return target


def evidence_path(run_id, filename):
    """Resolves an evidence file only if it lives inside the evidence directory."""
    if not UUID_RE.fullmatch(run_id or ''):
        raise ValueError('Identificador de ejecución inválido')
    base = ARTIFACTS.resolve()
    target = (base / Path(filename).name).resolve()
    if base not in target.parents or not target.name.startswith(run_id):
        raise ValueError('Ruta de evidencia no permitida')
    if not target.is_file():
        raise FileNotFoundError('La evidencia ya no existe (puede haber sido purgada)')
    return target


def purge_evidence(max_age_days=30, max_runs=1000):
    """Retention: removes old runs and their files. Returns counts."""
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=max_age_days)
    runs = sorted(list_items('runs'), key=lambda r: r.get('started_at', ''))
    keep_from = max(0, len(runs) - max_runs)
    removed_runs = removed_files = 0
    for index, run in enumerate(runs):
        try:
            old = dt.datetime.fromisoformat(run.get('started_at', now())) < cutoff
        except ValueError:
            old = False
        if old or index < keep_from:
            for name in (run.get('screenshot'), run.get('trace')):
                if name:
                    path = ARTIFACTS / Path(name).name
                    if path.is_file():
                        path.unlink(); removed_files += 1
            delete('runs', run['id']); removed_runs += 1
    return {'runs': removed_runs, 'files': removed_files}


# --------------------------------------------------------------------------- portability

MAX_ENTRY_BYTES = 10_000_000
MAX_TOTAL_BYTES = 100_000_000
MAX_ENTRIES = 5000
REFERENCE_FIELDS = {'project_id': 'projects', 'module_id': 'modules', 'environment_id': 'environments',
                    'case_id': 'cases', 'suite_id': 'suites', 'feature_id': 'features', 'story_id': 'user_stories',
                    'linked_case_id': 'cases'}


def _sanitize_for_export(table, obj):
    obj = copy.deepcopy(obj)
    if table == 'environments':
        obj.pop('secrets', None)
        obj.pop('ui_session_saved_at', None)   # la sesión en sí vive en el llavero de ESTA máquina, bajo el id actual del ambiente — importarla con otro id (o en otra máquina) no la trae consigo
        obj['variables'] = {k: v for k, v in obj.get('variables', {}).items() if not SENSITIVE_NAME.search(k)}
    elif table == 'schedules':
        obj['enabled'] = False
    elif table == 'cases':
        obj['headers'] = {k: v for k, v in (obj.get('headers') or {}).items() if k.lower() not in SENSITIVE_HEADERS}
    elif table == 'runs':
        for key in ('request', 'response', 'screenshot', 'trace'):
            obj.pop(key, None)
    elif table == 'modules':
        obj.pop('source_spec', None)
    return obj


def _record(table, identifier):
    """A portable record by id, wherever it lives now (projects: the new database)."""
    if table == 'projects':
        return get_project(identifier)
    if table == 'user_stories':
        return get_story(identifier)
    if table == 'test_case_specs':
        return get_test_case_spec(identifier)
    return get(table, identifier)


def _records(table):
    if table == 'projects':
        return list_projects()
    if table == 'user_stories':
        return list_stories()
    if table == 'test_case_specs':
        return list_test_case_specs()
    return list_items(table)


def _closure(project_id=None, case_ids=None, suite_ids=None):
    """Selects records for a project / case / suite export including their dependencies."""
    selected = {t: {} for t in PORTABLE_TABLES}

    def add(table, item):
        if item:
            selected[table][item['id']] = item

    if case_ids or suite_ids:
        case_ids = list(case_ids or [])
        for suite_id in suite_ids or []:
            suite = get('suites', suite_id)
            if suite is None:
                raise ValueError('Suite inexistente')
            add('suites', suite)
            add('environments', get('environments', suite.get('environment_id')))
            for step in suite.get('steps') or []:
                if step.get('environment_id'):
                    add('environments', get('environments', step['environment_id']))
            case_ids += list(suite.get('case_ids', []))
        for case_id in case_ids:
            case = get('cases', case_id)
            if case is None:
                raise ValueError('Caso inexistente')
            add('cases', case)
            add('modules', get('modules', case['module_id']) if case.get('module_id') else None)
        for table in ('suites', 'cases', 'environments', 'modules'):
            for item in list(selected[table].values()):
                if item.get('project_id'):
                    add('projects', get_project(item['project_id']))
    elif project_id:
        add('projects', get_project(project_id))
        for table in PORTABLE_TABLES[1:]:   # every portable table but projects, the moved ones included
            for item in list_project_items(table, project_id):
                add(table, item)
    else:
        for table in PORTABLE_TABLES:
            for item in _records(table):
                add(table, item)
    return selected


def export_workspace(destination, include_runs=False, project_id=None, case_ids=None, suite_ids=None):
    """Whole workspace, one project, or selected cases/suites (with dependencies)."""
    destination = Path(destination)
    selected = _closure(project_id, case_ids, suite_ids)
    scope = 'selection' if (case_ids or suite_ids) else 'project' if project_id else 'workspace'
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json', json.dumps({'format': 'local-test-workspace', 'schema_version': 1, 'created_at': now(), 'scope': scope}, indent=2))
        for table in PORTABLE_TABLES:
            for obj in selected[table].values():
                z.writestr(f'{table}/{obj["id"]}.json', json.dumps(_sanitize_for_export(table, obj), ensure_ascii=False))
        if include_runs and scope == 'workspace':
            for obj in list_items('runs'):
                z.writestr(f'runs/{obj["id"]}.json', json.dumps(_sanitize_for_export('runs', obj), ensure_ascii=False))
    return destination


def _safe_entry_name(name):
    return not (name.startswith('/') or '\\' in name or '..' in name.split('/') or ':' in name or '\x00' in name)


def read_package(source):
    """Validates a ZIP without touching the database. Returns {'manifest', 'records': [(table, obj)]}."""
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile:
        raise ValueError('El archivo no es un ZIP válido.')
    with archive as z:
        entries = z.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL_BYTES:
            raise ValueError('Paquete demasiado grande.')
        names = [e.filename for e in entries]
        if len(set(names)) != len(names):
            raise ValueError('Paquete con entradas duplicadas.')
        if 'manifest.json' not in names:
            raise ValueError('Falta manifest.json.')
        records, manifest = [], None
        for e in entries:
            if not _safe_entry_name(e.filename) or e.is_dir():
                raise ValueError('Entrada ZIP inválida.')
            if (e.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Entrada ZIP inválida (enlace simbólico).')
            if e.file_size > MAX_ENTRY_BYTES or (e.compress_size and e.file_size / e.compress_size > 200 and e.file_size > 100_000):
                raise ValueError('Entrada ZIP sospechosa (tamaño/ratio).')
            raw = z.open(e).read(MAX_ENTRY_BYTES + 1)
            if len(raw) > MAX_ENTRY_BYTES:
                raise ValueError('Entrada ZIP demasiado grande.')
            try:
                obj = json.loads(raw)
            except ValueError:
                raise ValueError(f'JSON inválido en {e.filename}.')
            if e.filename == 'manifest.json':
                manifest = obj
                continue
            parts = e.filename.split('/')
            if len(parts) != 2 or parts[0] not in PORTABLE_TABLES or not parts[1].endswith('.json'):
                raise ValueError('Entrada ZIP inválida.')
            if not isinstance(obj, dict) or not isinstance(obj.get('id'), str) or not UUID_RE.fullmatch(obj['id']):
                raise ValueError(f'Registro inválido en {e.filename}.')
            if 'name' in obj and not isinstance(obj['name'], str):
                raise ValueError(f'Nombre inválido en {e.filename}.')
            if parts[1] != obj['id'] + '.json':
                raise ValueError(f'El nombre de {e.filename} no coincide con su id.')
            if 'case_ids' in obj and (not isinstance(obj['case_ids'], list) or not all(isinstance(x, str) for x in obj['case_ids'])):
                raise ValueError(f'case_ids inválido en {e.filename}.')
            records.append((parts[0], obj))
    if not isinstance(manifest, dict) or manifest.get('format') != 'local-test-workspace' or manifest.get('schema_version') != 1:
        raise ValueError('Formato o versión incompatible.')
    return {'manifest': manifest, 'records': records}


def preview_import(source, strategy='merge'):
    """What an import would do, without changing anything."""
    if strategy not in ('merge', 'replace', 'new'):
        raise ValueError('Estrategia inválida')
    package = read_package(source)
    summary = {t: {'total': 0, 'new': 0, 'existing': 0} for t in PORTABLE_TABLES}
    items, warnings = [], []
    ids = {obj['id'] for _, obj in package['records']}
    for table, obj in package['records']:
        exists = strategy != 'new' and _record(table, obj['id']) is not None
        summary[table]['total'] += 1
        summary[table]['existing' if exists else 'new'] += 1
        label = obj.get('name') or obj['id'][:8]
        items.append({'table': table, 'name': label, 'action': ('omitir' if strategy == 'merge' else 'reemplazar') if exists else 'crear'})
        for field, ref_table in REFERENCE_FIELDS.items():
            ref = obj.get(field)
            if ref and ref not in ids and _record(ref_table, ref) is None:
                warnings.append(f'{table}/{label}: la referencia {field} no existe; se vaciará')
        for case_id in obj.get('case_ids', []):
            if case_id not in ids and get('cases', case_id) is None:
                warnings.append(f'suite {label}: el caso {case_id[:8]} no existe y se omitirá')
        for env_id in obj.get('environment_ids', []):
            if env_id not in ids and get('environments', env_id) is None:
                warnings.append(f'{table}/{label}: un ambiente ligado ya no existe y se quitará')
        for group_id in obj.get('module_group_ids', []):
            if group_id not in ids and get('module_groups', group_id) is None:
                warnings.append(f'{table}/{label}: un módulo ligado ya no existe y se quitará')
        if table == 'schedules':
            warnings.append(f'programación {label}: se importará desactivada')
    return {'scope': package['manifest'].get('scope', 'workspace'), 'summary': summary, 'items': items, 'warnings': sorted(set(warnings))}


def _free_project_name(name):
    """A name not taken yet: an imported project never merges into another one by name."""
    candidate, n = name, 1
    while find_project_by_name(candidate) is not None:
        n += 1
        candidate = f'{name} (importado{"" if n == 2 else f" {n - 1}"})'
    return candidate


def _import_project(obj, strategy):
    """True when the project was written."""
    current = get_project(obj['id'])
    if current is not None:
        if strategy == 'merge':
            return False
        update_project(obj['id'], obj.get('name') or current['name'], obj.get('description') or '')
    else:
        _v2().invoke('projects.create', {'name': _free_project_name((obj.get('name') or '').strip() or 'Proyecto'),
                                         'description': obj.get('description') or '', 'id': obj['id']})
        counters = obj.get('id_counters') or {}
        for applies_to, prefix in (obj.get('id_prefixes') or {}).items():
            if applies_to in V1_CODE_TYPES and prefix:
                _v2().invoke('projects.codes.configure', {'artifact_type': V1_CODE_TYPES[applies_to], 'prefix': prefix,
                                                          'reserve': int(counters.get(applies_to, 0) or 0)},
                             project_id=obj['id'])
    if obj.get('disabled') is not None:
        set_project_enabled(obj['id'], not obj['disabled'])
    return True


_STORY_ARGS = ('as_a', 'i_want', 'so_that', 'feature_id', 'priority', 'criteria', 'definition_of_ready', 'definition_of_done',
               'depends_on', 'story_points', 'assigned_to', 'business_rules', 'assumptions', 'risks', 'out_of_scope', 'content',
               'custom_fields', 'input_template_id')


def _import_story(obj, strategy):
    """True when the story was written. References that do not exist here (feature, assignee) are dropped."""
    if not obj.get('project_id') or get_project(obj['project_id']) is None:
        return False
    fields = {k: obj.get(k) for k in _STORY_ARGS}
    if fields['feature_id'] and get('features', fields['feature_id']) is None:
        fields['feature_id'] = None
    if fields['assigned_to'] and get('users', fields['assigned_to']) is None:
        fields['assigned_to'] = None
    if get_story(obj['id']) is not None:
        if strategy == 'merge':
            return False
        update_user_story(obj['id'], obj.get('title') or '', status=obj.get('status'), **fields)
        return True
    create_user_story(obj.get('title') or '', obj['project_id'], source=obj.get('source') or 'import', story_id=obj['id'], **fields)
    if obj.get('status') and obj['status'] != 'draft':
        update_user_story(obj['id'], obj.get('title') or '', status=obj['status'], **fields)
    return True


_SPEC_ARGS = ('story_id', 'feature_id', 'preconditions', 'steps', 'priority', 'type', 'linked_case_id', 'custom_fields',
              'input_template_id', 'criteria_ids')


def _import_spec(obj, strategy):
    """True when the specification was written. References that do not exist here are dropped."""
    if not obj.get('project_id') or get_project(obj['project_id']) is None:
        return False
    fields = {k: obj.get(k) for k in _SPEC_ARGS}
    if fields['story_id'] and get_story(fields['story_id']) is None:
        fields['story_id'] = None
    if fields['feature_id'] and get('features', fields['feature_id']) is None:
        fields['feature_id'] = None
    if fields['linked_case_id'] and get('cases', fields['linked_case_id']) is None:
        fields['linked_case_id'] = None
    if fields['input_template_id'] and get_input_template(fields['input_template_id']) is None:
        fields['input_template_id'] = None
    if get_test_case_spec(obj['id']) is not None:
        if strategy == 'merge':
            return False
        update_test_case_spec(obj['id'], obj.get('title') or '', status=obj.get('status'), **fields)
        return True
    create_test_case_spec(obj.get('title') or '', obj['project_id'], source=obj.get('source') or 'import',
                          spec_id=obj['id'], **fields)
    if obj.get('status') == 'ready':
        update_test_case_spec(obj['id'], obj.get('title') or '', status='ready', **fields)
    return True


def _import_moved(table, obj, strategy):
    """True when the record was written in the new database (a case, a flow or a suite)."""
    if not obj.get('project_id') or get_project(obj['project_id']) is None:
        return False
    if get(table, obj['id']) is not None and strategy == 'merge':
        return False
    save(table, obj)
    return True


def _import_case(obj, strategy):
    return _import_moved('cases', obj, strategy)


def import_workspace(source, strategy='merge'):
    """Validates everything first, then writes in a single transaction (all or nothing)."""
    if strategy not in ('merge', 'replace', 'new'):
        raise ValueError('Estrategia inválida')
    package = read_package(source)
    data = package['records']
    imported = {t: 0 for t in PORTABLE_TABLES}
    ids = {obj['id'] for _, obj in data}
    id_map = {obj['id']: uid() for _, obj in data} if strategy == 'new' else {}
    prepared = []
    for table, obj in data:
        obj = copy.deepcopy(obj)
        if strategy == 'new':
            obj['id'] = id_map[obj['id']]
        for field, ref_table in REFERENCE_FIELDS.items():
            ref = obj.get(field)
            if not ref:
                continue
            if ref in id_map:
                obj[field] = id_map[ref]
            elif ref not in ids and _record(ref_table, ref) is None:
                obj[field] = None
        if 'case_ids' in obj:
            obj['case_ids'] = [id_map.get(x, x) for x in obj['case_ids'] if x in ids or get('cases', x) is not None]
        if table == 'modules' and obj.get('environment_ids'):
            obj['environment_ids'] = [id_map.get(e, e) for e in obj['environment_ids'] if e in ids or e in id_map or get('environments', e)]
        if table == 'modules' and obj.get('module_group_ids'):
            obj['module_group_ids'] = [id_map.get(g, g) for g in obj['module_group_ids'] if g in ids or g in id_map or get('module_groups', g)]
        if table == 'suites' and obj.get('steps'):    # flow steps (UI cases also have a 'steps' key: their browser steps): remap case / environment ids, drop steps whose case is gone
            kept = set(obj['case_ids'])
            steps = []
            for step in obj['steps']:
                step['case_id'] = id_map.get(step.get('case_id'), step.get('case_id'))
                env = step.get('environment_id')
                if env:
                    step['environment_id'] = id_map.get(env, env) if (env in ids or env in id_map or get('environments', env)) else None
                if step['case_id'] in kept:
                    steps.append(step)
            obj['steps'] = steps
        if table == 'schedules':
            obj['enabled'] = False
        if table == 'user_stories' and strategy == 'new':
            # criteria ids are global keys in the new database: a copy needs its own
            for criterion in obj.get('criteria') or []:
                criterion['id'] = uid()
            obj['depends_on'] = [id_map.get(d, d) for d in obj.get('depends_on') or []]
        if table == 'test_case_specs' and strategy == 'new':
            for step in obj.get('steps') or []:   # step ids are global keys in the new database too
                step.pop('id', None)
        prepared.append((table, obj))
    # Projects live in the new database: they are written first, through their capabilities; the v1 records
    # follow in one transaction. A failure in the second step leaves the projects, which an import retries.
    for table, obj in prepared:
        if table == 'projects' and _import_project(obj, strategy):
            imported['projects'] += 1
    for table, obj in prepared:
        if table == 'cases' and _import_case(obj, strategy):
            imported['cases'] += 1
    for table, obj in prepared:
        if table == 'user_stories' and _import_story(obj, strategy):
            imported['user_stories'] += 1
    for table, obj in prepared:
        if table == 'test_case_specs' and _import_spec(obj, strategy):
            imported['test_case_specs'] += 1
    for moved in V2_CONFIG_TABLES + tuple(V2_RECORDS):   # they live in the new database (CR-5 to CR-27)
        for table, obj in prepared:
            if table == moved and _import_moved(table, obj, strategy):
                imported[table] += 1
    for moved in ('suites', 'suite_groups', 'schedules'):   # after the cases they run and the specifications they implement
        for table, obj in prepared:
            if table == moved and _import_moved(table, obj, strategy):
                imported[table] += 1
    with transaction() as con:
        for table, obj in prepared:
            if table in ('projects', 'cases', 'user_stories', 'test_case_specs', 'suites', 'suite_groups', 'schedules') \
                    or table in V2_CONFIG_TABLES or table in V2_RECORDS:
                continue
            exists = con.execute(f'SELECT 1 FROM {table} WHERE id=?', (obj['id'],)).fetchone()
            if exists and strategy == 'merge':
                continue
            save_in(con, table, obj)
            imported[table] += 1
    from . import logs
    logs.event('workspace.imported', strategy=strategy, counts=imported)
    return imported
