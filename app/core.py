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
from feid_quality.platform.secrets.store import SecretStore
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
SENSITIVE_HEADERS = ('authorization', 'cookie', 'set-cookie', 'x-api-key', 'proxy-authorization')
SENSITIVE_NAME = re.compile(r'token|password|passwd|secret|key|authorization|cookie', re.I)
# 'categories'/'templates'/'regions' NO están acá -- tienen su propio esquema tipado (columnas reales, no el
# (id, payload) genérico), ver app/infrastructure/sqlite_repositories.py -- `initialize()` ya no las toca.
# 'projects' (E4.1) and 'user_stories' (E4.2) moved to the new database: portable (PORTABLE_TABLES), no longer v1 tables.
TABLES = ('module_groups', 'modules', 'environments', 'cases', 'features', 'suites', 'schedules', 'datasets', 'suite_groups', 'integrations',
          'test_case_specs', 'spec_templates', 'report_layouts')
PORTABLE_TABLES = ('projects',) + TABLES + ('user_stories',)
ALL_TABLES = TABLES + ('settings', 'runs', 'taps', 'interfaces', 'lab_history', 'llm_profiles', 'sequences', 'users', 'exploration_trees')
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


_SEEDED_TEMPLATES_FOR = set()   # str(DB), or 'azure' — which backends already got their default spec_templates this process
_seed_lock = threading.Lock()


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
    # initialize() runs at the top of EVERY list_items/get/save/delete call — seed_default_spec_templates()
    # itself goes through those same calls, so re-checking "are the defaults there" on every single one of them
    # would mean an extra query per operation, forever. This cache (keyed by backend/DB, since tests swap DB
    # paths via monkeypatch) makes the check — and the reentrant initialize() calls from inside the seed
    # itself — a no-op after the first time for that database. reset_workspace() clears the sqlite key since
    # it deletes and recreates the file.
    if key not in _SEEDED_TEMPLATES_FOR:
        with _seed_lock:
            if key not in _SEEDED_TEMPLATES_FOR:
                _SEEDED_TEMPLATES_FOR.add(key)
                seed_default_spec_templates()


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
    _SEEDED_TEMPLATES_FOR.discard(str(DB))   # the file is gone — the fresh one needs the defaults seeded again
    initialize()


MOVED_TABLES = {'projects': 'get_project / list_projects / create_project',
                'user_stories': 'get_story / list_stories / create_user_story'}


def _not_moved(table):
    """A table whose context moved to the new database must never be read or written here again (D7)."""
    if table in MOVED_TABLES:
        raise RuntimeError(f'«{table}» vive en la base nueva; usa core.{MOVED_TABLES[table]}')


def list_items(table):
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
    items = list_items(table)
    if project_id is None:
        return items
    return [item for item in items if item.get('project_id') == project_id]


def get(table, identifier):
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
    for template in list_items('spec_templates'):
        if template.get('project_id') is None and template.get('is_builtin') and \
                not (template.get('kind') == 'input' and template.get('applies_to') == 'user_story'):
            adopt_template(template['id'], project['id'])
    return project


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
        for table in ('module_groups', 'modules', 'environments', 'cases', 'features', 'suites', 'schedules', 'taps', 'datasets', 'suite_groups', 'integrations',
                       'test_case_specs')
    }
    stats['user_stories'] = len(list_stories(project_id))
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
    for template in list_items('spec_templates'):
        if template.get('project_id') == project_id:
            delete('spec_templates', template['id'])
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


CASCADE_TABLES = ('module_groups', 'modules', 'environments', 'cases', 'features', 'suites', 'schedules', 'taps', 'datasets', 'suite_groups', 'integrations',
                  'test_case_specs')   # user stories live in the new database: projects.delete removes them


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
             'feature_id': r['feature_id'], 'assigned_to': process['assigned_to'],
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
    linked = [t for t in list_items('test_case_specs') if t.get('story_id') == story_id]
    if linked:
        raise ValueError(f'No se puede eliminar: tiene {len(linked)} caso(s) de prueba ligado(s). Desvincúlalos primero.')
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


def create_test_case_spec(title, project_id, story_id=None, feature_id=None, preconditions='', steps=None,
                          priority='medium', type='functional', linked_case_id=None, source='manual', custom_fields=None,
                          input_template_id=None, criteria_ids=None):
    title = (title or '').strip()
    if not title:
        raise ValueError('El título del caso de prueba es obligatorio')
    story = get_story(story_id)
    if story_id and story is None:
        raise ValueError('Historia de usuario inexistente')
    if feature_id and get('features', feature_id) is None:
        raise ValueError('Funcionalidad inexistente')
    if linked_case_id and get('cases', linked_case_id) is None:
        raise ValueError('Caso API/UI inexistente')
    item = {'title': title, 'preconditions': (preconditions or '').strip(), 'steps': _clean_test_steps(steps),
            'priority': priority if priority in PRIORITIES else 'medium', 'type': type if type in TEST_CASE_TYPES else 'functional',
            'status': 'automated' if linked_case_id else 'draft', 'source': source if source in STORY_SOURCES else 'manual', 'project_id': project_id,
            'custom_fields': _clean_custom_fields(custom_fields), 'criteria_ids': _clean_criteria_ids(criteria_ids, story)}
    for key, value in (('story_id', story_id), ('feature_id', feature_id), ('linked_case_id', linked_case_id), ('input_template_id', input_template_id)):
        if value:
            item[key] = value
    code = next_record_code(project_id, 'test_case')
    if code:
        item['code'] = code
    return save('test_case_specs', item)


def update_test_case_spec(spec_id, title, story_id=None, feature_id=None, preconditions='', steps=None,
                          priority='medium', type='functional', linked_case_id=None, status=None, custom_fields=None,
                          input_template_id=None, criteria_ids=None):
    spec = get('test_case_specs', spec_id)
    if spec is None:
        raise ValueError('Caso de prueba inexistente')
    title = (title or '').strip()
    if not title:
        raise ValueError('El título del caso de prueba es obligatorio')
    story = get_story(story_id)
    if story_id and story is None:
        raise ValueError('Historia de usuario inexistente')
    if feature_id and get('features', feature_id) is None:
        raise ValueError('Funcionalidad inexistente')
    if linked_case_id and get('cases', linked_case_id) is None:
        raise ValueError('Caso API/UI inexistente')
    spec.update({'title': title, 'preconditions': (preconditions or '').strip(), 'steps': _clean_test_steps(steps),
                'priority': priority if priority in PRIORITIES else 'medium', 'type': type if type in TEST_CASE_TYPES else 'functional',
                'custom_fields': _clean_custom_fields(custom_fields), 'criteria_ids': _clean_criteria_ids(criteria_ids, story)})
    spec['story_id'] = story_id or None
    spec['feature_id'] = feature_id or None
    spec['linked_case_id'] = linked_case_id or None
    spec['input_template_id'] = input_template_id or None
    if status in TEST_CASE_STATUSES:
        spec['status'] = status
    elif linked_case_id:
        spec['status'] = 'automated'
    elif spec.get('status') == 'automated':
        spec['status'] = 'draft'   # ya no está ligado a un Caso ejecutable: "automatizado" dejaría de ser cierto
    return save('test_case_specs', spec)


def delete_test_case_spec(spec_id):
    if get('test_case_specs', spec_id) is None:
        raise ValueError('Caso de prueba inexistente')
    delete('test_case_specs', spec_id)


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
    specs = [s for s in list_items('test_case_specs') if s.get('story_id') == story_id]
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
        result.append({'action': action, 'expected': expected, 'type': step_type, 'data': data,
                       'mapping': mapping, 'technical': technical})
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
# Eje PROPIO de `report_layouts` -- spec_templates.py (Plantillas) NO SE TOCA, así que no amplía
# TEMPLATE_APPLIES_TO/TEMPLATE_KINDS (create_spec_template/update_spec_template los validan contra esos dos,
# y Plantillas comparte este módulo -- ensancharlos le cambiaría la validación sin tocar su archivo). Los 7
# son el mismo eje que las 7 Category del sistema (ver domain_bootstrap.CATEGORY_SEEDS/
# LEGACY_APPLIES_TO_TO_CATEGORY); 'report' se mantiene por compatibilidad con datos ya guardados (antes de
# que Suite/Caso ejecutable/Evidencia/Matriz de trazabilidad tuvieran su propio valor).
REPORT_LAYOUT_APPLIES_TO = ('user_story', 'test_case', 'report', 'suite', 'executable_case', 'evidence', 'traceability_matrix')
REPORT_LAYOUT_KINDS = ('input', 'output', 'mixed')

CUSTOM_FIELD_TYPES = ('text', 'textarea', 'list', 'bullet_list', 'checklist', 'table', 'image', 'attachment', 'radio')
# 'list' se mantiene en CUSTOM_FIELD_TYPES (compatibilidad: valida/renderiza igual que siempre para datos YA
# guardados) pero se retira de CUSTOM_FIELD_TYPE_LABELS -- deja de ofrecerse en el selector "Tipo" para campos
# NUEVOS. 'checklist' es su reemplazo (misma forma [{'text','done'}], mismo render con casillas); 'bullet_list'
# ("Lista") es genuinamente nuevo: viñetas simples, sin casillas, forma [str, ...].
CUSTOM_FIELD_TYPE_LABELS = {'text': 'Texto corto', 'textarea': 'Texto largo', 'bullet_list': 'Lista',
                            'checklist': 'Check', 'table': 'Tabla', 'image': 'Imagen', 'attachment': 'Adjunto',
                            'radio': 'Radio (opción única)'}
# Tipos cuya declaración en la Plantilla necesita config extra más allá de field_key/field_type/label -- hoy
# solo 'radio' (sus opciones fijas, ver _clean_template_node).
CUSTOM_FIELD_TYPES_WITH_OPTIONS = ('radio',)

# Campos FIJOS de cada `applies_to`: los que ya tienen su propio editor/renderer especializado, no un `field_type`
# genérico. Una plantilla puede referenciar cualquiera de estos (field_type=None) además de definir los suyos.
# Incluye los METADATOS de registro (title/feature_id/priority/status/story_points/assigned_to/depends_on para
# HU; title/story_id/feature_id/priority/type/linked_case_id para Caso de prueba) — ya no están fuera de toda
# plantilla: son campos conocidos más, que cada plantilla ubica donde quiera (las 4 por defecto los agrupan en
# su propio grupo "General", ver DEFAULT_SPEC_TEMPLATES más abajo).
KNOWN_STORY_FIELDS = ('title', 'feature_id', 'priority', 'status', 'as_a', 'i_want', 'so_that', 'content', 'criteria',
                      'given', 'when', 'then', 'definition_of_ready', 'definition_of_done', 'business_rules',
                      'assumptions', 'risks', 'out_of_scope', 'story_points', 'assigned_to', 'depends_on',
                      'linked_test_cases')   # slot de solo-UI: gestión de Casos de prueba ligados — no es un
                                              # atributo de la Historia (la relación ya vive en test_case_specs.
                                              # story_id), solo una sección que una plantilla de entrada puede
                                              # ubicar en su árbol, igual que 'given'/'when'/'then' no aplican a
                                              # todas las plantillas de HU.
KNOWN_TEST_CASE_FIELDS = ('title', 'story_id', 'feature_id', 'linked_case_id', 'preconditions', 'steps', 'expected', 'priority', 'type')
KNOWN_REPORT_FIELDS = ('story', 'as_a', 'i_want', 'so_that', 'content', 'criteria', 'definition_of_ready', 'definition_of_done',
                       'business_rules', 'assumptions', 'business_risks', 'out_of_scope', 'dependencies', 'test_cases',
                       'traceability', 'matrix', 'summary', 'coverage', 'risks', 'story_points', 'assigned_to',
                       'preconditions', 'steps', 'expected', 'priority', 'type',
                       # Suite (reporting.build_suite_group_report_data), Caso ejecutable API/UI (reporting.
                       # build_case_report_data) y Evidencia de una corrida (evidence_report.build_report_data) —
                       # mismo pool compartido 'report' que HU/TC/Matriz, no uno nuevo por tipo (ver report_tree.py).
                       'suite_status', 'suite_kpis', 'suite_trend', 'suite_members',
                       'case_status', 'case_target', 'case_kpis', 'case_trend', 'case_recent_runs',
                       'evidence_status', 'evidence_summary', 'evidence_verdict', 'evidence_steps')
KNOWN_FIELDS_BY_APPLIES_TO = {'user_story': KNOWN_STORY_FIELDS, 'test_case': KNOWN_TEST_CASE_FIELDS, 'report': KNOWN_REPORT_FIELDS}

# Las 7 plantillas globales por defecto viven en default_spec_templates.json (al lado de este archivo, NO en
# ROOT/data — ese es el directorio de datos de runtime, gitignored) — versionado, legible y editable sin tocar
# Python. seed_default_spec_templates() las sincroniza en SQLite sin condición en cada arranque (ver abajo); el
# JSON es la fuente de verdad real, la fila en la base es solo una copia materializada para que las páginas la
# consulten igual que a cualquier plantilla propia de un proyecto (mismo core.list_items/core.get).
with open(Path(__file__).resolve().parent / 'default_spec_templates.json', encoding='utf-8') as _f:
    DEFAULT_SPEC_TEMPLATES = json.load(_f)


def seed_default_spec_templates():
    """Idempotente: CREA las que falten (por nombre, entre las globales `is_builtin`) y re-sincroniza el `body`
    de las que ya existen con la definición ACTUAL de DEFAULT_SPEC_TEMPLATES — se puede llamar en cada
    `initialize()` sin duplicar nada. Un builtin global nunca es editable por nadie (el editor las deja
    `disabled`, ver spec_templates.py) — la ÚNICA forma en que su `body` guardado puede divergir de
    DEFAULT_SPEC_TEMPLATES es que haya quedado sembrado por una versión anterior del código (antes del árbol de
    nodos; o, como ahora, antes de que esta plantilla agrupara sus campos fijos en secciones de primer nivel)
    — por eso re-sincronizar sin condición es seguro y, a diferencia de detectar "¿le falta 'kind'?", cubre
    también los cambios de ESTRUCTURA (no solo de formato) de una ronda a la siguiente."""
    existing = {t['name']: t for t in list_items('spec_templates') if t.get('project_id') is None and t.get('is_builtin')}
    for tpl in DEFAULT_SPEC_TEMPLATES:
        current = existing.get(tpl['name'])
        cleaned_body = _clean_template_body(tpl['body'], tpl['applies_to'])
        if current is None:
            save('spec_templates', {'name': tpl['name'], 'description': tpl['description'], 'kind': tpl['kind'],
                                    'applies_to': tpl['applies_to'], 'body': cleaned_body, 'is_builtin': True, 'project_id': None})
        else:
            current['body'] = cleaned_body
            save('spec_templates', current)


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


def create_spec_template(name, kind, applies_to, body=None, project_id=None, description='', linked_story_fields=None):
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre de la plantilla es obligatorio')
    if kind not in TEMPLATE_KINDS:
        raise ValueError('Tipo de plantilla inválido')
    if applies_to not in TEMPLATE_APPLIES_TO:
        raise ValueError('«Aplica a» inválido')
    item = {'name': name, 'description': (description or '').strip(), 'kind': kind, 'applies_to': applies_to,
            'body': _clean_template_body(body, applies_to), 'is_builtin': False, 'project_id': project_id,
            'linked_story_fields': _clean_linked_story_fields(linked_story_fields, applies_to, project_id)}
    return save('spec_templates', item)


def update_spec_template(template_id, name, description='', body=None, linked_story_fields=None):
    template = get('spec_templates', template_id)
    if template is None:
        raise ValueError('Plantilla inexistente')
    if template.get('project_id') is None:
        raise ValueError('Las plantillas globales no se editan directamente — adoptala a tu proyecto para personalizarla')
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre de la plantilla es obligatorio')
    new_body = _clean_template_body(body, template['applies_to'])
    # Impacto sobre registros YA GUARDADOS (solo tiene sentido para una Plantilla de ENTRADA, la única que
    # define custom_fields de verdad) -- nunca modifica esos registros, solo deja un aviso consultable
    # después en la propia plantilla (ver core._field_impact y la pestaña "Impacto" del editor).
    impact = _field_impact(template_id, template.get('body'), new_body) if template['kind'] == 'input' else None
    template.update({'name': name, 'description': (description or '').strip(), 'body': new_body,
                     'linked_story_fields': _clean_linked_story_fields(linked_story_fields, template['applies_to'], template['project_id'])})
    if impact:
        template.setdefault('field_impact_log', []).append(impact)
    return save('spec_templates', template)


def delete_spec_template(template_id):
    """Elimina una plantilla PROPIA del proyecto — o, si es una adoptada (`cloned_from`), solo DESVINCULA la
    copia local; el original de la biblioteca global nunca se toca acá (ver pages/spec_templates.py, que es
    quien decide cuál palabra usar en la UI — la operación de datos es la misma en los dos casos). Para esta
    primera versión, bloqueada por completo mientras haya Historias/Casos de prueba que la tengan asignada
    (ver count_template_usage) — no hay todavía una forma de reasignarlos en bloque a otra plantilla."""
    template = get('spec_templates', template_id)
    if template is None:
        raise ValueError('Plantilla inexistente')
    if template.get('project_id') is None:
        raise ValueError('Las plantillas globales no se eliminan desde un proyecto')
    if count_template_usage(template_id) > 0:
        raise ValueError('No se puede eliminar/desvincular: hay Historias o Casos de prueba que la tienen asignada ahora mismo')
    # Si era la plantilla por defecto del proyecto para algún applies_to, ese puntero quedaría apuntando a un
    # id inexistente — se limpia acá para no tener que validarlo cada vez que se lee (ver get_default_template_id).
    project = get_project(template['project_id'])
    if project is not None:
        defaults = dict(project.get('default_templates') or {})
        if any(tid == template_id for tid in defaults.values()):
            _set_project_setting(project['id'], 'default_templates',
                                 {k: v for k, v in defaults.items() if v != template_id} or None)
    delete('spec_templates', template_id)


def count_template_usage(template_id):
    """Cuántas Historias de usuario y Casos de prueba tienen esta plantilla de ENTRADA asignada ahora mismo —
    para avisar (no bloquear) antes de eliminarla, ver delete_spec_template/pages/spec_templates.py. Una
    plantilla de SALIDA (reporte) nunca queda ligada a un registro, así que acá siempre da 0 para esas — no
    hace falta distinguir el caso, el conteo ya resuelve a cero por su cuenta."""
    return (sum(1 for s in list_stories() if s.get('input_template_id') == template_id)
            + sum(1 for s in list_items('test_case_specs') if s.get('input_template_id') == template_id))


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
    # The counter lives in the new database (projects.codes.configure); test cases are still v1 records.
    table = CODE_APPLIES_TO_TABLE[applies_to]
    pending = [item for item in reversed(list_project_items(table, project_id)) if not item.get('code')]
    codes = iter(_v2().invoke('projects.codes.configure', {'artifact_type': V1_CODE_TYPES[applies_to], 'prefix': prefix,
                                                           'reserve': len(pending)}, project_id=project_id)['codes'])
    for item in pending:
        item['code'] = next(codes)
        save(table, item)


def next_record_code(project_id, applies_to):
    """Código a asignar a un registro NUEVO ('HU-004', ...) — None si el proyecto no configuró prefijo para
    `applies_to` (ver set_id_prefix), en cuyo caso el registro simplemente no tiene `code`."""
    project = get_project(project_id)
    if not (project or {}).get('id_prefixes', {}).get(applies_to):
        return None
    codes = _v2().invoke('projects.codes.next', {'artifact_type': V1_CODE_TYPES[applies_to]}, project_id=project_id)['codes']
    return codes[0] if codes else None


def _slugify_field_key(label):
    return re.sub(r'[^a-z0-9]+', '_', (label or '').strip().lower()).strip('_') or uid()


def _clean_template_node(entry, known):
    """Normaliza UN nodo del árbol — recursivo para 'group'. Devuelve None si el nodo queda vacío (se descarta).
    Un nodo viejo (plano, sin 'kind') se sube de versión a un campo que referencia un field_key fijo conocido
    (field_type=None) — nunca se le inventa un tipo, porque las plantillas de antes de este esquema solo
    señalaban campos fijos, nunca definían uno propio."""
    if not isinstance(entry, dict):
        return None
    label = (entry.get('label') or '').strip()
    kind = entry.get('kind')
    width = entry.get('width') if entry.get('width') in ('full', 'half') else 'full'
    # col_span (1-12, Fase 2: diseñador visual): aditivo a `width` — ver core.node_col_span. Un valor fuera de
    # rango o ausente se descarta acá (None), y node_col_span lo deriva de `width` al leerlo.
    col_span = entry.get('col_span')
    col_span = col_span if isinstance(col_span, int) and 1 <= col_span <= 12 else None
    if kind not in ('field', 'group'):
        field_key = (entry.get('field') or '').strip()
        if not field_key and not label:
            return None
        return {'id': entry.get('id') or uid(), 'kind': 'field', 'label': label or field_key,
               'field_key': field_key or _slugify_field_key(label), 'field_type': None, 'width': width, 'col_span': col_span,
               'options': None}
    node_id = entry.get('id') or uid()
    if kind == 'group':
        children = [n for n in (_clean_template_node(c, known) for c in (entry.get('children') or [])) if n]
        if not label and not children:
            return None
        icon = (entry.get('icon') or '').strip() or None
        return {'id': node_id, 'kind': 'group', 'label': label or 'Sección', 'width': width, 'col_span': col_span,
               'icon': icon, 'as_tab': bool(entry.get('as_tab')), 'children': children}
    # kind == 'field'
    field_key = (entry.get('field_key') or entry.get('field') or '').strip()
    if not field_key and not label:
        return None
    field_key = field_key or _slugify_field_key(label)
    field_type = entry.get('field_type')
    # field_type=None SIEMPRE se acepta sin validar field_key contra `known` — es la misma confianza que ya le
    # da la rama de arriba a un nodo plano viejo (sin 'kind'): el resolvedor de siempre (_resolve_field/
    # _resolve_test_case_field) ya tolera cualquier nombre, devolviendo None en silencio si no lo reconoce, así
    # que no hace falta (ni conviene) que el validador sea más estricto que el resolvedor. Esto también es lo
    # que mantiene idempotente volver a limpiar un nodo YA limpio (promote_template/adopt_template/re-seed) —
    # si se exigiera que field_key esté en `known`, un campo fijo legítimo pero fuera de la lista (algo que la
    # plantilla original ya traía antes de este esquema) se rompería recién en la SEGUNDA pasada, no en la
    # primera. Solo cuando se declara un field_type CUSTOM de verdad hace falta la colisión: ahí sí define un
    # campo nuevo, y ese nuevo campo no puede pisar la clave de uno fijo.
    if field_type is not None:
        if field_type not in CUSTOM_FIELD_TYPES:
            raise ValueError(f'El campo «{field_key}» declara un field_type inválido — debe ser uno de: {", ".join(CUSTOM_FIELD_TYPES)}')
        if field_key in known:
            raise ValueError(f'«{field_key}» ya es un campo fijo — no puede declarar un tipo propio (field_type)')
    # 'options' (lista fija de opciones): solo tiene sentido para field_type en CUSTOM_FIELD_TYPES_WITH_OPTIONS
    # (hoy, 'radio') -- siempre presente en el nodo devuelto (None para cualquier otro tipo) para no obligar a
    # cada caller a distinguir "no es radio" de "radio sin opciones todavía". Nunca descarta el nodo completo
    # por quedar vacía (misma filosofía "nunca revienta" del resto de esta función).
    options = None
    if field_type in CUSTOM_FIELD_TYPES_WITH_OPTIONS:
        seen, options = set(), []
        for opt in (entry.get('options') or []):
            opt = str(opt).strip() if isinstance(opt, (str, int, float)) else ''
            if opt and opt not in seen:
                seen.add(opt)
                options.append(opt)
    return {'id': node_id, 'kind': 'field', 'label': label or field_key, 'field_key': field_key, 'field_type': field_type,
           'width': width, 'col_span': col_span, 'options': options}


def _clean_template_body(body, applies_to='report'):
    known = KNOWN_FIELDS_BY_APPLIES_TO.get(applies_to, ())
    return [n for n in (_clean_template_node(entry, known) for entry in (body or [])) if n]


def normalize_template_body(body, applies_to='report'):
    """Versión pública de _clean_template_body — para un caller que lee el `body` de un registro DIRECTO de
    almacenamiento (no a través de create/update_spec_template) y necesita garantizar la forma de árbol nueva,
    aunque ese registro en particular nunca se haya vuelto a guardar desde antes de este esquema (p. ej. el
    editor de plantillas, al cargar una plantilla existente para mostrarla)."""
    return _clean_template_body(body, applies_to)


def iter_template_fields(body):
    """Recorre el árbol de una plantilla y devuelve, en orden, cada nodo 'field' (nunca los 'group', pero SÍ
    entra a sus `children`) — para quien solo necesita "qué field_keys toca esta plantilla", sin la jerarquía."""
    for node in (body or []):
        if not isinstance(node, dict):
            continue
        if node.get('kind') == 'group':
            yield from iter_template_fields(node.get('children') or [])
        elif node.get('kind') == 'field':
            yield node
        elif 'field' in node:   # plantilla vieja, todavía sin pasar por _clean_template_body
            yield {'id': node.get('id'), 'kind': 'field', 'label': node.get('label'),
                  'field_key': node.get('field'), 'field_type': None, 'width': 'full'}


def template_field_keys(body):
    return {n['field_key'] for n in iter_template_fields(body) if n.get('field_key')}


def custom_field_type_catalog(body):
    """field_key -> field_type de cada campo propio (field_type declarado) de UNA Plantilla de ENTRADA (su
    propio `body`) -- la metadata que define qué campos propios existen para esa categoría (HU, TC, etc.) y
    de qué tipo es cada uno. Sin field_type (plantilla vieja, o un 'field' de los fijos) no cuenta, no es un
    campo propio. No confundir con `custom_field_catalog(project_id, applies_to)` (de más abajo): ese junta
    campos propios de TODAS las plantillas visibles de un proyecto, para sugerir reusar un field_key al editar
    una plantilla de SALIDA -- este es el catálogo de UNA sola plantilla, para comparar antes/después al
    editarla (ver _field_impact) o para resolver el tipo real de un campo en tiempo de render (ver
    report_designer.py)."""
    return {n['field_key']: n['field_type'] for n in iter_template_fields(body) if n.get('field_key') and n.get('field_type')}


def _records_using_input_template(template_id):
    """Historias de usuario y Casos de prueba que tienen ESTA Plantilla de entrada asignada -- las dos únicas
    tablas con `custom_fields` hoy."""
    for table in ('user_stories', 'test_case_specs'):
        for item in (list_stories() if table == 'user_stories' else list_items(table)):
            if item.get('input_template_id') == template_id:
                yield table, item


def _field_impact(template_id, old_body, new_body):
    """Compara el catálogo de campos propios de una Plantilla de ENTRADA antes/después de editarla -- campos
    ELIMINADOS (field_key que ya no está) o REESCRITOS (mismo field_key, field_type distinto; renombrar el
    field_key en sí cuenta como eliminar uno + campo nuevo, dos entradas separadas, no una) -- y para cada
    uno, qué registros YA GUARDADOS (que usan esta plantilla) tienen un valor real ahí. Nunca toca esos
    registros: la decisión del usuario fue dejarlos tal cual para siempre, esto solo informa. None si no hay
    ningún campo eliminado/reescrito con datos reales afectados (no hace falta un aviso vacío)."""
    old_catalog = custom_field_type_catalog(old_body)
    new_catalog = custom_field_type_catalog(new_body)
    records = list(_records_using_input_template(template_id))

    def _affected(field_key):
        affected = []
        for table, item in records:
            value = (item.get('custom_fields') or {}).get(field_key)
            if value not in (None, '', [], {}):
                affected.append({'table': table, 'id': item['id'], 'title': item.get('title', '')})
        return affected

    removed = []
    for field_key, field_type in old_catalog.items():
        if field_key in new_catalog:
            continue
        affected = _affected(field_key)
        if affected:
            removed.append({'field_key': field_key, 'field_type': field_type, 'affected': affected})
    retyped = []
    for field_key, old_type in old_catalog.items():
        new_type = new_catalog.get(field_key)
        if new_type is None or new_type == old_type:
            continue
        affected = _affected(field_key)
        if affected:
            retyped.append({'field_key': field_key, 'old_type': old_type, 'new_type': new_type, 'affected': affected})
    if not removed and not retyped:
        return None
    return {'id': uid(), 'at': now(), 'removed': removed, 'retyped': retyped}


def _story_schema_templates(project_id):
    """Story input templates (E5.2): the requirement schemas the project sees, in the v1 template shape."""
    from feid_quality.modules.representation import api as representation
    from feid_quality.shared_kernel.artifacts import ArtifactType
    from . import v2_templates
    with _v2().reading() as connection:
        found = representation.list_schemas(connection, project_id, ArtifactType.REQUIREMENT)
    return [v2_templates.template_from_schema(s) for s in found if s.status.value != 'ARCHIVED']


def _with_story_schema_keys(template):
    """A test case template names, in `linked_story_fields`, the story templates whose fields it echoes; since E5.2
    stories record their schema key, so a v1 template id there is translated with the migration map."""
    linked = (template or {}).get('linked_story_fields')
    if not linked:
        return template
    mapping = ((_v2().ledger().get('schemas') or {}).get('template_map') or {})
    return dict(template, linked_story_fields={mapping.get(k, k): v for k, v in linked.items()})


def _is_schema_key(template_id):
    """Schema keys are snake_case; v1 template ids are UUIDs (always with dashes)."""
    return bool(template_id) and '-' not in template_id


def visible_templates(kind, applies_to, project_id):
    """Plantillas que un selector (de entrada o de salida) debe ofrecer para ESTE proyecto: las propias del
    proyecto, más las globales que todavía no adoptó (ver adopt_template) — create_project() adopta de entrada
    cada plantilla global `is_builtin`, así que sin este filtro cada una aparecería DOS veces (la global y la
    copia propia recién clonada, con el mismo nombre) apenas se crea un proyecto."""
    if kind == 'input' and applies_to == 'user_story':
        return _story_schema_templates(project_id)
    all_templates = [t for t in list_items('spec_templates') if t.get('kind') == kind and t.get('applies_to') == applies_to]
    adopted_from = {t['cloned_from'] for t in all_templates if t.get('project_id') == project_id and t.get('cloned_from')}
    return [_with_story_schema_keys(t) for t in all_templates
            if t.get('project_id') == project_id or (t.get('project_id') is None and t['id'] not in adopted_from)]


def _domain_input_templates(applies_to, project_id):
    """Plantillas de ENTRADA autoradas en el Diseñador (Secciones y campos, ver app/pages/report_designer.py)
    -- `Template.list_attributes` del dominio nuevo, sobre una fila `report_layouts`. Se devuelven con el
    MISMO shape legacy que una fila `spec_templates` ({'id','name','kind','applies_to','body',
    'linked_story_fields',...}), vía domain_bootstrap.legacy_nodes_from_attributes (adaptador sin pérdida) --
    así template_field_keys/iter_template_fields/template_top_level_groups/render_template_tree no necesitan
    saber de dónde vino cada plantilla."""
    from . import domain_bootstrap as db_bootstrap
    from .domain import TemplateType
    from .infrastructure import SqliteTemplateRepository
    category_code = db_bootstrap.LEGACY_APPLIES_TO_TO_CATEGORY.get(applies_to)
    if not category_code or applies_to == 'user_story':   # story input templates are schemas now (E5.2)
        return []
    db_bootstrap.sync_legacy_templates()
    category_repo = db_bootstrap.ensure_builtin_categories()
    template_repo = SqliteTemplateRepository(category_repo)
    candidates = [t for t in template_repo.list()
                 if t.type in (TemplateType.INPUT, TemplateType.MIXED) and t.category.code == category_code
                 and t.entity_type.startswith('report_layouts:') and t.list_attributes]
    adopted_from = {t.cloned_from for t in candidates if t.project_id == project_id and t.cloned_from}
    visible = [t for t in candidates if t.project_id == project_id or (t.project_id is None and t.id not in adopted_from)]
    result = []
    for t in visible:
        _, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
        linked_story_fields = {ext.template_id: [a.field_key for a in ext.attributes] for ext in t.list_external_attributes}
        result.append({'id': legacy_id, 'name': t.name, 'kind': 'input', 'applies_to': applies_to,
                       'body': db_bootstrap.legacy_nodes_from_attributes(t.list_attributes),
                       'linked_story_fields': linked_story_fields,
                       'project_id': t.project_id, 'is_builtin': t.is_builtin, 'cloned_from': t.cloned_from})
    return result


def visible_input_templates(applies_to, project_id):
    """Plantillas de ENTRADA visibles para Historias/Casos de prueba: unión de las clásicas (spec_templates,
    kind='input' -- su editor dedicado ya no existe, quedan como dato de solo lectura) y las nuevas
    (Diseñador, ver _domain_input_templates). Mismo shape legacy en ambas, así el resto de user_stories.py/
    test_case_specs.py/common.render_template_tree no distingue el origen."""
    return visible_templates('input', applies_to, project_id) + _domain_input_templates(applies_to, project_id)


def get_input_template(template_id):
    """Una Plantilla de ENTRADA por id, sea cual sea su origen -- usar donde antes se hacía
    `get('spec_templates', id)` para resolver la Plantilla de entrada de una Historia/Caso de prueba ya
    guardado (`input_template_id`, que puede apuntar a cualquiera de los dos orígenes)."""
    if not template_id:
        return None
    if _is_schema_key(template_id):   # a story input template is a schema since E5.2: its id is the schema key
        from feid_quality.modules.representation import api as representation
        from . import v2_templates
        with _v2().reading() as connection:
            found = representation.list_schemas(connection, None) + [
                s for p in list_projects() for s in representation.list_schemas(connection, p['id']) if s.project_id]
        match = next((s for s in found if s.key == template_id), None)
        return v2_templates.template_from_schema(match) if match else None
    classic = get('spec_templates', template_id)
    if classic is not None:
        return _with_story_schema_keys(classic)
    from . import domain_bootstrap as db_bootstrap
    from .infrastructure import SqliteTemplateRepository
    template_repo = SqliteTemplateRepository(db_bootstrap.ensure_builtin_categories())
    t = template_repo.get(f"report_layouts:{template_id}")
    if t is None:
        return None
    applies_to = db_bootstrap.CATEGORY_CODE_TO_APPLIES_TO.get(t.category.code)
    linked_story_fields = {ext.template_id: [a.field_key for a in ext.attributes] for ext in t.list_external_attributes}
    return {'id': template_id, 'name': t.name, 'kind': 'input', 'applies_to': applies_to,
           'body': db_bootstrap.legacy_nodes_from_attributes(t.list_attributes), 'linked_story_fields': linked_story_fields}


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


def node_col_span(node):
    """`col_span` (1-12, estilo Bootstrap) de un nodo — Fase 2 (diseñador visual), aditivo a `width`/
    `pair_rows` (que no se tocan, siguen gobernando la vista en vivo existente). Si el nodo no declara
    `col_span`, se deriva de `width` para que una plantilla vieja no cambie de forma: 'half' -> 6, cualquier
    otra cosa (incluido 'full' o ausente) -> 12."""
    return node.get('col_span') or _WIDTH_TO_COL_SPAN.get(node.get('width', 'full'), 12)


def pack_grid_rows(nodes, columns=12):
    """Empaqueta nodos HERMANOS en filas de una grilla de `columns` columnas, acumulando `node_col_span` hasta
    llenarla (no solo pares de a 2, como `pair_rows`) — motor de la grilla real del documento EXPORTADO
    (report_tree.py) y del lienzo visual (pages/spec_templates.py). Un nodo cuyo span no entra en lo que
    queda de la fila actual empieza una fila nueva; uno que por sí solo ya ocupa toda la grilla siempre va
    solo en su fila."""
    rows, row, used = [], [], 0
    for node in nodes:
        span = min(node_col_span(node), columns)
        if row and used + span > columns:
            rows.append(row)
            row, used = [], 0
        row.append(node)
        used += span
    if row:
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- report_layouts (Reportería,
# diseñador visual tipo Dreamweaver/Webflow — pieza NUEVA y separada de spec_templates/`body`, que no se toca):
# un árbol de CONTENEDORES (fila/columna, estilo CSS flex — nunca x/y de píxeles, ver docs/plan de la sesión)
# dentro de tres regiones fijas Encabezado/Cuerpo/Pie. Cada diseño es propio de un proyecto (sin biblioteca
# global todavía). Fase 1: 'container'/'line'/'table' (literal). Fase 2: 'text'/'image' (fijos) y 'list'/
# 'checklist' (adelantados desde fase 3 al revisar plantillas de referencia reales -- ver el plan de la
# sesión). Fase 3: 'field' (dinámico: catálogo fijo de core.KNOWN_FIELDS_BY_APPLIES_TO + los campos propios
# de las Plantillas de entrada asociadas al diseño, `input_template_ids`) y `table` en modo 'field' (vinculada
# a un campo propio tipo tabla de una de esas plantillas). Fase 4: 'repeat' -- clona sus `children` una vez por
# fila real de un campo propio tipo Tabla, para darle a cada fila más libertad visual que una celda de tabla
# (un 'field' hijo con source='row' saca su valor de esa fila en vez de resolverse contra todo el registro).
# Fase 5: 'related' -- clona sus `children` una vez por cada Caso de prueba REAL asociado a la Historia de
# usuario del registro (reusa story_coverage, el mismo resolvedor de la Matriz de pruebas); un 'field' hijo
# con source='related' saca un dato de ESE Caso de prueba (o de su última corrida real) en vez del registro.
LAYOUT_NODE_KINDS = ('container', 'line', 'table', 'text', 'image', 'list', 'checklist', 'field', 'repeat', 'related')
LAYOUT_CONTAINER_DIRECTIONS = ('row', 'column')
LAYOUT_REGIONS = ('header', 'body', 'footer')


def _clean_layout_node(entry):
    """Normaliza UN nodo del árbol de un diseño — recursivo para 'container'. Devuelve None si no es un nodo
    reconocido. `col_span` (1-12, mismo significado que core.node_col_span) solo tiene efecto real cuando el
    nodo es hijo directo de un contenedor 'row' — se guarda igual en cualquier nodo, por si cambia de padre."""
    if not isinstance(entry, dict) or entry.get('kind') not in LAYOUT_NODE_KINDS:
        return None
    node_id = entry.get('id') or uid()
    col_span = entry.get('col_span')
    col_span = col_span if isinstance(col_span, int) and 1 <= col_span <= 12 else 12
    if entry['kind'] == 'container':
        direction = entry.get('direction') if entry.get('direction') in LAYOUT_CONTAINER_DIRECTIONS else 'column'
        children = [n for n in (_clean_layout_node(c) for c in (entry.get('children') or [])) if n]
        gap = entry.get('gap')
        gap = gap if isinstance(gap, int) and 0 <= gap <= 64 else 16
        background = (entry.get('background') or '').strip() or None
        return {'id': node_id, 'kind': 'container', 'col_span': col_span, 'direction': direction, 'gap': gap,
               'background': background, 'border': bool(entry.get('border')), 'children': children}
    if entry['kind'] == 'line':
        orientation = entry.get('orientation') if entry.get('orientation') in ('horizontal', 'vertical') else 'horizontal'
        thickness = entry.get('thickness')
        thickness = thickness if isinstance(thickness, int) and 1 <= thickness <= 20 else 1
        color = (entry.get('color') or '').strip() or '#d1d5db'
        return {'id': node_id, 'kind': 'line', 'col_span': col_span, 'orientation': orientation, 'thickness': thickness, 'color': color}
    if entry['kind'] == 'table':
        if entry.get('mode') == 'field':
            field_key = (entry.get('field_key') or '').strip()
            element_data = _clean_table_example(entry.get('element_data'))
            if not field_key and element_data is None:
                return None
            return {'id': node_id, 'kind': 'table', 'col_span': col_span, 'mode': 'field', 'field_key': field_key,
                   'label': str(entry.get('label') or field_key or 'Tabla'), 'element_data': element_data}
        if entry.get('mode') == 'listing':
            # Listado: una fila por cada registro REAL del proyecto (Historia de usuario/Caso de prueba) --
            # a diferencia de 'field' (una tabla de UN registro), acá cada columna es un campo (fijo o propio
            # de la Plantilla de entrada asociada) resuelto por registro al momento de renderizar, no al
            # guardar el diseño -- ver report_designer._listing_table_block.
            columns = []
            for col in (entry.get('columns') or []):
                if not isinstance(col, dict):
                    continue
                field_key = (col.get('field_key') or '').strip()
                if not field_key:
                    continue
                source = col.get('source') if col.get('source') in ('fixed', 'template', 'manual') else 'fixed'
                cleaned = {'field_key': field_key, 'source': source, 'label': str(col.get('label') or field_key)}
                if source == 'manual':
                    field_type = col.get('field_type') if col.get('field_type') in CUSTOM_FIELD_TYPES and col.get('field_type') != 'list' else 'text'
                    cleaned['field_type'] = field_type
                    cleaned['example'] = _clean_manual_example(col.get('example'), field_type)
                columns.append(cleaned)
            if not columns:
                return None
            return {'id': node_id, 'kind': 'table', 'col_span': col_span, 'mode': 'listing', 'columns': columns,
                   'element_data': _clean_table_example(entry.get('element_data'))}
        headers = [str(h) for h in (entry.get('headers') or []) if isinstance(h, (str, int, float))] or ['Columna 1', 'Columna 2']
        rows = [[str(c) for c in r] for r in (entry.get('rows') or []) if isinstance(r, list)]
        return {'id': node_id, 'kind': 'table', 'col_span': col_span, 'mode': 'literal', 'headers': headers, 'rows': rows}
    if entry['kind'] == 'text':
        level = entry.get('level')
        level = level if isinstance(level, int) and 1 <= level <= 4 else 2
        return {'id': node_id, 'kind': 'text', 'col_span': col_span, 'value': str(entry.get('value') or ''),
               'heading': bool(entry.get('heading')), 'level': level}
    if entry['kind'] == 'image':
        file_ref = entry.get('file')
        file_ref = file_ref if isinstance(file_ref, dict) and file_ref.get('id') and file_ref.get('filename') else None
        return {'id': node_id, 'kind': 'image', 'col_span': col_span, 'file': file_ref, 'label': str(entry.get('label') or 'Imagen')}
    if entry['kind'] == 'list':
        items = [str(i) for i in (entry.get('items') or []) if isinstance(i, (str, int, float)) and str(i).strip()]
        return {'id': node_id, 'kind': 'list', 'col_span': col_span, 'items': items, 'ordered': bool(entry.get('ordered'))}
    if entry['kind'] == 'checklist':
        # cada item {'label', 'checked'} -- una grilla de opciones fijas (ver plantillas de referencia:
        # "Calibration / Equipment malfunction / ..."), no un campo que dependa de un registro.
        items = []
        for item in (entry.get('items') or []):
            if isinstance(item, dict) and str(item.get('label') or '').strip():
                items.append({'label': str(item['label']), 'checked': bool(item.get('checked'))})
        return {'id': node_id, 'kind': 'checklist', 'col_span': col_span, 'items': items}
    if entry['kind'] == 'repeat':
        # Bloque que vive DENTRO de un 'repeat': sus 'field' hijos con source='row' no se resuelven contra el
        # registro completo sino contra la fila actual (ver report_designer.layout_to_blocks/_node_to_block).
        # `field_key` ya NO es obligatorio: `element_data` ("filas de ejemplo") permite adelantar el diseño
        # sin una Plantilla de entrada asociada todavía -- se descarta solo si no queda nada útil (ni
        # field_key, ni ejemplo, ni hijos).
        field_key = (entry.get('field_key') or '').strip()
        element_data = _clean_table_example(entry.get('element_data'))
        children = [n for n in (_clean_layout_node(c) for c in (entry.get('children') or [])) if n]
        if not field_key and element_data is None and not children:
            return None
        return {'id': node_id, 'kind': 'repeat', 'col_span': col_span, 'field_key': field_key,
               'element_data': element_data, 'children': children}
    if entry['kind'] == 'related':
        # Bloque que vive DENTRO de un 'related': sus 'field' hijos con source='related' no se resuelven
        # contra el registro (la Historia de usuario) sino contra el Caso de prueba que ese 'related' está
        # clonando en este momento (ver report_designer.layout_to_blocks/_node_to_block). A diferencia de
        # 'repeat', no necesita ningún field_key propio -- la relación (HU → sus Casos de prueba) es siempre
        # la misma, no una elección del usuario. `element_data` ("Casos de ejemplo") simula filas reales.
        children = [n for n in (_clean_layout_node(c) for c in (entry.get('children') or [])) if n]
        return {'id': node_id, 'kind': 'related', 'col_span': col_span,
               'element_data': _clean_table_example(entry.get('element_data')), 'children': children}
    # 'field': dinámico -- 'source'='fixed' referencia core.KNOWN_FIELDS_BY_APPLIES_TO[layout.applies_to];
    # 'source'='template' referencia un campo propio (field_type declarado) de alguna de las Plantillas de
    # entrada asociadas al diseño (`report_layouts.input_template_ids`); 'source'='row' solo tiene sentido como hijo de
    # un 'repeat' -- saca su valor de una columna (por posición, `column_index`) de la fila que ese 'repeat'
    # está clonando en este momento, ver report_designer.py; 'source'='related' solo tiene sentido como hijo
    # de un 'related' -- saca un dato (o la última corrida real) del Caso de prueba que ese 'related' está
    # clonando. Sin field_key (o sin column_index válido en modo 'row') el nodo no sirve de nada todavía (el
    # usuario lo soltó pero no eligió qué mostrar) -- se descarta, mismo criterio que un 'table' en modo
    # 'field' sin field_key.
    source = entry.get('source') if entry.get('source') in ('fixed', 'template', 'row', 'related', 'manual') else 'fixed'
    # `field_type`/`element_data` ("valor de ejemplo") ya NO son exclusivos de `source == 'manual'` (Fase 8):
    # cualquier 'field', sea cual sea su origen, puede tener uno -- útil para previsualizar sin conexión real
    # todavía. Se limpian igual en todas las ramas de abajo, reusando `_clean_manual_example` (pese al
    # nombre, ya no es solo para 'manual' -- valida CUALQUIER valor de ejemplo contra su field_type).
    field_type = entry.get('field_type') if entry.get('field_type') in CUSTOM_FIELD_TYPES and entry.get('field_type') != 'list' else 'text'
    element_data = _clean_manual_example(entry.get('element_data'), field_type)
    if source == 'row':
        column_index = entry.get('column_index')
        if not isinstance(column_index, int) or column_index < 0:
            return None
        return {'id': node_id, 'kind': 'field', 'col_span': col_span, 'source': 'row', 'column_index': column_index,
               'field_type': field_type, 'element_data': element_data,
               'label': str(entry.get('label') or f'Columna {column_index + 1}')}
    if source == 'manual':
        # Campo "manual" (Fase 6, incremento 2): field_key libre, tipeado a mano -- no referencia ningún
        # field_key real de ninguna Plantilla. Útil para adelantar el diseño de un reporte ANTES de que la
        # Plantilla de entrada exista/esté asociada. Si más adelante una Plantilla real declara este mismo
        # field_key con un valor compatible, el dato real gana solo sobre `element_data` (ver
        # domain_render._field_block) -- acá solo se limpia la forma, sin saber nada de eso.
        field_key = (entry.get('field_key') or '').strip()
        if not field_key:
            return None
        return {'id': node_id, 'kind': 'field', 'col_span': col_span, 'source': 'manual', 'field_key': field_key,
               'field_type': field_type, 'label': str(entry.get('label') or field_key), 'element_data': element_data}
    field_key = (entry.get('field_key') or '').strip()
    if not field_key:
        return None
    return {'id': node_id, 'kind': 'field', 'col_span': col_span, 'source': source, 'field_key': field_key,
           'field_type': field_type, 'element_data': element_data, 'label': str(entry.get('label') or field_key)}


def _clean_manual_example(value, field_type):
    """Valor de ejemplo de un 'field' (cualquier origen desde Fase 8, no solo 'manual' -- el nombre quedó del
    incremento anterior) -- misma forma que un valor REAL de ese field_type, validada con el mismo criterio
    que report_tree.validate_custom_value usa para datos reales, para no mantener dos nociones paralelas de
    "forma válida" de un field_type."""
    from . import report_tree  # import perezoso: report_tree importa core a nivel de módulo, evita el ciclo
    return report_tree.validate_custom_value(value, field_type)


def _clean_table_example(value):
    """`element_data` ("filas de ejemplo") de un REPEAT/RELATED/TABLE (modo field/listing) -- siempre
    `{'headers': [str, ...], 'rows': [[str, ...], ...]}`, la misma forma que ya guarda `custom_table_editor`
    (`app/pages/common.py`). `None` si no queda ni un encabezado (una tabla de ejemplo sin encabezados no
    sirve de nada, aunque tenga filas)."""
    if not isinstance(value, dict):
        return None
    headers = [str(h) for h in (value.get('headers') or []) if isinstance(h, (str, int, float))]
    if not headers:
        return None
    rows = [[str(c) for c in r] for r in (value.get('rows') or []) if isinstance(r, list)]
    return {'headers': headers, 'rows': rows}


def _clean_layout_region(children):
    return [n for n in (_clean_layout_node(c) for c in (children or [])) if n]


def _clean_layout_input_template_ids(input_template_ids, applies_to, project_id):
    """Las Plantillas de ENTRADA (spec_templates, kind='input') asociadas al diseño -- amplían el catálogo de
    'field' con sus campos propios (ver _clean_layout_node). Se admite más de una (el usuario puede combinar
    campos de varias Plantillas de entrada en un mismo diseño); se descarta cada id que ya no exista, sea de
    otro `applies_to`, o no sea visible para este proyecto -- nunca deja un puntero colgado -- y se deduplica
    preservando el orden elegido (ese orden decide quién gana un `field_key` repetido entre dos Plantillas,
    ver report_designer._field_catalog)."""
    visible_ids = {t['id'] for t in visible_templates('input', applies_to, project_id)}
    cleaned = []
    for input_template_id in (input_template_ids or []):
        if not input_template_id or input_template_id in cleaned or input_template_id not in visible_ids:
            continue
        template = get('spec_templates', input_template_id)
        if template is None or template.get('kind') != 'input' or template.get('applies_to') != applies_to:
            continue
        cleaned.append(input_template_id)
    return cleaned


def create_report_layout(name, applies_to, project_id, header=None, body=None, footer=None, description='', input_template_ids=None, kind='output'):
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre del diseño es obligatorio')
    if applies_to not in REPORT_LAYOUT_APPLIES_TO:
        raise ValueError('«Aplica a» inválido')
    if project_id is None:
        raise ValueError('Un diseño visual es siempre propio de un proyecto')
    # `kind` ('input'/'output'/'mixed', mismo eje que spec_templates.TEMPLATE_KINDS -- ver docs/design/
    # plantillas-dominio.md, fusión Plantillas/Diseñador): hoy es solo una etiqueta, nada en ElementKind
    # distingue todavía un árbol de captura de uno de reporte -- se guarda desde ya para que
    # domain_bootstrap.sync_legacy_templates() derive el Template.type real en vez de asumir OUTPUT siempre.
    if kind not in REPORT_LAYOUT_KINDS:
        raise ValueError('Tipo de diseño inválido')
    item = {'name': name, 'description': (description or '').strip(), 'applies_to': applies_to, 'project_id': project_id,
           'kind': kind, 'input_template_ids': _clean_layout_input_template_ids(input_template_ids, applies_to, project_id),
           'header': _clean_layout_region(header), 'body': _clean_layout_region(body), 'footer': _clean_layout_region(footer)}
    return save('report_layouts', item)


def update_report_layout(layout_id, name, applies_to, header=None, body=None, footer=None, description='', input_template_ids=None, kind='output'):
    layout = get('report_layouts', layout_id)
    if layout is None:
        raise ValueError('Diseño inexistente')
    name = (name or '').strip()
    if not name:
        raise ValueError('El nombre del diseño es obligatorio')
    if applies_to not in REPORT_LAYOUT_APPLIES_TO:
        raise ValueError('«Aplica a» inválido')
    if kind not in REPORT_LAYOUT_KINDS:
        raise ValueError('Tipo de diseño inválido')
    layout.update({'name': name, 'description': (description or '').strip(), 'applies_to': applies_to, 'kind': kind,
                   'input_template_ids': _clean_layout_input_template_ids(input_template_ids, applies_to, layout['project_id']),
                   'header': _clean_layout_region(header), 'body': _clean_layout_region(body), 'footer': _clean_layout_region(footer)})
    return save('report_layouts', layout)


def designer_story_schema_key(layout_id):
    """The schema a Designer input template for stories became (E5.2): recorded on the layout once it is saved
    through the catalog, or found in the one-time migration record."""
    layout = get('report_layouts', layout_id) or {}
    if layout.get('schema_key'):
        return layout['schema_key']
    return ((_v2().ledger().get('schemas') or {}).get('template_map') or {}).get(layout_id)


def designer_story_schema_nodes(layout_id):
    """The fields tree («Secciones y campos») of a Designer story input template, read from its schema."""
    key = designer_story_schema_key(layout_id)
    layout = get('report_layouts', layout_id) or {}
    if not key:
        return None
    from feid_quality.modules.representation import api as representation
    from . import v2_templates
    with _v2().reading() as connection:
        try:
            schema = representation.get_schema(connection, layout.get('project_id'), key)
        except Exception:
            return None
    return v2_templates.nodes_from_layout(schema.capture_layout)


def save_designer_story_schema(layout_id, name, description, nodes):
    """Saves the fields tree of a Designer story input template into its schema (created on the first save):
    in place while no story uses its current version, as a new version otherwise. Returns the capability's
    answer for an update (with what the edit removed or retyped), or None for a creation."""
    from . import v2_templates
    layout = get('report_layouts', layout_id)
    nodes = normalize_template_body(nodes, 'user_story')
    payload = {'name': name, 'description': description or '', 'fields': v2_templates.fields_from_nodes(nodes),
               'capture_layout': v2_templates.layout_from_nodes(nodes)}
    key = designer_story_schema_key(layout_id)
    if key:
        return _v2().invoke('representation.schemas.update', dict(payload, key=key), project_id=layout['project_id'])
    created = _v2().invoke('representation.schemas.create', dict(payload, artifact_type='REQUIREMENT'),
                           project_id=layout['project_id'])
    layout['schema_key'] = created['key']
    save('report_layouts', layout)
    return None


def delete_report_layout(layout_id):
    layout = get('report_layouts', layout_id)
    if layout is None:
        raise ValueError('Diseño inexistente')
    delete('report_layouts', layout_id)


def custom_field_catalog(project_id, applies_to=None):
    """Campos CUSTOM (field_type declarado) ya definidos por las plantillas de ENTRADA visibles en este
    proyecto (globales + propias) — para que el editor de una plantilla de SALIDA pueda sugerir reusar uno en
    vez de que quien la edita tenga que escribir a mano un field_key y confiar en que coincida. No deduplica:
    si dos plantillas definen el mismo field_key con tipos distintos, se listan las dos, cada una con el
    nombre de su plantilla de origen, para que la elección sea informada en vez de que una pise a la otra."""
    entries = []
    for tpl in list_items('spec_templates'):
        if tpl.get('kind') != 'input' or (tpl.get('project_id') is not None and tpl.get('project_id') != project_id):
            continue
        if applies_to and tpl.get('applies_to') != applies_to:
            continue
        for node in iter_template_fields(tpl.get('body')):
            if node.get('field_type'):
                entries.append({'field_key': node['field_key'], 'field_type': node['field_type'], 'label': node.get('label') or node['field_key'],
                                'applies_to': tpl.get('applies_to'), 'template_name': tpl.get('name', '')})
    return entries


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


def promote_template(template_id):
    """Copia una plantilla propia de un proyecto a la biblioteca global, para que otros proyectos la adopten."""
    template = get('spec_templates', template_id)
    if template is None:
        raise ValueError('Plantilla inexistente')
    if template.get('project_id') is None:
        raise ValueError('Esta plantilla ya es global')
    return save('spec_templates', {'name': template['name'], 'description': template.get('description', ''), 'kind': template['kind'],
                                   'applies_to': template['applies_to'], 'body': _clean_template_body(template.get('body'), template['applies_to']),
                                   'is_builtin': False, 'project_id': None, 'promoted_from': template_id})


def adopt_template(template_id, project_id):
    """Clona una plantilla global a un proyecto, para personalizarla ahí sin tocar el original."""
    template = get('spec_templates', template_id)
    if template is None:
        raise ValueError('Plantilla inexistente')
    if template.get('project_id') is not None:
        raise ValueError('Solo se pueden adoptar plantillas globales')
    if project_id is None:
        raise ValueError('Proyecto inexistente')
    return save('spec_templates', {'name': template['name'], 'description': template.get('description', ''), 'kind': template['kind'],
                                   'applies_to': template['applies_to'], 'body': _clean_template_body(template.get('body'), template['applies_to']),
                                   'is_builtin': False, 'project_id': project_id, 'cloned_from': template_id})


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

VAR_RE = re.compile(r'\{\{\s*([\w.:-]+)\s*\}\}')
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
    """Replaces {{name}} and {{secret:NAME}}; unknown names are left untouched."""
    def replace(match):
        name = match.group(1)
        if name.startswith('secret:'):
            secret = secret_get(name[7:])
            if secret is None:
                return match.group(0)
            if secrets_used is not None:
                secrets_used.add(secret)
            return secret
        return str(variables[name]) if name in variables else match.group(0)

    if isinstance(value, str):
        return VAR_RE.sub(replace, value)
    if isinstance(value, list):
        return [substitute(x, variables, secrets_used) for x in value]
    if isinstance(value, dict):
        return {k: substitute(v, variables, secrets_used) for k, v in value.items()}
    return value


def find_unresolved(*values):
    """Names of {{variables}} still present after substitution."""
    found = set()

    def walk(value):
        if isinstance(value, str):
            found.update(m.group(1) for m in VAR_RE.finditer(value))
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
    for value in values:
        walk(value)
    return sorted(found)


def scrub(value, secrets):
    """Removes known secret values from any nested structure before persisting."""
    secrets = [s for s in secrets if s and len(s) >= 4]
    if not secrets:
        return value
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, '[REDACTED]')
        return value
    if isinstance(value, list):
        return [scrub(x, secrets) for x in value]
    if isinstance(value, dict):
        return {k: scrub(v, secrets) for k, v in value.items()}
    return value


def redact_headers(headers):
    return {k: ('[REDACTED]' if k.lower() in SENSITIVE_HEADERS else v) for k, v in headers.items()}


# --------------------------------------------------------------------------- JSON paths

class PathError(KeyError):
    pass


_TOKEN = re.compile(r"\[(\d+|\*)\]|\['([^']*)'\]|\[\"([^\"]*)\"\]|\.?([^.\[\]]+)")


def extract_path(data, path):
    """JSONPath subset: $.a.b[0]['k'][*] and legacy a.b.0. Raises PathError if missing."""
    path = (path or '').strip()
    if path.startswith('$'):
        path = path[1:]
    current = [data]
    wildcard = False
    for match in _TOKEN.finditer(path):
        index, single, double, name = match.groups()
        next_values = []
        for node in current:
            if index == '*':
                if not isinstance(node, list):
                    raise PathError(path)
                next_values.extend(node)
                wildcard = True
            elif index is not None or (name is not None and name.isdigit() and isinstance(node, list)):
                position = int(index if index is not None else name)
                if not isinstance(node, list) or position >= len(node):
                    raise PathError(path)
                next_values.append(node[position])
            else:
                key = single if single is not None else double if double is not None else name
                if not isinstance(node, dict) or key not in node:
                    raise PathError(path)
                next_values.append(node[key])
        current = next_values
    return current if wildcard else current[0]


JSON_TYPES = ('string', 'number', 'integer', 'boolean', 'array', 'object', 'null')


def _type_ok(value, name):
    if name == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    expected = {'string': str, 'boolean': bool, 'array': list, 'object': dict, 'null': type(None)}[name]
    return isinstance(value, expected)


ASSERTION_TYPES = {
    'status': {'label': 'Código HTTP igual a', 'fields': ['expected']},
    'status_in': {'label': 'Código HTTP en lista (200,201)', 'fields': ['expected']},
    'response_time_max': {'label': 'Tiempo máximo (ms)', 'fields': ['expected']},
    'header_exists': {'label': 'Header existe', 'fields': ['name']},
    'header_equals': {'label': 'Header igual a', 'fields': ['name', 'expected']},
    'header_contains': {'label': 'Header contiene', 'fields': ['name', 'expected']},
    'json_exists': {'label': 'JSONPath existe', 'fields': ['path']},
    'json_not_exists': {'label': 'JSONPath no existe', 'fields': ['path']},
    'json_equals': {'label': 'JSONPath igual a', 'fields': ['path', 'expected']},
    'json_not_equals': {'label': 'JSONPath distinto de', 'fields': ['path', 'expected']},
    'json_type': {'label': 'JSONPath es de tipo', 'fields': ['path', 'expected']},
    'json_length': {'label': 'JSONPath longitud igual a', 'fields': ['path', 'expected']},
    'json_regex': {'label': 'JSONPath cumple regex', 'fields': ['path', 'expected']},
    'json_contains': {'label': 'JSONPath contiene', 'fields': ['path', 'expected']},
    'numeric_greater': {'label': 'JSONPath mayor que', 'fields': ['path', 'expected']},
    'numeric_greater_equal': {'label': 'JSONPath mayor o igual que', 'fields': ['path', 'expected']},
    'numeric_less': {'label': 'JSONPath menor que', 'fields': ['path', 'expected']},
    'numeric_less_equal': {'label': 'JSONPath menor o igual que', 'fields': ['path', 'expected']},
    'json_schema': {'label': 'Cuerpo cumple JSON Schema', 'fields': ['schema']},
    'json_matches': {'label': 'Cuerpo JSON idéntico al esperado (ignorando campos)', 'fields': ['expected']},
    'body_equals': {'label': 'Cuerpo idéntico al texto esperado', 'fields': ['expected']},
    'contains': {'label': 'Cuerpo contiene texto', 'fields': ['expected']},
    'not_contains': {'label': 'Cuerpo no contiene texto', 'fields': ['expected']},
    'regex': {'label': 'Cuerpo cumple regex', 'fields': ['expected']},
    'non_empty': {'label': 'Cuerpo no vacío', 'fields': []},
    'empty': {'label': 'Cuerpo vacío', 'fields': []},
}


def validate_assertion_rule(rule):
    """Static validation used by the visual editor. Returns an error message or None."""
    if not isinstance(rule, dict):
        return 'La aserción debe ser un objeto'
    kind = rule.get('type')
    spec = ASSERTION_TYPES.get(kind)
    if spec is None:
        return f'Tipo de aserción no soportado: {kind}'
    for field in spec['fields']:
        if rule.get(field) in (None, ''):
            return f'Falta el campo «{field}» en {kind}'
    if kind == 'json_schema' and not isinstance(rule.get('schema'), dict):
        return 'json_schema requiere un schema (objeto)'
    if kind == 'json_type' and rule.get('expected') not in JSON_TYPES:
        return 'Tipo JSON inválido'
    if kind in ('json_matches', 'json_schema') and (not isinstance(rule.get('ignore', []), list) or not all(isinstance(x, str) for x in rule.get('ignore', []))):
        return '«ignore» debe ser una lista de rutas JSONPath'
    if kind in ('regex', 'json_regex'):
        try:
            re.compile(str(rule.get('expected', '')))
        except re.error as exc:
            return f'Expresión regular inválida: {exc}'
    if kind in ('status', 'response_time_max', 'json_length', 'numeric_greater', 'numeric_greater_equal', 'numeric_less', 'numeric_less_equal'):
        try:
            float(rule['expected'])
        except (TypeError, ValueError):
            return 'El valor esperado debe ser numérico'
    return None


def check_assertions(response, assertions, duration_ms=None):
    results = []
    for rule in assertions:
        kind = rule.get('type')
        try:
            actual, passed = _evaluate(response, rule, kind, duration_ms)
        except PathError:
            actual, passed = 'missing', kind == 'json_not_exists'
        except json.JSONDecodeError:
            actual, passed = 'missing/invalid JSON', False
        except Exception as exc:  # malformed rule must fail the assertion, never crash the run
            actual, passed = f'invalid: {exc}', False
        results.append({'rule': rule, 'passed': passed, 'actual': actual})
    return results


def _json_at(response, rule):
    return extract_path(response.json(), rule.get('path', ''))


def _evaluate(response, rule, kind, duration_ms):
    expected = rule.get('expected')
    if kind == 'status':
        return response.status_code, response.status_code == int(expected)
    if kind == 'status_in':
        options = [int(x) for x in (expected if isinstance(expected, list) else str(expected).split(','))]
        return response.status_code, response.status_code in options
    if kind == 'response_time_max':
        actual = duration_ms if duration_ms is not None else response.elapsed.total_seconds() * 1000
        return actual, actual <= float(expected)
    if kind == 'header_exists':
        actual = response.headers.get(rule.get('name', ''))
        return actual, actual is not None
    if kind == 'header_equals':
        actual = response.headers.get(rule.get('name', ''))
        return actual, actual == str(expected if expected is not None else '')
    if kind == 'header_contains':
        actual = response.headers.get(rule.get('name', ''))
        return actual, actual is not None and str(expected) in actual
    if kind == 'json_equals':
        actual = _json_at(response, rule)
        return actual, actual == expected
    if kind == 'json_not_equals':
        actual = _json_at(response, rule)
        return actual, actual != expected
    if kind == 'json_exists':
        return _json_at(response, rule), True
    if kind == 'json_not_exists':
        try:
            _json_at(response, rule)
        except PathError:
            return 'missing', True
        return 'present', False
    if kind == 'json_type':
        actual = _json_at(response, rule)
        if expected not in JSON_TYPES:
            raise TypeError('tipo JSON inválido')
        return type(actual).__name__, _type_ok(actual, expected)
    if kind == 'json_length':
        actual = _json_at(response, rule)
        return len(actual), len(actual) == int(expected)
    if kind == 'json_regex':
        actual = _json_at(response, rule)
        return actual, re.search(str(expected), str(actual)) is not None
    if kind == 'json_contains':
        actual = _json_at(response, rule)
        return actual, (expected in actual if isinstance(actual, (list, dict)) else str(expected) in str(actual))
    if kind in ('numeric_greater', 'numeric_greater_equal', 'numeric_less', 'numeric_less_equal'):
        actual = _json_at(response, rule)
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return 'missing/invalid number', False
        limit = float(expected)
        return actual, {'numeric_greater': actual > limit, 'numeric_greater_equal': actual >= limit,
                        'numeric_less': actual < limit, 'numeric_less_equal': actual <= limit}[kind]
    if kind == 'json_schema':
        import jsonschema
        schema = rule.get('schema')
        if not isinstance(schema, dict):
            raise TypeError('schema debe ser un objeto')
        schema, body = copy.deepcopy(schema), response.json()
        for path in rule.get('ignore', []):
            remove_path(body, path)
            _prune_schema_path(schema, _tokens(path))
        jsonschema.Draft202012Validator.check_schema(schema)
        errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(body), key=lambda e: list(map(str, e.path)))
        if errors:
            return [f'{"/".join(map(str, e.path)) or "(raíz)"}: {e.message}' for e in errors[:5]], False
        return 'válido', True
    if kind == 'json_matches':
        actual_body, wanted = response.json(), copy.deepcopy(expected)
        for path in rule.get('ignore', []):
            remove_path(actual_body, path); remove_path(wanted, path)
        differences = json_diff(wanted, actual_body)
        return (differences or 'idéntico'), not differences
    if kind == 'body_equals':
        return response.text[:1000], response.text == str(expected if expected is not None else '')
    if kind == 'contains':
        return response.text[:1000], str(expected if expected is not None else '') in response.text
    if kind == 'not_contains':
        return response.text[:1000], str(expected if expected is not None else '') not in response.text
    if kind == 'regex':
        return response.text[:1000], re.search(str(expected), response.text) is not None
    if kind == 'non_empty':
        return response.text, bool(response.text)
    if kind == 'empty':
        return response.text, not response.text
    return 'unsupported', False



def _tokens(path):
    path = (path or '').strip()
    if path.startswith('$'):
        path = path[1:]
    tokens = []
    for match in _TOKEN.finditer(path):
        index, single, double, name = match.groups()
        if index == '*':
            tokens.append(('*', None))
        elif index is not None:
            tokens.append(('i', int(index)))
        else:
            tokens.append(('k', single if single is not None else double if double is not None else name))
    return tokens


def _prune_schema_path(schema, tokens):
    """Descends a JSON Schema through `properties`/`items` following a JSONPath's tokens, and drops the leaf
    property from both `properties` and `required` — the schema counterpart of removing that same path from the
    response body, so an ignored field is optional and unchecked instead of having to be absent."""
    if not tokens or not isinstance(schema, dict):
        return
    kind, value = tokens[0]
    if kind in ('i', '*'):
        _prune_schema_path(schema.get('items') or {}, tokens[1:])
        return
    props = schema.get('properties')
    if not isinstance(props, dict) or value not in props:
        return
    if len(tokens) == 1:
        props.pop(value, None)
        if isinstance(schema.get('required'), list):
            schema['required'] = [r for r in schema['required'] if r != value]
    else:
        _prune_schema_path(props[value], tokens[1:])


def remove_path(data, path):
    """Deletes the value(s) at a JSONPath-subset path (supports [*]); missing paths are ignored."""
    tokens = _tokens(path)

    def walk(node, i):
        kind, value = tokens[i]
        last = i == len(tokens) - 1
        if kind == '*':
            if isinstance(node, list):
                if last:
                    node.clear()
                else:
                    for item in node:
                        walk(item, i + 1)
            return
        if isinstance(node, list) and (kind == 'i' or (kind == 'k' and str(value).isdigit())):
            position = int(value)
            if position < len(node):
                if last:
                    del node[position]
                else:
                    walk(node[position], i + 1)
            return
        if kind == 'k' and isinstance(node, dict) and value in node:
            if last:
                del node[value]
            else:
                walk(node[value], i + 1)
    if tokens:
        walk(data, 0)
    return data


def json_diff(expected, actual, path='$', limit=10):
    """Human-readable differences between two JSON values (first `limit`)."""
    found = []

    def walk(a, b, where):
        if len(found) >= limit:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in a:
                if key not in b:
                    found.append(f'{where}.{key}: falta en la respuesta')
                else:
                    walk(a[key], b[key], f'{where}.{key}')
            for key in b:
                if key not in a:
                    found.append(f'{where}.{key}: campo nuevo en la respuesta')
        elif isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                found.append(f'{where}: longitud {len(b)} (esperada {len(a)})')
            for index, (x, y) in enumerate(zip(a, b)):
                walk(x, y, f'{where}[{index}]')
        elif a != b or type(a) is not type(b):
            found.append(f'{where}: obtenido {json.dumps(b, ensure_ascii=False)[:80]} (esperado {json.dumps(a, ensure_ascii=False)[:80]})')
    walk(expected, actual, path)
    return found[:limit]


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

class EnrichmentError(ValueError):
    pass


ALIAS_RE = re.compile(r'^[A-Za-z_][\w-]{0,40}$')
ENRICH_TARGETS = {'body': 'Body', 'headers': 'Header', 'query': 'Query', 'path': 'Ruta'}
ENRICH_ACTIONS = {'set': 'Asignar / agregar', 'remove': 'Quitar', 'merge': 'Combinar objeto'}
SOURCE_TYPES = {'literal': 'Valor fijo', 'step': 'Respuesta de un paso anterior', 'var': 'Variable', 'template': 'Texto con referencias'}
STEP_REF = re.compile(r'\{\{@([A-Za-z_][\w-]*):([^}]*)\}\}')


def slugify_alias(name, taken=()):
    base = re.sub(r'[^A-Za-z0-9_]+', '_', (name or 'paso').strip()).strip('_') or 'paso'
    if base[0].isdigit():
        base = 'p_' + base
    base = base[:36]
    alias, number = base, 2
    while alias in taken:
        alias, number = f'{base}_{number}', number + 1
    return alias


def set_path(data, path, value):
    """Sets (creating intermediate objects) the value at a JSONPath-subset path: $.a.b, $.a[0].c."""
    tokens = _tokens(path)
    if not tokens:
        raise ValueError('La ruta no puede estar vacía')
    node = data
    for position, (kind, key) in enumerate(tokens):
        last = position == len(tokens) - 1
        following = None if last else tokens[position + 1][0]
        if kind == '*':
            raise ValueError('«[*]» no se puede usar para asignar')
        if kind == 'k' and isinstance(node, list) and str(key).isdigit():
            kind, key = 'i', int(key)
        if kind == 'k':
            if not isinstance(node, dict):
                raise ValueError(f'No se puede asignar «{key}» porque el valor anterior no es un objeto')
            if last:
                node[key] = value
            else:
                if key not in node or node[key] is None:
                    node[key] = [] if following == 'i' else {}
                elif not isinstance(node[key], (dict, list)):
                    raise ValueError(f'«{key}» ya tiene un valor que no es un objeto ni una lista; no se sobrescribe')
                node = node[key]
        else:
            if not isinstance(node, list):
                raise ValueError(f'No se puede usar el índice [{key}] porque el valor anterior no es una lista')
            if key > len(node):
                raise ValueError(f'Índice [{key}] fuera de rango (la lista tiene {len(node)} elementos)')
            if key == len(node):
                node.append(value if last else ([] if following == 'i' else {}))
            elif last:
                node[key] = value
            if not last:
                node = node[key]
                if not isinstance(node, (dict, list)):
                    raise ValueError(f'El elemento [{key}] no es un objeto ni una lista')
    return data


def resolve_source(source, context, variables):
    kind = source.get('type')
    if kind == 'literal':
        return copy.deepcopy(source.get('value'))
    if kind == 'var':
        name = source.get('name', '')
        if name not in variables:
            raise EnrichmentError(f'la variable «{name}» no está definida')
        return variables[name]
    if kind == 'step':
        alias, path = source.get('step', ''), (source.get('path') or '').strip()
        step = context.get(alias)
        if step is None:
            raise EnrichmentError(f'el paso «{alias}» aún no se ejecutó o no devolvió respuesta')
        if path in ('', '$'):
            return copy.deepcopy(step['body'])
        try:
            return copy.deepcopy(extract_path(step['body'], path))
        except PathError:
            raise EnrichmentError(f'«{path}» no existe en la respuesta del paso «{alias}»')
    if kind == 'template':
        def inject(match):
            value = resolve_source({'type': 'step', 'step': match.group(1), 'path': match.group(2)}, context, variables)
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return substitute(STEP_REF.sub(inject, str(source.get('value', ''))), variables)
    raise EnrichmentError(f'origen no soportado «{kind}»')


def _as_text(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def describe_enrichment(op):
    source = op.get('source') or {}
    kind = source.get('type')
    origin = {'literal': lambda: json.dumps(source.get('value'), ensure_ascii=False)[:40],
              'step': lambda: f'paso {source.get("step")} {source.get("path") or "(respuesta completa)"}',
              'var': lambda: f'variable {source.get("name")}',
              'template': lambda: f'texto «{str(source.get("value", ""))[:40]}»'}.get(kind, lambda: '?')()
    where = {'body': 'body', 'headers': 'header', 'query': 'query', 'path': 'ruta'}.get(op.get('target'), '?')
    key = op.get('path') or ''
    if op.get('action') == 'remove':
        return f'Quitar {where} {key}'.strip()
    verb = 'Combinar en' if op.get('action') == 'merge' else 'Asignar'
    return f'{verb} {where} {key} ← {origin}'.replace('  ', ' ')


def apply_enrichment(request, ops, context, variables=None, strict=True):
    """Modifies request {'path','headers','query','body'} in place. Returns (descriptions of applied ops, problems).

    strict=True raises EnrichmentError at the first problem (real runs: nothing is sent);
    strict=False collects the problems and keeps going (previews)."""
    applied, problems = [], []
    for number, op in enumerate(ops or [], 1):
        try:
            action, target, key = op.get('action'), op.get('target'), (op.get('path') or '').strip()
            value = resolve_source(op.get('source') or {}, context, variables or {}) if action in ('set', 'merge') else None
            if target == 'path':
                if action != 'set':
                    raise EnrichmentError('la ruta solo admite «Asignar»')
                request['path'] = _as_text(value)
            elif target in ('headers', 'query'):
                store = request[target]
                if action == 'remove':
                    store.pop(key, None)
                elif action == 'set':
                    store[key] = _as_text(value)
                elif isinstance(value, dict):
                    store.update({k: _as_text(v) for k, v in value.items()})
                else:
                    raise EnrichmentError('«Combinar» necesita que el origen sea un objeto')
            elif target == 'body':
                if action == 'remove':
                    if request['body'] is not None and key:
                        remove_path(request['body'], key)
                elif action == 'set':
                    if key in ('', '$'):
                        request['body'] = value
                    else:
                        if request['body'] is None:
                            request['body'] = {}
                        set_path(request['body'], key, value)
                else:
                    if not isinstance(value, dict):
                        raise EnrichmentError('«Combinar» necesita que el origen sea un objeto')
                    if request['body'] is None:
                        request['body'] = {}
                    if key in ('', '$'):
                        if not isinstance(request['body'], dict):
                            raise EnrichmentError('el body no es un objeto')
                        request['body'].update(value)
                    else:
                        try:
                            node = extract_path(request['body'], key)
                        except PathError:
                            node = None
                        if not isinstance(node, dict):
                            set_path(request['body'], key, {})
                            node = extract_path(request['body'], key)
                        node.update(value)
            else:
                raise EnrichmentError(f'destino no soportado «{target}»')
            applied.append(describe_enrichment(op))
        except (EnrichmentError, ValueError) as exc:
            message = f'Enriquecimiento {number} ({describe_enrichment(op)}): {exc}'
            if strict:
                raise EnrichmentError(message)
            problems.append(message)
    return applied, problems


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
    """Pulls named values out of a response for chaining. Returns (values, errors)."""
    values, errors = {}, []
    for rule in rules or []:
        name = rule.get('name')
        source = rule.get('source', 'json')
        try:
            if not name or not re.fullmatch(r'[\w.-]+', name):
                raise ValueError('nombre de variable inválido')
            if source == 'json':
                values[name] = extract_path(response.json(), rule.get('path', ''))
            elif source == 'header':
                header = response.headers.get(rule.get('path', ''))
                if header is None:
                    raise PathError(rule.get('path', ''))
                values[name] = header
            elif source == 'status':
                values[name] = response.status_code
            elif source == 'regex':
                match = re.search(rule.get('path', ''), response.text)
                if not match:
                    raise PathError(rule.get('path', ''))
                values[name] = match.group(1) if match.groups() else match.group(0)
            else:
                raise ValueError(f'origen no soportado: {source}')
        except (PathError, ValueError, re.error, TypeError) as exc:
            errors.append(f'{name or "?"}: no se pudo extraer ({exc})')
    return values, errors


# --------------------------------------------------------------------------- API execution

def _bounded(value, limit=50000):
    """JSON bodies are kept as sent (so the history shows what left); oversized ones are truncated."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= limit else text[:limit] + '…[truncado]'


def execute_api(case, environment, variables=None, persist=True, context=None, enrich=None, meta=None):
    """Runs only explicitly selected cases; callers must control allowed target hosts.

    Variable precedence (low -> high): environment, case.variables, values passed by the caller (suite / chaining).
    persist=False is used by the Laboratory for ad-hoc requests that must not enter the history.
    context/enrich: responses of earlier steps of a flow and the rules that add or modify fields of THIS request
    (applied after variable substitution; a failing rule aborts before anything is sent).
    """
    variables = {**dynamic_variables(), **environment.get('variables', {}), **(case.get('variables') or {}), **(variables or {})}
    secrets_used = set()
    run = {'id': uid(), 'case_id': case.get('id'), 'case_name': case.get('name', ''), 'type': 'api', 'started_at': now(),
           'environment_id': environment['id'], 'project_id': case.get('project_id'), 'case_snapshot': case, **(meta or {})}
    try:
        seq_sources = [environment.get('base_url', ''), case.get('path', ''), case.get('headers', {}), case.get('body'), case.get('query', {})]
        seq_sources += [op.get('source', {}).get('value') for op in (enrich or []) if op.get('source', {}).get('type') in ('literal', 'template')]
        for name in find_unresolved(*seq_sources):
            if name.startswith('seq:'):
                variables.setdefault(name, str(next_named_sequence(name[4:].strip())))   # resolved once per request, like {{seq}}
            elif name.startswith('random:'):
                # {{random:conjunto}} o {{random:conjunto.columna}}: una fila al azar de ese conjunto, resuelta una
                # sola vez por request (como {{seq}}) — si aparece dos veces en el mismo request, las dos veces dan
                # el mismo valor, pero cada request nuevo vuelve a sortear. Sin fila (conjunto inexistente o vacío)
                # o sin esa columna, queda sin resolver: el chequeo de "Variables sin resolver" de más abajo lo
                # reporta igual que cualquier otra variable faltante, con el mismo nombre exacto para ubicarlo.
                dataset_name, _, column = name[len('random:'):].strip().partition('.')
                row = dataset_sample(dataset_name, case.get('project_id') or environment.get('project_id'))
                if row is None:
                    continue
                column = column.strip()
                if column:
                    if column in row:
                        variables.setdefault(name, row[column])
                elif len(row) == 1:
                    variables.setdefault(name, next(iter(row.values())))
        base = substitute(environment.get('base_url', ''), variables, secrets_used).rstrip('/')
        path = substitute(case.get('path', ''), variables, secrets_used)
        headers = substitute(case.get('headers', {}), variables, secrets_used)
        body = substitute(case.get('body'), variables, secrets_used)
        query = substitute(case.get('query', {}), variables, secrets_used)
        missing = find_unresolved(base, path, headers, body, query)
        if missing:
            raise ValueError('Variables sin resolver: ' + ', '.join(missing))
        enriched = []
        if enrich:
            request = {'path': path, 'headers': dict(headers), 'query': dict(query or {}), 'body': copy.deepcopy(body)}
            enriched, _ = apply_enrichment(request, enrich, context or {}, variables, strict=True)
            path, headers, query, body = request['path'], request['headers'], request['query'], request['body']
        url = base + ('/' if not path.startswith('/') else '') + path
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('URL de destino inválida.')
        auth = environment.get('auth', {'type': 'none'})
        kind = auth.get('type', 'none')
        if kind in ('bearer', 'api_key'):
            secret_name = auth.get('secret') or auth.get('env_var', '')
            auto_refresh = bool(auth.get('refresh')) and auth['refresh'].get('enabled', True)
            if auto_refresh and token_needs_refresh(environment):
                try:
                    refresh_token(environment, variables)
                except Exception as exc:
                    raise ValueError(f'No se pudo actualizar el token: {exc}')
            token = secret_get(secret_name) if secret_name else None
            if not token:
                raise ValueError('Falta el secreto/variable de entorno de autenticación.')
            secrets_used.add(token)
            if kind == 'bearer':
                headers['Authorization'] = f'Bearer {token}'
            else:
                headers[auth.get('header', 'X-API-Key')] = token
        elif kind != 'none':
            raise ValueError('Autenticación no soportada en esta versión.')
        with _httpx_client(timeout=case.get('timeout', 20), follow_redirects=False, trust_env=False) as client:
            response = client.request(case['method'], url, headers=headers, json=body if body is not None else None, params=query)
            if response.status_code == 401 and kind in ('bearer', 'api_key') and auto_refresh:
                try:
                    refresh_token(environment, variables)
                    retried_token = secret_get(secret_name)
                except Exception:
                    retried_token = None
                if retried_token:
                    secrets_used.add(retried_token)
                    headers[('Authorization' if kind == 'bearer' else auth.get('header', 'X-API-Key'))] = (
                        f'Bearer {retried_token}' if kind == 'bearer' else retried_token)
                    response = client.request(case['method'], url, headers=headers, json=body if body is not None else None, params=query)
        duration_ms = round(response.elapsed.total_seconds() * 1000, 2)
        assertions = check_assertions(response, case.get('assertions', []), duration_ms)
        extracted, extract_errors = run_extractions(response, case.get('extract'))
        ok = bool(assertions) and all(x['passed'] for x in assertions) and not extract_errors
        run.update({'status': 'passed' if ok else 'failed', 'http_status': response.status_code, 'duration_ms': duration_ms,
                    'assertions': assertions, 'extracted': extracted,
                    'request': {'method': case['method'], 'url': url, 'headers': redact_headers(headers), 'query': query,
                                'body': _bounded(body)},
                    'enriched': enriched,
                    'response': {'headers': redact_headers(dict(response.headers)), 'body': response.text[:50000]}})
        if extract_errors:
            run['error'] = '; '.join(extract_errors)[:500]
    except Exception as exc:
        run.update({'status': 'error', 'error': str(exc)[:500], 'error_type': type(exc).__name__,
                    'network_error': isinstance(exc, httpx.TransportError)})   # language-independent: OS messages are localized
    run = scrub(run, secrets_used)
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
                    'case_id': 'cases', 'suite_id': 'suites', 'feature_id': 'features'}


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
    return get(table, identifier)


def _records(table):
    if table == 'projects':
        return list_projects()
    if table == 'user_stories':
        return list_stories()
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
        for table in TABLES:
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
        prepared.append((table, obj))
    # Projects live in the new database: they are written first, through their capabilities; the v1 records
    # follow in one transaction. A failure in the second step leaves the projects, which an import retries.
    for table, obj in prepared:
        if table == 'projects' and _import_project(obj, strategy):
            imported['projects'] += 1
    for table, obj in prepared:
        if table == 'user_stories' and _import_story(obj, strategy):
            imported['user_stories'] += 1
    with transaction() as con:
        for table, obj in prepared:
            if table in ('projects', 'user_stories'):
                continue
            exists = con.execute(f'SELECT 1 FROM {table} WHERE id=?', (obj['id'],)).fetchone()
            if exists and strategy == 'merge':
                continue
            save_in(con, table, obj)
            imported[table] += 1
    from . import logs
    logs.event('workspace.imported', strategy=strategy, counts=imported)
    return imported
