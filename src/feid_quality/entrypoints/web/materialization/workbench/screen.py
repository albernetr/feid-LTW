"""The workbench (E6.2b-2b, E6.2b-2c): one screen to explore and to keep what is worth keeping, in three zones —
the tree of the project's tests (grouped by component) and the person's own history (exploration) | the open tabs,
each with the editor of its kind (an API request, a browser test) and its result | the inspector (details, links and
the panels of the tab's kind).

Two ways in (soft focus): the full workbench (`/workbench`) mixes every kind — where mixed flows are built — and
«Casos API» / «Casos UI» / «Conversaciones» open it focused on one kind: the tree, the new tabs and the panels are
only of that kind. A selector above the tree moves between the full workbench and each focus, taking along what is
open that fits there. Each way in remembers its own tabs, per
person, in the browser session (not in the database).

Trying a tab: a saved test without unsaved changes runs as an execution of that test (it counts); anything else is
exploration and only enters the person's history. «Guardar» saves the tab directly (P13): it updates the test the
tab came from, or creates a standalone one in the active project. A conversation tab (E6.2b-2d, `conversation`) is
drawn inside the tab, with its panels in the inspector, and each live turn is exploration.
Flows and suites (E6.2b-2e) are tabs of the full workbench too: mixed compositions of API requests and browser tests
(and, in a suite, flows), built with a selector or the «+» each item of the tree shows while one is open; running
one always counts, so it runs what is saved. Collections (E6.2b-2f, in `collections_view`) keep at hand what is
not a test: «Guardar» of a never-saved tab asks only where (a test of the project, or a collection), and running a
collection item never counts. Talks only to capabilities (R4)."""
from __future__ import annotations

import base64
import copy
import datetime as dt
import html
import re
import json
import uuid
from http import HTTPStatus
from urllib.parse import urlencode

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, confirm, guard, highlighted_input, key_value_rows
from feid_quality.entrypoints.web.design_system.components.preferences import remembered
from feid_quality.entrypoints.web.design_system.tokens import BORDER
from feid_quality.entrypoints.web.shared import (
    assistant_memory, bench_assistant, case_proposals, execution_detail, failure_explanation, report_export, rule_proposals, run_follow)
from feid_quality.entrypoints.web.shared.failure_explanation import failing

from feid_quality.entrypoints.web.shared.auth_editor import auth_editor
from feid_quality.entrypoints.web.shared.timeline_view import draw_timeline
from feid_quality.entrypoints.web.shared.widgets import assertion_rows
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

from . import (collections_view, composite_editor, conversation, cookies_view, drafts, header, panels, search_view,
               ui_editor)
from .context import WorkbenchContext
from feid_quality.shared_kernel.auth import describe as describe_auth
from feid_quality.shared_kernel.http import HTTP_METHODS as _HTTP_METHODS

ROUTE = '/workbench'
FOCUS = {'': ('Banco de trabajo', ROUTE), 'api': ('Casos API', '/cases'), 'ui': ('Casos UI', '/ui-cases'),
         'chat': ('Conversaciones', '/chat')}
FOCUS_LABELS = {'api': ('Solo peticiones API', 'Nueva petición API'), 'ui': ('Solo pruebas UI', 'Nueva prueba UI'),
                'chat': ('Solo conversaciones', 'Nueva conversación')}
VIEW_OPTIONS = {'': 'Banco completo', 'api': 'Peticiones API', 'chat': 'Conversaciones', 'ui': 'Pruebas UI'}
KIND_OF_STEP = {'api': 'HTTP', 'ui': 'UI', 'chat': 'CONVERSATION'}   # tab kind -> implementation / session kind
SINGLE_KINDS = ('api', 'ui', 'chat')


def parse_focus(value) -> str:
    """A view of the bench (WB-21): one kind ('api'), several ('api,ui') or every one (''), in a fixed order."""
    wanted = {k.strip() for k in str(value or '').split(',')}
    kinds = [k for k in SINGLE_KINDS if k in wanted]
    return '' if not kinds or len(kinds) == len(SINGLE_KINDS) else ','.join(kinds)


def kinds_of(focus: str) -> tuple:
    return tuple(focus.split(',')) if focus else SINGLE_KINDS


def focus_label(focus: str) -> str:
    return ' + '.join(VIEW_OPTIONS[k] for k in kinds_of(focus)) if focus else VIEW_OPTIONS['']
KIND_ICONS_OF_TAB = {'ui': 'web', 'chat': 'forum', 'flow': 'account_tree', 'suite': 'folder_special'}
HTTP_METHODS = list(_HTTP_METHODS)
GENERATE_MODES = {'exact': 'Respuesta exacta (ignorando campos volátiles)', 'structure': 'Solo estructura (JSON Schema)',
                  'status': 'Solo código HTTP'}
HEADER_SUGGESTIONS = (('+ Content-Type', 'Content-Type', 'application/json'), ('+ Accept', 'Accept', 'application/json'),
                      ('+ Bearer', 'Authorization', 'Bearer {{secret:TOKEN}}'))
KIND_ICONS = {'UI': 'web', 'CONVERSATION': 'forum'}
NO_MODULE = 'Sin componente'
BODY_KINDS = {'json': 'JSON', 'text': 'Texto', 'xml': 'XML', 'form': 'Formulario', 'multipart': 'Multipart',
              'graphql': 'GraphQL', 'none': 'Ninguno'}
RAIL_WIDTH = 56          # px of the inspector's icon rail, as in workspace_layout
COLLAPSED_SPLIT = 95     # % of the editor when the inspector shows only its rail
TABS_SCROLLER = 'wb-tabs-scroller'
# Ctrl+N / Ctrl+W / Ctrl+Tab belong to the browser (a page cannot take them): Alt for the tabs of the workbench.
SHORTCUTS = (('Enviar', 'Ctrl + Enter'), ('Guardar', 'Ctrl + S'), ('Buscar en todo', 'Ctrl + K'),
             ('Ambiente de la pestaña', 'Ctrl + E'), ('Pestaña nueva', 'Alt + N'), ('Cerrar la pestaña', 'Alt + W'),
             ('Todos los atajos', '?'))
# the whole list, for «?» (also where they work)
ALL_SHORTCUTS = (('Enviar la petición (o correr la prueba)', 'Ctrl + Enter'), ('Guardar la pestaña', 'Ctrl + S'),
                 ('Buscar en todo el banco', 'Ctrl + K'), ('Elegir el ambiente de la pestaña', 'Ctrl + E'),
                 ('Pestaña nueva', 'Alt + N'), ('Cerrar la pestaña', 'Alt + W'),
                 ('En el buscador: elegir / abrir / cerrar', '↑ ↓ · Enter · Esc'),
                 ('Esta ayuda (fuera de un campo de texto)', '?'))
# The star of a tab shows on hover (always when it is a favorite); the strip hides its own scrollbar (‹ › scroll it).
TAB_CSS = '''
/* the documentation of a test, rendered in the narrow inspector (WB-18) */
.wb-docs h1{font-size:1.2rem;margin:.4rem 0} .wb-docs h2{font-size:1.08rem;margin:.4rem 0} .wb-docs h3,.wb-docs h4{font-size:1rem;margin:.3rem 0}
.wb-tab .wb-star{visibility:hidden} .wb-tab:hover .wb-star, .wb-tab .wb-star.pinned{visibility:visible}
.wb-tabs::-webkit-scrollbar{display:none}
/* the tree: one line per test, no gaps between them (NiceGUI spaces the content of an expansion) */
.wb-tree .q-expansion-item__content, .wb-tree .q-expansion-item__content > * {gap:0 !important;row-gap:0 !important;padding-top:0 !important;padding-bottom:0 !important}
.wb-tree .q-expansion-item .q-item {min-height:28px;padding-top:0;padding-bottom:0}
.wb-tree .wb-tree-row {min-height:26px}
'''


EXTRACTION_SOURCES = {'json': 'Body (JSONPath)', 'header': 'Header', 'status': 'Código HTTP',
                      'regex': 'Body (regex)'}
EXTRACTION_PATHS = {'json': 'Ruta ($.token)', 'header': 'Nombre del header',
                    'regex': 'Expresión (el primer grupo, o todo)'}


def _status_line(http_status):
    """«200 OK», as the status line of the response says it."""
    try:
        return f'{http_status} {HTTPStatus(int(http_status)).phrase}'
    except (TypeError, ValueError):
        return str(http_status or '—')


def _duration(ms):
    if ms is None:
        return '—'
    return f'{ms:.0f} ms' if ms < 1000 else f'{ms / 1000:.2f}'.rstrip('0').rstrip('.').replace('.', ',') + ' s'


_EXTENSIONS = {'json': 'json', 'html': 'html', 'xml': 'xml', 'text': 'txt'}


def _content_kind(headers: dict, body: str, parsed) -> str:
    """json | html | xml | text, by its Content-Type or, without one, by what the body looks like."""
    if parsed is not None:
        return 'json'
    content_type = next((str(v).lower() for k, v in headers.items() if k.lower() == 'content-type'), '')
    start = (body or '').lstrip()[:200].lower()
    if 'html' in content_type or start.startswith(('<!doctype html', '<html')):
        return 'html'
    if 'xml' in content_type or start.startswith('<?xml'):
        return 'xml'
    return 'text'


def _size(n):
    units = ('B', 'KB', 'MB', 'GB')
    value, unit = float(n or 0), 0
    while value >= 1024 and unit < len(units) - 1:
        value, unit = value / 1024, unit + 1
    return (f'{value:.0f}' if unit == 0 else f'{value:.2f}'.rstrip('0').rstrip('.')).replace('.', ',') + ' ' + units[unit]


def _status_chip(http_status, error=False):
    if error or not http_status:
        return badge('error' if error else '—', 'negative' if error else 'neutral', classes='text-xs')
    return badge(str(http_status), 'positive' if http_status < 300 else 'warning' if http_status < 400 else 'negative',
                 classes='text-xs')


def _moment(value):
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    return value.astimezone()


def _day_label(value):
    moment, today = _moment(value), dt.datetime.now().astimezone().date()
    if moment.date() == today:
        return 'Hoy'
    return 'Ayer' if (today - moment.date()).days == 1 else moment.strftime('%d/%m/%Y')


def _short_target(key):
    """'GET http://host:8765/api/users/1' -> ('/api/users/1', 'host:8765')"""
    try:
        _, url = (key or '').split(' ', 1)
        parts = url.split('/', 3)
        return '/' + (parts[3] if len(parts) > 3 else ''), parts[2] if len(parts) > 2 else ''
    except ValueError:
        return key or '', ''


def _merge_rows(rows, changes):
    """Key/value rows with the given entries set (a None value removes the entry); the rest stay as they were."""
    rows = [dict(r) for r in rows]
    for key, value in changes.items():
        found = next((r for r in rows if r['key'] == key), None)
        if value is None:
            rows = [r for r in rows if r is not found]
        elif found is not None:
            found.update(value=value if isinstance(value, str) else json.dumps(value), on=True)
        else:
            rows.append({'on': True, 'key': key, 'value': value if isinstance(value, str) else json.dumps(value),
                         'description': ''})
    return rows


def workbench_page(item: str = '', method: str = '', path: str = '', environment: str = '', module: str = '',
                   focus: str = '', name: str = '', url: str = '', flow: str = '', suite: str = '', new: str = ''):
    focus = parse_focus(focus)
    title, route = FOCUS.get(focus) or (f'Banco · {focus_label(focus)}', ROUTE)
    with frame(title, route, wide=True):
        prefill = None
        if not item and method:
            prefill = ('api', (method, path, environment, module))
        elif not item and focus == 'ui' and (name or url):
            prefill = ('ui', (name, url, module))
        elif flow or suite:
            prefill = ('flow', flow) if flow else ('suite', suite)
        elif new in drafts.KINDS and (not focus or new in kinds_of(focus)):
            prefill = ('new', new)
        _Workbench('' if prefill and prefill[0] in ('flow', 'suite') else focus).build(item, prefill)


def _tabs_key(actor_id, focus):
    return f'workbench_tabs:{actor_id}' + (f':{focus}' if focus else '')


def shortcuts_dialog() -> None:
    """«?»: every shortcut of the bench."""
    with ui.dialog() as dialog, ui.card().classes('w-[460px] max-w-full'):
        ui.label('Atajos del banco').classes('text-lg font-semibold')
        with ui.grid(columns=2).classes('w-full gap-x-6 gap-y-2 text-sm').mark('wb-shortcuts-help'):
            for action, keys in ALL_SHORTCUTS:
                ui.label(action)
                ui.label(keys).classes('font-mono text-gray-700 text-right')
        ui.button('Cerrar', on_click=dialog.close).props('flat').classes('self-end')
    dialog.open()


def _collection_of(draft: dict) -> str | None:
    """The collection of a tab opened from a collection item: its variables go with what is sent."""
    source = draft.get('source') or {}
    return source.get('collection_id') if source.get('type') == 'collection_item' else None


def _weight(size: int) -> str:
    """A file's size as a person reads it."""
    if size < 1024:
        return f'{size} B'
    return f'{size / 1024:.1f} KB' if size < 1024 * 1024 else f'{size / 1024 / 1024:.1f} MB'


class _Workbench:
    def __init__(self, focus=''):
        self.actor = session.signed_in_id()     # taken here: the engines run in a thread without the session
        self.focus = focus
        self.projects = {p['id']: p['name'] for p in session.invoke('projects.list')['projects']}
        self.pid = session.active_project_id()
        if self.pid not in self.projects:
            self.pid = None
        stored, self._store = remembered(_tabs_key(self.actor, focus), {})
        self.tabs = []
        # tabs remembered with another fingerprint would all look changed: they are taken as they are
        same_version = (stored or {}).get('version') == drafts.FINGERPRINT_VERSION
        for saved in (stored or {}).get('tabs') or []:
            if isinstance(saved, dict) and isinstance(saved.get('draft'), dict) \
                    and (not focus or drafts.kind_of(saved['draft']) in kinds_of(focus)):
                if not same_version and drafts.kind_of(saved['draft']) in drafts.COMPOSITES:
                    continue    # a flow or suite remembered in another shape reopens from the tree instead
                restored = self._tab(saved['draft'], saved.get('clean') if same_version else None, saved.get('id'))
                restored['pinned'] = bool(saved.get('pinned'))
                self.tabs.append(restored)
        if not self.tabs:
            self.tabs.append(self._tab(drafts.new_draft(self.default_kind)))
        active = (stored or {}).get('active')
        self.active = active if any(t['id'] == active for t in self.tabs) else self.tabs[0]['id']
        self.tree_mode, self._set_tree_mode = remembered('workbench_tree_mode', 'saved')
        self.inspector_tab, self._set_inspector_tab = remembered('workbench_inspector_tab', 'details')
        self.inspector_collapsed, self._set_inspector_collapsed = remembered('workbench_inspector_collapsed', False)
        self.tabs_wrapped, self._set_tabs_wrapped = remembered('workbench_tabs_wrapped', False)
        self.side_by_side, self._set_side_by_side = remembered('workbench_side_by_side', False)
        self.query = ''
        self.extensions = panels.EXTENSIONS + conversation.EXTENSIONS
        self._persisted = None
        self._dirty_seen = None
        self.W = {}

    # ------------------------------------------------------------------ what the tabs choose from

    def environments(self):
        """[{id, name, project_id, base_url}] of every project the person sees: a request can go to any of them."""
        return [{'id': e['id'], 'name': e['name'], 'project_id': e['project_id'], 'base_url': e['base_url'],
                 'auth': e.get('auth') or {}}
                for project_id in self.projects
                for e in session.invoke('execution.environments.list', project_id=project_id)['environments']
                if e.get('name')]

    @staticmethod
    def modules(project_id):
        """{id: name} of the project's components (the tree groups saved items by them)."""
        return {c['id']: c['name'] for c in session.invoke('test_items.items.list', {'kind': 'COMPONENT'},
                                                           project_id=project_id)['items']}

    @staticmethod
    def features(project_id):
        """{id: name} of the project's features a flow can validate."""
        return {f['id']: f['name'] for f in session.invoke('projects.features.list', project_id=project_id)['features']}

    @staticmethod
    def datasets(project_id):
        """{id: name} of the project's datasets a flow can draw rows from."""
        return {d['id']: d['name'] for d in session.invoke('execution.datasets.list', project_id=project_id)['datasets']}

    # ------------------------------------------------------------------ tabs

    @property
    def kinds(self) -> tuple:
        """The kinds this view shows (WB-21): every one in the full bench."""
        return kinds_of(self.focus)

    @property
    def default_kind(self):
        return self.kinds[0] if self.focus else 'api'

    @staticmethod
    def _tab(draft, clean=None, tab_id=None):
        full = {**drafts.new_draft(drafts.kind_of(draft)), **draft}
        return {'id': tab_id or str(uuid.uuid4()), 'draft': full,
                'clean': clean if clean is not None else drafts.fingerprint(full),
                'result': None, 'run': None, 'record_id': None, 'previous': None, 'conn': None, 'volatile': [],
                'inspection': None, 'counted': None, 'resp_tab': 'Cuerpo', 'view': 'Texto', 'state': {}}

    def counted_id(self, tab):
        """The saved test a run of this tab counts for: only an unchanged saved test (decision B, E6.2b-2c), in an
        environment of its project (another one is a try)."""
        source = tab['draft'].get('source') or {}
        if not drafts.is_test(source) or self._dirty(tab):
            return None
        env_id = tab['draft'].get('env_id')
        if env_id and drafts.kind_of(tab['draft']) not in drafts.COMPOSITES                 and not any(e['id'] == env_id and e.get('project_id') == source.get('project_id')
                            for e in self.environments()):
            return None
        return source.get('id')

    @property
    def tab(self):
        return next(t for t in self.tabs if t['id'] == self.active)

    @staticmethod
    def _dirty(tab):
        return drafts.fingerprint(tab['draft']) != tab['clean']

    def persist(self):
        state = {'tabs': [{'id': t['id'], 'draft': t['draft'], 'clean': t['clean'], 'pinned': t.get('pinned', False)}
                          for t in self.tabs],
                 'active': self.active, 'version': drafts.FINGERPRINT_VERSION}
        text = json.dumps(state, sort_keys=True, default=str)
        if text != self._persisted:
            self._persisted = text
            self._store(json.loads(text))

    def _tick(self):
        """Every few seconds: remember the drafts and redraw the tab strip when a tab became (un)changed — never
        on each keystroke, which would recreate the input being typed in."""
        self.persist()
        self._update_counts()
        dirty = tuple(self._dirty(t) for t in self.tabs)
        if dirty != self._dirty_seen:
            self._dirty_seen = dirty
            self.strip_view.refresh()

    def _redraw(self):
        self.persist()
        self._dirty_seen = tuple(self._dirty(t) for t in self.tabs)
        self.strip_view.refresh()
        self.editor_view.refresh()
        self.inspector_view.refresh()
        composing = drafts.kind_of(self.tab['draft']) in drafts.COMPOSITES
        if composing != getattr(self, '_composing', False):     # the tree shows «+» only while composing
            self._composing = composing
            self.tree_list.refresh()

    def focus_tab(self, tab_id):
        self.active = tab_id
        self._redraw()

    def open_tab(self, draft, result=None, record_id=None, previous=None):
        """Opens a draft in a new tab, or focuses the tab that already shows the same item or record."""
        source = draft.get('source') or {}
        if source.get('id'):
            same = next((t for t in self.tabs if (t['draft'].get('source') or {}).get('type') == source['type']
                         and (t['draft'].get('source') or {}).get('id') == source['id']), None)
            if same is not None:
                self.focus_tab(same['id'])
                return
        tab = self._tab(draft)
        tab.update(result=result, record_id=record_id, previous=previous)
        self._inspect(tab)
        current = self.tab
        if not current['draft'].get('source') and not self._dirty(current) and current['result'] is None:
            self.tabs[self.tabs.index(current)] = tab     # an untouched blank tab is reused
        else:
            self.tabs.append(tab)
        self.focus_tab(tab['id'])

    def new_tab(self, kind=None):
        tab = self._tab(drafts.new_draft(kind or self.default_kind))
        self.tabs.append(tab)
        self.focus_tab(tab['id'])

    def switch_view(self, focus):
        """Moves to the full workbench ('') or to one focused on a kind, taking along the open tabs that fit
        there (none is duplicated): every tab to the full one, only those of its kind to a focused one."""
        focus = parse_focus(focus)
        if focus == self.focus:
            return
        self.persist()
        stored, set_stored = remembered(_tabs_key(self.actor, focus), {})
        tabs = list((stored or {}).get('tabs') or [])
        known = {((t.get('draft') or {}).get('source') or {}).get('id') for t in tabs} - {None}
        active = (stored or {}).get('active')
        for tab in self.tabs:
            if focus and drafts.kind_of(tab['draft']) not in kinds_of(focus):
                continue
            source_id = (tab['draft'].get('source') or {}).get('id')
            if source_id and source_id in known:
                continue
            if not source_id and not self._dirty(tab) and tab['result'] is None:
                continue     # an untouched blank tab is not worth carrying
            tabs.append({'id': tab['id'], 'draft': tab['draft'], 'clean': tab['clean'], 'pinned': tab.get('pinned', False)})
            if tab['id'] == self.active:
                active = tab['id']
        set_stored(json.loads(json.dumps({'tabs': tabs, 'active': active}, default=str)))
        ui.navigate.to(ROUTE + (f'?focus={focus}' if focus else ''))

    def close_tab(self, tab_id):
        tab = next(t for t in self.tabs if t['id'] == tab_id)

        def close():
            index = self.tabs.index(tab)
            self.tabs.remove(tab)
            if not self.tabs:
                self.tabs.append(self._tab(drafts.new_draft(self.default_kind)))
            if self.active == tab_id:
                self.active = self.tabs[min(index, len(self.tabs) - 1)]['id']
            self._redraw()
        if not self._dirty(tab):
            close()
        elif drafts.is_saved(tab['draft'].get('source')):
            confirm(f'«{drafts.title_of(tab["draft"])}» tiene cambios sin guardar. ¿Cerrar la pestaña y perderlos?',
                    close, 'Cerrar')
        else:       # what was typed and never saved; what was sent stays in the history anyway
            sent = ' Lo que enviaste queda en el historial.' if tab.get('record_id') else ''
            confirm(f'«{drafts.title_of(tab["draft"])}» no está guardada.{sent} ¿Cerrar la pestaña y perder lo escrito?',
                    close, 'Cerrar')

    def context(self, tab=None):
        """What an editor or a panel may do with one tab; every callable stays bound to that tab."""
        tab = tab or self.tab

        def load(draft):
            self.open_tab(draft)      # in a tab of its own: never over a saved test that is open

        def explore(kind, request, response, summary, project_id):
            record = session.invoke('exploration.records.add', {'kind': kind, 'request': request, 'response': response,
                                                               'summary': summary}, project_id=project_id)['record']
            tab['record_id'] = record['id']
            if self.tree_mode == 'history':
                self.tree_list.refresh()
            return record['id']
        return WorkbenchContext(project_id=self.pid, draft=lambda: tab['draft'], result=lambda: tab['result'],
                                run=lambda: tab['run'], counted=lambda: bool(tab.get('counted')), load=load,
                                refresh=lambda: self.tree_list.refresh(),
                                state=lambda: tab['state'], mark_saved=lambda i, clean: self.mark_saved(tab, i, clean),
                                record=lambda: tab.get('record_id'),
                                explore=explore, open_saved=self.open_conversation,
                                toolbar=getattr(self, 'toolbar_slot', None))

    def mark_saved(self, tab, implementation_id, clean):
        """An editor saved the tab's test by itself (a conversation keeps its transcript in the test): the tab now
        points to it as it is in the database; with `clean`, what the tab shows is what was saved."""
        project_id = (tab['draft'].get('source') or {}).get('project_id') or self.pid
        found = session.invoke('materialization.implementations.get', {'implementation_id': implementation_id},
                              project_id=project_id)['implementation']
        tab['draft']['source'] = drafts.from_implementation(found)['source']
        if clean:
            if not tab['draft'].get('name'):
                tab['draft']['name'] = found['title']
            tab['clean'] = drafts.fingerprint(tab['draft'])
            self.tree_list.refresh()
            self.persist()
            self._dirty_seen = tuple(self._dirty(t) for t in self.tabs)
            self.strip_view.refresh()

    # ------------------------------------------------------------------ opening

    def _environment_of(self, project_id, environment_id=None):
        """The environment a tab opens with: the one given, if it still exists; else the project's only one; else ''
        (the person chooses)."""
        known = self.environments()
        if environment_id and any(e['id'] == environment_id for e in known):
            return environment_id
        mine = [e for e in known if e.get('project_id') == project_id]
        return mine[0]['id'] if len(mine) == 1 else ''

    def _prefilled(self, method, path, environment_id, component_id):
        """«Probar» an operation of a component's contract: its query and body sampled from the contract."""
        draft = {**drafts.new_draft(), 'method': (method or 'GET').upper(), 'url': path or '',
                 'env_id': environment_id if environment_id and any(e['id'] == environment_id for e in self.environments())
                 else '', 'module_id': component_id or None}
        if component_id:
            sample = session.invoke('execution.requests.sample', {'component_id': component_id, 'method': draft['method'],
                                                                 'path': path or ''})
            if sample['query']:
                draft['query'] = drafts.dict_to_rows(sample['query'])
            if sample['body'] is not None:
                draft['body'] = json.dumps(sample['body'], indent=2, ensure_ascii=False)
        return draft

    def _prefilled_ui(self, name, url, component_id):
        """A browser test that starts at a view of a component (its name and route)."""
        draft = drafts.new_draft('ui')
        draft.update(name=name or '', module_id=component_id or None, env_id=self._environment_of(self.pid))
        if url:
            draft['steps'] = [{'action': 'navigate', 'url': url}]
        return draft

    def open_implementation(self, implementation):
        env_id = self._environment_of(implementation['project_id'], implementation.get('environment_id'))
        self.open_tab(drafts.from_implementation(implementation, env_id))
        if not env_id:
            ui.notify('Elige el ambiente donde quieres ejecutar esta prueba', type='info')

    def open_conversation(self, implementation_id, resume=True):
        """A saved conversation in its tab; `resume=False` (a template): its configuration with a blank
        conversation, also when its tab is already open."""
        self.open_implementation_id(implementation_id)
        tab = self.tab
        if not resume and (tab['draft'].get('source') or {}).get('id') == implementation_id:
            tab['state'].pop('chat', None)
            tab['state']['resume'] = False
            self._redraw()

    def open_implementation_id(self, implementation_id):
        try:
            found = session.invoke('materialization.implementations.get', {'implementation_id': implementation_id},
                                  project_id=self.pid)['implementation']
        except ValueError:
            ui.notify('Lo que intentas abrir ya no existe en el proyecto activo.', type='warning')
            return
        self.open_implementation(found)

    def open_saved_composite(self, kind, saved_id):
        """Opens a saved flow or suite in a tab of the full workbench (a focused one widens first)."""
        if self.focus:
            ui.navigate.to(f'{ROUTE}?{kind}={saved_id}')
            return
        capability, key = ('materialization.workflows.get', 'workflow') if kind == 'flow' \
            else ('test_design.suites.get', 'suite')
        try:
            found = session.invoke(capability, {f'{key}_id': saved_id}, project_id=self.pid)[key]
        except ValueError:
            ui.notify('Lo que intentas abrir ya no existe en el proyecto activo.', type='warning')
            return
        self.open_tab(drafts.from_workflow(found) if kind == 'flow' else drafts.from_suite(found))

    def add_to_composite(self, kind, item):
        """«+» in the tree while a flow or suite tab is open: the item becomes its last step (or member)."""
        draft = self.tab['draft']
        if drafts.kind_of(draft) == 'flow':
            if kind != 'implementation' or item['kind'] not in ('HTTP', 'UI'):
                raise ValueError('Un flujo ejecuta pruebas API y UI guardadas')
            composite_editor.add_step(draft, item)
        else:
            if kind == 'implementation' and item['kind'] != 'HTTP':
                raise ValueError('Una suite junta flujos y pruebas API')
            composite_editor.add_member(draft, 'flow' if kind == 'workflow' else 'case', item['id'],
                                        item.get('environment_id'))
        if callable(self.W.get('composite_refresh')):
            self.W['composite_refresh']()
        ui.notify(f'«{item["title"]}» agregado', type='positive')

    def open_record(self, record):
        previous = None if record.get('kind') == 'UI' else \
            self._previous(record['summary'].get('key'), record['project_id'], exclude=record['id'])
        self.open_tab(drafts.from_record(record), drafts.result_of_record(record), record['id'], previous)

    def _previous(self, key, project_id, exclude=None):
        """The latest earlier response to the same method + URL, from the person's own history (for Diff)."""
        if not key:
            return None
        found = session.invoke('exploration.records.list', {'query': key[:255], 'limit': 50, 'kind': 'HTTP'},
                              project_id=project_id)['records']
        return next((r for r in found if r['summary'].get('key') == key and r['id'] != exclude
                     and (r['response'] or {}).get('body')), None)

    # ------------------------------------------------------------------ actions

    def _inspect(self, tab):
        """What the response panels show about the tab's answer, worked out once when it arrives."""
        result = tab['result']
        if not result or drafts.kind_of(tab['draft']) != 'api':
            tab.update(inspection=None, volatile=[])
            return
        previous = tab['previous']
        answered = result.get('status') != 'error'
        tab['inspection'] = session.invoke('execution.responses.inspect', {
            'body': (result.get('body') or '') if answered else '',
            'rules': [item['rule'] for item in result.get('assertions') or []],
            'previous_body': None if previous is None else ((previous.get('response') or {}).get('body') or '')})
        tab['volatile'] = tab['inspection']['volatile'] if answered else []

    async def send(self):
        tab = self.tab
        draft = tab['draft']
        button = self.W.get('send')
        if button is not None:
            button.props('loading')
        counted = self.counted_id(tab)
        try:
            sent = await run.io_bound(session.in_background(
                'execution.requests.send', {'request': drafts.request_of(draft), 'implementation_id': counted,
                                            'collection_id': _collection_of(draft)},
                project_id=self.pid))
        finally:
            if button is not None:
                button.props(remove='loading')
        previous = self._previous(sent['key'], sent['project_id'])
        result = sent['result']
        record_id = None
        if not sent['counted']:
            summary = {'key': sent['key'], 'name': draft.get('name') or '', 'resolved_url': sent['resolved_url'],
                       **{k: result.get(k) for k in ('status', 'http_status', 'duration_ms', 'error')}}
            response = {k: result.get(k) for k in ('headers', 'body', 'size', 'assertions')}
            record_id = self._explore('HTTP', draft, response, summary, sent['project_id'])
        tab.update(result=result, run=sent['execution'], record_id=record_id, previous=previous, conn=None,
                   counted=sent['counted'])
        self._inspect(tab)
        if self.W.get('gen_ignore') is not None and not self.W['gen_ignore'].value:
            self.W['gen_ignore'].set_value(', '.join(tab['volatile']))
        self.response_view.refresh()
        self.request_view.refresh()        # each rule shows whether it passed
        if self.tree_mode == 'history':
            self.tree_list.refresh()
        self.inspector_view.refresh()

    def show_execution(self):
        """The detail of the tab's last run: the entry of the history when it counted, the try itself otherwise."""
        tab, project_id = self.tab, self.pid or session.active_project_id()
        if tab.get('counted'):
            execution_detail.show(project_id, tab['run']['id'])
        else:
            execution_detail.show(project_id, unsaved=tab['run'])

    def explain_failure(self):
        """The model's explanation of the tab's last run (the entry of the history when it counted, the try otherwise)."""
        tab = self.tab
        source = {'record_id': tab['run']['id']} if tab.get('counted') else {'unsaved': tab['run']}
        source.update(drafts.explanation_context(tab['draft']))
        failure_explanation.explain_dialog(source, self.pid or session.active_project_id(),
                                           assistant_memory.memory_of_test(tab['draft']))

    # ------------------------------------------------------------------ the AI model working on the bench (AI-7)

    def open_assistant(self):
        """The conversation with the model about the open request: it reads, proposes, and the person decides."""
        bench_assistant.assistant_dialog(self._assistant_state, self._apply_assistant_change, self._send_for_assistant,
                                         self._import_for_assistant, self._keep_for_assistant,
                                         self.pid or session.active_project_id(),
                                         assistant_memory.memory_of_test(self.tab['draft']))

    def _assistant_state(self):
        tab = self.tab
        draft = tab['draft']
        request = drafts.request_of(draft)
        result = tab['result']
        return {'component_id': draft.get('module_id'),
                'request': {**{k: request[k] for k in ('name', 'method', 'query', 'headers', 'body', 'path_params',
                                                       'assertions')}, 'url': draft.get('url') or ''},
                'answer': None if not result or result.get('status') == 'error'
                else {k: result.get(k) for k in ('http_status', 'duration_ms', 'headers', 'body')},
                'documentation': draft.get('docs') or ''}

    def _apply_assistant_change(self, change):
        """One change the model proposed and the person ticked, applied to the open request; says what it did."""
        draft = self.tab['draft']
        if change['tool'] == 'add_assertions':
            fresh = [rule for rule in change['rules'] if rule not in draft['assertions']]
            draft['assertions'] = draft['assertions'] + fresh
            done = f'{len(fresh)} regla(s) agregada(s)'
        else:
            for key in ('name', 'method', 'url'):
                if key in change:
                    draft[key] = change[key]
            if 'body' in change:
                draft['body'] = change['body'] or ''
            for key in ('query', 'headers'):
                if key in change:
                    draft[key] = _merge_rows(draft[key], change[key])
            if 'path_params' in change:
                draft['path_params'] = {**{k: v for k, v in (draft.get('path_params') or {}).items()
                                           if change['path_params'].get(k, v) is not None},
                                        **{k: str(v) for k, v in change['path_params'].items() if v is not None}}
            done = 'petición cambiada (' + ', '.join(k for k in change if k != 'tool') + ')'
        self.request_view.refresh()
        self.chips_view.refresh()
        return done

    async def _send_for_assistant(self):
        """Sends the open request as «Enviar» does (the person confirmed) and says what came back, for the model."""
        await self.send()
        result = self.tab['result'] or {}
        if result.get('status') == 'error':
            return f'No hubo respuesta: {result.get("error")}'
        checks = result.get('assertions') or []
        failed = [c for c in checks if not c.get('passed')]
        return (f'Respuesta {result.get("http_status")} en {result.get("duration_ms")} ms; '
                + (f'{len(checks) - len(failed)} de {len(checks)} reglas pasaron.' if checks else 'sin reglas.'))

    async def _keep_for_assistant(self, change):
        """Keeps the open request in the collection the model named, as the person confirmed; says what it did."""
        return collections_view.keep_for_assistant(self, self.tab, change)

    async def _import_for_assistant(self, change):
        """Downloads the contract the model named and imports it into that component, as the components screen does
        (the person confirmed); says what it did, for the model."""
        pid = self.pid or session.active_project_id()
        fetched = await run.io_bound(session.in_background('test_items.components.contract.fetch',
                                                           {'url': change['url']}))
        asked = change.get('tags') or []
        tags = [tag for tag in asked if tag in fetched['tags']]
        if asked and not tags:
            raise ValueError('El contrato no declara ninguna de las etiquetas pedidas ('
                             + (', '.join(fetched['tags']) or 'no declara etiquetas') + ')')
        done = await run.io_bound(session.in_background(
            'test_items.components.contract.attach',
            {'test_item_id': change['component_id'], 'raw': fetched['raw'], 'source_url': fetched['source_url'],
             'tags': tags}, project_id=pid))
        count = len(done['item']['definition'].get('operations') or [])
        environment = done.get('environment')
        return (f'«{done["item"]["name"]}» ahora tiene {count} operación(es) desde {fetched["source_url"]}'
                + (f' (solo {", ".join(tags)})' if tags else '')
                + (f'; ligó el ambiente «{environment["name"]}»' if environment else '') + '.')

    def _explore(self, kind, draft, response, summary, project_id):
        """Records a try that does not count in the person's own history; answers the record's id."""
        request = copy.deepcopy({k: v for k, v in draft.items() if k != 'source'})
        return session.invoke('exploration.records.add', {'kind': kind, 'request': request, 'response': response,
                                                         'summary': summary}, project_id=project_id)['record']['id']

    async def run_ui(self):
        tab = self.tab
        draft = tab['draft']
        if not draft.get('env_id'):
            raise ValueError('Elige el ambiente donde se ejecuta la prueba')
        counted = self.counted_id(tab)
        with ui.dialog() as busy, ui.card():
            ui.spinner(size='lg')
            ui.label('Ejecutando en Chromium…')
        busy.open()
        try:
            ran = await run.io_bound(session.in_background(
                'execution.ui.run', {'test': drafts.browser_test_of(draft), 'implementation_id': counted},
                project_id=self.pid))
        finally:
            busy.close()
        result = ran['result']
        record_id = None
        if not ran['counted']:
            summary = {'key': f'UI {drafts.title_of(draft)}', 'name': draft.get('name') or '',
                       **{k: result.get(k) for k in ('status', 'duration_ms', 'error')}}
            record_id = self._explore('UI', draft, {'steps': result.get('steps') or []}, summary, ran['project_id'])
        tab.update(result=result, run=ran['execution'], record_id=record_id, counted=ran['counted'])
        self.response_view.refresh()
        if self.tree_mode == 'history':
            self.tree_list.refresh()
        self.inspector_view.refresh()

    async def run_composite(self):
        """Runs the saved flow or suite of the tab; it always counts, so the tab must have no unsaved changes."""
        tab = self.tab
        kind = drafts.kind_of(tab['draft'])
        saved_id = self.counted_id(tab)
        if not saved_id:
            raise ValueError(f'Guarda el {drafts.KINDS[kind].lower()} antes de ejecutarlo: lo que se ejecuta de un '
                             f'{drafts.KINDS[kind].lower()} siempre cuenta (o usa «Guardar y ejecutar»)')
        source = tab['draft'].get('source') or {}
        tab['result'] = await run_follow.run_and_follow(
            'WORKFLOW' if kind == 'flow' else 'SUITE', saved_id, drafts.title_of(tab['draft']),
            project_id=source.get('project_id') or self.pid)
        tab['counted'] = True
        self.response_view.refresh()

    async def save_and_run(self):
        self.save()
        await self.run_composite()

    async def try_tab(self):
        kind = drafts.kind_of(self.tab['draft'])
        if kind in drafts.COMPOSITES:
            await self.run_composite()
        elif kind == 'ui':
            await self.run_ui()
        elif kind == 'api':
            await self.send()      # a conversation is sent from its own message box

    async def probe(self):
        tab = self.tab
        tab['conn'] = await run.io_bound(session.in_background(
            'execution.requests.connectivity', {'request': drafts.request_of(tab['draft'])}, project_id=self.pid))
        tab['resp_tab'] = 'Conectividad'
        self.response_view.refresh()

    def show_code(self):
        """«</>»: the request as code in the language chosen (the last one is remembered)."""
        draft = self.tab['draft']
        language, remember = remembered('workbench_code_language', 'curl')

        def generate(chosen):
            return session.invoke('execution.requests.code', {'request': drafts.request_of(draft), 'language': chosen,
                                                              'collection_id': _collection_of(draft)},
                                  project_id=self.pid)
        found = generate(language)
        with ui.dialog() as dialog, ui.card().classes('w-[820px] max-w-full'):
            with ui.row().classes('w-full items-center gap-2 no-wrap'):
                ui.label('Código de la petición').classes('text-lg font-semibold grow')
                picker = ui.select(found['languages'], value=found['language'])                     .props('outlined dense options-dense').classes('w-60').mark('wb-code-language')
            ui.label('Como la enviaría el banco: con sus variables y su autenticación. Los secretos nunca van en el '
                     'código: se leen de variables de entorno.').classes('text-xs text-gray-500')
            state = {'code': found['code']}

            @ui.refreshable
            def view():
                ui.code(state['code'], language=state['highlight']).classes('w-full text-xs')                     .style('max-height:60vh;overflow:auto').mark('wb-code')
            state['highlight'] = found['highlight']
            view()

            def change(e):
                again = generate(e.value)
                remember(e.value)
                state.update(code=again['code'], highlight=again['highlight'])
                view.refresh()
            picker.on_value_change(lambda e: guard(lambda: change(e))())

            def copy():
                ui.clipboard.write(state['code'])
                ui.notify('Código copiado', type='positive')
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('Cerrar', on_click=dialog.close).props('flat')
                ui.button('Copiar', icon='content_copy', on_click=copy).props('color=primary').mark('wb-code-copy')
        dialog.open()

    def save(self, as_new=False, destination=None):
        """Direct save (P13): updates what the tab came from. A tab never saved (or «Guardar como nuevo») asks only
        where — a test of the project, or a collection (E6.2b-2f) —; flows and suites are always the project's.
        `destination='test'` creates the test without asking."""
        tab = self.tab
        draft = tab['draft']
        source = draft.get('source') or {}
        kind = drafts.kind_of(draft)
        if source.get('type') == 'collection_item' and not as_new:
            collections_view.save_item(self, tab)
            return
        editing = drafts.is_test(source) and not as_new
        if not editing and kind not in drafts.COMPOSITES and destination is None:
            collections_view.destination_dialog(self)
            return
        project_id = source.get('project_id') if editing else self.pid
        if not project_id:
            raise ValueError('Elige un proyecto activo para guardar')
        if kind in drafts.COMPOSITES:
            self._save_composite(tab, kind, project_id, source if editing else None)
            return
        parts = session.invoke('execution.requests.implementation_parts', drafts.parts_input(draft),
                              project_id=project_id)
        attributes = copy.deepcopy(source.get('attributes') or {}) if editing else {}
        attributes.update(parts.pop('attributes', None) or {})     # what the kind keeps besides its steps
        attributes.pop('module_id', None)
        if draft.get('module_id'):
            attributes['module_id'] = draft['module_id']
        attributes.pop('docs', None)
        if (draft.get('docs') or '').strip():      # its documentation, in Markdown (WB-18)
            attributes['docs'] = draft['docs']
        if editing:
            current = session.invoke('materialization.implementations.get', {'implementation_id': source['id']},
                                    project_id=project_id)['implementation']
            if str(current['updated_at']) != source.get('updated_at'):
                raise ValueError('Otra persona cambió esta petición mientras la editabas: ábrela de nuevo desde el '
                                 'árbol y vuelve a aplicar tus cambios (o guárdala como nueva).')
            for step, kept in zip(parts['steps'], source.get('step_ids') or [source.get('step_id')]):
                if kept:
                    step['id'] = kept       # a step keeps its identity while it is edited
            saved = session.invoke('materialization.implementations.update',
                                  {'implementation_id': source['id'], **parts, 'attributes': attributes},
                                  project_id=project_id)['implementation']
        else:
            saved = session.invoke('materialization.implementations.create', {**parts, 'attributes': attributes},
                                  project_id=project_id)['implementation']
        draft['source'] = drafts.from_implementation(saved)['source']
        if not draft.get('name'):
            draft['name'] = saved['title']
        tab['clean'] = drafts.fingerprint(draft)
        if editing and saved['version'] == source.get('version'):
            # nothing changed: the domain keeps the version (Guardar or Ctrl+S on an unchanged test)
            ui.notify(f'Sin cambios: «{saved["title"]}» sigue en la v{saved["version"]}', type='info')
        else:
            ui.notify(f'«{saved["title"]}» {"guardada" if editing else "guardada en «" + self.projects.get(project_id, "") + "»"}'
                      f' · v{saved["version"]}', type='positive')
        self.tree_list.refresh()
        self._redraw()

    def _save_composite(self, tab, kind, project_id, source):
        draft = tab['draft']
        family, key = ('materialization.workflows', 'workflow') if kind == 'flow' else ('test_design.suites', 'suite')
        payload = drafts.workflow_of(draft) if kind == 'flow' else drafts.suite_of(draft)
        if source:
            current = session.invoke(f'{family}.get', {f'{key}_id': source['id']}, project_id=project_id)[key]
            if str(current['updated_at']) != source.get('updated_at'):   # someone else changed it meanwhile
                raise ValueError(f'Otra persona cambió este {drafts.KINDS[kind].lower()} mientras lo editabas: ábrelo '
                                 'de nuevo desde el árbol y vuelve a aplicar tus cambios (o guárdalo como nuevo).')
            for step, kept in zip(payload.get('steps') or [], current.get('steps') or []):
                step['id'] = kept['id']     # a step keeps its identity while it is edited
            found = session.invoke(f'{family}.update', {f'{key}_id': source['id'], **payload},
                                  project_id=project_id)[key]
        else:
            found = session.invoke(f'{family}.create', payload, project_id=project_id)[key]
        fresh = drafts.from_workflow(found) if kind == 'flow' else drafts.from_suite(found)
        draft['source'] = fresh['source']
        tab['clean'] = drafts.fingerprint(draft)
        if source and found['version'] == source.get('version'):
            ui.notify(f'Sin cambios: «{found["title"]}» sigue en la v{found["version"]}', type='info')
        else:
            ui.notify(f'«{found["title"]}» guardado · v{found["version"]}', type='positive')
        self.tree_list.refresh()
        self._redraw()

    def delete(self):
        source = self.tab['draft'].get('source') or {}
        kind = drafts.kind_of(self.tab['draft'])
        capability, key = {'flow': ('materialization.workflows.delete', 'workflow_id'),
                           'suite': ('test_design.suites.delete', 'suite_id')}.get(
            kind, ('materialization.implementations.delete', 'implementation_id'))

        def remove():
            session.invoke(capability, {key: source['id']}, project_id=source['project_id'])
            self.tab['draft']['source'] = None
            self.tab['clean'] = None
            ui.notify('Eliminada: la pestaña queda abierta, sin guardar', type='positive')
            self.tree_list.refresh()
            self._redraw()
        confirm(f'Se elimina «{drafts.title_of(self.tab["draft"])}» del proyecto. Su historial de ejecuciones se conserva.',
                guard(remove), 'Eliminar')

    def _key(self, event):
        if event.action.keydown and event.key.enter and event.modifiers.ctrl:
            return guard(self.try_tab)()
        if event.action.keydown and (event.modifiers.ctrl or event.modifiers.meta) and event.key.code == 'KeyS':
            return guard(self.save)()
        if event.action.keydown and (event.modifiers.ctrl or event.modifiers.meta) and event.key.code == 'KeyK':
            return search_view.search_dialog(self)
        if event.action.keydown and (event.modifiers.ctrl or event.modifiers.meta) and event.key.code == 'KeyE':
            # the environment of the tab, its list open to choose with the keyboard
            return ui.run_javascript('const s = document.querySelector(".wb-env-select .q-field__control");'
                                     ' if (s) { s.click(); s.focus(); }')
        if event.action.keydown and event.modifiers.alt and event.key.code == 'KeyN':
            return self.new_tab()
        if event.action.keydown and event.modifiers.alt and event.key.code == 'KeyW':
            return self.close_tab(self.active)

    def toggle_pin(self, tab_id):
        tab = next(t for t in self.tabs if t['id'] == tab_id)
        tab['pinned'] = not tab.get('pinned')
        self.persist()
        self.strip_view.refresh()

    def _draw_redirects(self, result):
        """Redirects are never silent: the hops that were followed, or the one that was not. Nor is a TLS left
        unverified."""
        if result.get('tls_unverified'):
            with ui.row().classes('mx-3 mt-2 px-3 py-1 items-center gap-2 no-wrap rounded').style(
                    'background:var(--ltw-danger-soft);border:1px solid #ef4444').mark('wb-tls-warning'):
                ui.icon('gpp_maybe', color='negative', size='sm')
                ui.label('TLS sin verificar: no se comprobó el certificado del servidor').classes('text-sm text-red-800')
        hops = result.get('redirects') or []
        if hops:
            with ui.column().classes('mx-3 mt-2 px-3 py-2 gap-1 rounded').style(
                    'background:var(--ltw-warning-soft);border:1px solid #f59e0b').mark('wb-redirects'):
                with ui.row().classes('items-center gap-2 no-wrap'):
                    ui.icon('alt_route', color='amber-9', size='sm')
                    ui.label(f'Se siguieron {len(hops)} redirección(es): la respuesta y las pruebas son las del '
                             'destino final').classes('text-sm font-medium text-amber-900')
                for index, hop in enumerate(hops, 1):
                    with ui.row().classes('items-center gap-2 no-wrap pl-7 text-xs font-mono'):
                        ui.label(f'{index}.').classes('text-gray-500')
                        header.method_tag(hop.get('method'))
                        ui.label(hop.get('url', '')).classes('truncate')
                        ui.label(f'→ {hop.get("status")} →').classes('text-amber-800 font-semibold shrink-0')
                        ui.label(hop.get('location', '')).classes('truncate')
                ui.label(f'Destino final: {result.get("final_url")}').classes('text-xs font-mono pl-7 text-gray-700')
            return
        status = result.get('http_status') or 0
        location = next((v for k, v in (result.get('headers') or {}).items() if k.lower() == 'location'), '')
        if 300 <= status < 400 and location:
            with ui.row().classes('mx-3 mt-2 items-center gap-2 no-wrap text-xs').mark('wb-redirect-not-followed'):
                ui.icon('info', color='grey-7', size='xs')
                ui.label(f'Redirección no seguida → {location}. Para seguirla: » Ajustes → «Seguir redirecciones».') \
                    .classes('text-gray-600')

    def _draw_body_viewer(self, tab, body, parsed, headers=None):
        """The body with line numbers and folding (or as a tree), and a JSONPath filter — the same paths as the
        rules in «Pruebas»; an HTML page can also be seen as a page (isolated: nothing of it runs). Copy it, or save
        it as a file of its kind."""
        kind = _content_kind(headers or {}, body, parsed)
        views = ['Texto', 'Árbol'] if kind == 'json' else ['Texto', 'Vista previa'] if kind == 'html' else ['Texto']
        if tab['view'] not in views:
            tab['view'] = 'Texto'

        @ui.refreshable
        def shown():
            query = (tab.get('resp_filter') or '').strip()
            content = drafts.pretty(body) if parsed is not None else body
            if query and parsed is not None:
                found = session.invoke('execution.responses.query', {'body': body, 'path': query}, project_id=self.pid)
                if not found['found']:
                    ui.label(found.get('problem') or 'Sin resultado').classes('text-sm text-amber-700') \
                        .mark('wb-resp-filter-none')
                    return
                content = json.dumps(found['value'], indent=2, ensure_ascii=False)
            if tab['view'] == 'Árbol' and parsed is not None:
                value = json.loads(content)
                ui.json_editor({'content': {'json': value}, 'readOnly': True}).classes('w-full')
                return
            if tab['view'] == 'Vista previa':
                # sandbox without allow-scripts: the page is drawn, nothing of it runs, it reaches nothing of ours
                frame = ui.element('iframe').classes('w-full') \
                    .style(f'height:60vh;border:1px solid {BORDER};background:white').mark('wb-resp-preview')
                frame._props.update(sandbox='', srcdoc=body)
                frame.update()
                return
            ui.codemirror(content[:200000] or '(vacío)', language={'json': 'JSON', 'html': 'HTML', 'xml': 'XML'}.get(kind),
                          line_wrapping=True).classes('w-full').style('border:1px solid ' + BORDER) \
                .props('readonly').mark('wb-resp-body').disable()

        def copy():
            ui.clipboard.write(drafts.pretty(body) if parsed is not None else body)
            ui.notify('Cuerpo copiado', type='positive')

        def save():
            name = re.sub(r'[\\/:*?"<>|]+', '-', drafts.title_of(tab['draft'])).strip() or 'respuesta'
            ui.download((drafts.pretty(body) if parsed is not None else body).encode('utf-8'),
                        f'{name}.{_EXTENSIONS.get(kind, "txt")}')
        with ui.row().classes('w-full items-center gap-2 no-wrap'):
            if len(views) > 1:
                ui.toggle(views, value=tab['view'], on_change=lambda e: (
                    tab.__setitem__('view', e.value), shown.refresh())).props('dense no-caps').mark('wb-resp-view')
            if parsed is not None:
                ui.input(placeholder='Filtrar con JSONPath: $.items[0].name  ·  $.items[*].id', value=tab.get('resp_filter') or '') \
                    .props('dense outlined clearable').classes('grow font-mono text-sm').mark('wb-resp-filter') \
                    .on_value_change(lambda e: (tab.__setitem__('resp_filter', e.value or ''), shown.refresh())) \
                    .tooltip('Muestra solo esa parte de la respuesta; las mismas rutas que usan las pruebas')
            else:
                ui.space()
            ui.button(icon='content_copy', on_click=copy).props('flat round dense size=sm color=grey-8') \
                .tooltip('Copiar el cuerpo').mark('wb-resp-copy')
            ui.button(icon='download', on_click=save).props('flat round dense size=sm color=grey-8') \
                .tooltip(f'Guardar como .{_EXTENSIONS.get(kind, "txt")}').mark('wb-resp-save')
        shown()

    def _draw_response_headers(self, headers: dict):
        """The headers received, as a compact table with a filter; one or all can be copied."""
        line = f'1px solid {BORDER}'
        state = {'filter': ''}

        @ui.refreshable
        def rows():
            wanted = state['filter'].strip().lower()
            found = [(k, v) for k, v in headers.items() if not wanted or wanted in k.lower() or wanted in str(v).lower()]
            if not found:
                ui.label('Ningún header coincide.' if headers else 'La respuesta no trae headers.') \
                    .classes('text-sm text-gray-500')
                return
            with ui.element('div').classes('w-full').style(f'border:{line};border-radius:6px;overflow:hidden') \
                    .mark('wb-resp-headers'):
                with ui.row().classes('w-full items-center no-wrap gap-0 text-xs font-medium text-gray-600') \
                        .style(f'background:var(--ltw-surface-muted);min-height:28px;border-bottom:{line}'):
                    ui.label('Nombre').classes('px-2').style('width:35%')
                    ui.label('Valor').classes('px-2 grow').style(f'border-left:{line}')
                    ui.element('div').style('width:32px')
                for index, (key, value) in enumerate(found):
                    with ui.row().classes('w-full items-start no-wrap gap-0 wb-header-row') \
                            .style(f'border-bottom:{line}' if index < len(found) - 1 else ''):
                        ui.label(key).classes('px-2 py-1 font-mono text-xs font-medium break-all').style('width:35%')
                        ui.label(str(value)).classes('px-2 py-1 grow font-mono text-xs text-gray-700 break-all') \
                            .style(f'border-left:{line}')
                        with ui.element('div').classes('flex justify-center').style('width:32px'):
                            ui.button(icon='content_copy', on_click=lambda _, k=key, v=value: (
                                ui.clipboard.write(f'{k}: {v}'), ui.notify(f'Copiado: {k}', type='positive'))) \
                                .props('flat round dense size=xs color=grey').tooltip('Copiar')

        def copy_all():
            ui.clipboard.write('\n'.join(f'{k}: {v}' for k, v in headers.items()))
            ui.notify(f'{len(headers)} headers copiados', type='positive')
        with ui.row().classes('w-full items-center gap-2 no-wrap'):
            ui.input(placeholder='Filtrar headers', on_change=lambda e: (state.__setitem__('filter', e.value or ''),
                                                                        rows.refresh())) \
                .props('dense outlined clearable').classes('grow text-sm').mark('wb-resp-headers-filter')
            ui.button('Copiar todos', icon='content_copy', on_click=copy_all) \
                .props('flat dense size=sm no-caps color=grey-8').mark('wb-resp-headers-copy')
        rows()

    def layout_toggle(self):
        """Request and result side by side, or one above the other (remembered per person)."""
        def toggle():
            self.side_by_side = not self.side_by_side
            self._set_side_by_side(self.side_by_side)
            self.editor_view.refresh()
        ui.button(icon='view_agenda' if self.side_by_side else 'vertical_split', on_click=toggle) \
            .props('flat round dense').mark('wb-layout') \
            .tooltip('Resultado debajo' if self.side_by_side else 'Resultado al lado')

    def result_split(self, before, after, stacked_share):
        """What the editor configures and its result: side by side or stacked, as the person chose."""
        side = self.side_by_side
        with ui.splitter(horizontal=not side, value=50 if side else stacked_share, limits=(15, 85)) \
                .classes('w-full grow').style('min-height:0').mark('wb-result-split') as split:
            with split.before:
                with ui.column().classes('w-full no-wrap gap-0').style('height:100%;overflow:auto'):
                    before()
            with split.after:
                with ui.column().classes('w-full no-wrap gap-0').style(
                        'height:100%;overflow:auto' + (f';border-left:1px solid {BORDER}' if side else '')):
                    after()

    def toggle_wrap(self):
        self.tabs_wrapped = not self.tabs_wrapped
        self._set_tabs_wrapped(self.tabs_wrapped)
        self.strip_view.refresh()

    # ------------------------------------------------------------------ build

    def build(self, item='', prefill=None):
        self.strip_view = ui.refreshable(self._draw_strip)
        self.editor_view = ui.refreshable(self._draw_editor)
        self.inspector_view = ui.refreshable(self._draw_inspector)
        self.tree_list = ui.refreshable(self._draw_tree_list)
        self.response_view = ui.refreshable(self._draw_response)
        self.request_view = ui.refreshable(self._draw_request)
        self.chips_view = ui.refreshable(self._draw_chips)
        self.source_view = ui.refreshable(self._draw_source)
        left, set_left = remembered('workbench_left', 20)
        right, set_right = remembered('workbench_right', 72)
        self._inspector_width = right

        def on_right_change(e):
            # Never remember the width forced by collapsing: the next visit would open the inspector too narrow.
            if not self.inspector_collapsed and e.value:
                self._inspector_width = e.value
                set_right(e.value)
        ui.keyboard(on_key=self._key, ignore=[])
        # Ctrl+S saves the tab: the browser's own «save page» must not open over it.
        ui.add_body_html('<script>document.addEventListener("keydown", e => { if (((e.ctrlKey || e.metaKey) && '
                         '(e.code === "KeyS" || e.code === "KeyK" || e.code === "KeyE")) || (e.altKey && (e.code === "KeyN" || e.code === "KeyW"))) '
                         'e.preventDefault(); });</script>')
        # «?» outside a text field: the help of the shortcuts (in a field it is a character like any other)
        ui.add_body_html('<script>document.addEventListener("keydown", e => { const t = e.target; '
                         'const typing = t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)); '
                         'if (e.key === "?" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); '
                         'emitEvent("wb-shortcuts"); } });</script>')
        ui.on('wb-shortcuts', lambda: shortcuts_dialog())
        highlighted_input.install()     # the variables of the address, coloured inside it (WB-22)
        ui.add_css(TAB_CSS)
        with ui.element('div').classes('w-full').style('height: calc(100vh - 50px)'):
            with ui.splitter(value=left, limits=(12, 35), on_change=lambda e: set_left(e.value)) \
                    .classes('w-full').style('height:100%') as outer:
                with outer.before:
                    with ui.element('div').classes('layout-pane'):
                        self._draw_tree()
                with outer.after:
                    with ui.splitter(value=COLLAPSED_SPLIT if self.inspector_collapsed else right, limits=(45, COLLAPSED_SPLIT),
                                     on_change=on_right_change) \
                            .classes('w-full').style('height:100%') as inner:
                        self.inner_split = inner
                        with inner.before:
                            with ui.column().classes('w-full no-wrap gap-0 ltw-capture-pane').style('height:100%'):
                                # The tabs and the active tab's actions share one line; each editor draws its
                                # actions in `toolbar_slot` (see _draw_editor).
                                with ui.row().classes('w-full items-start no-wrap gap-0') \
                                        .style(f'border-bottom:1px solid {BORDER}'):
                                    with ui.element('div').style('flex:1 1 0;min-width:0'):
                                        self.strip_view()
                                    self.toolbar_slot = ui.row().classes('items-center gap-0 no-wrap shrink-0 px-2 pt-1') \
                                        .mark('wb-toolbar')
                                with ui.column().classes('w-full grow no-wrap gap-0').style('min-height:0'):
                                    self.editor_view()
                        with inner.after:
                            with ui.element('div').classes('w-full').style('height:100%;overflow:hidden'):
                                self.inspector_view()
        ui.timer(2.0, self._tick)
        if item:
            self.open_implementation_id(item)
        elif prefill:
            kind, values = prefill
            if kind == 'flow':
                self.open_saved_composite('flow', values)
            elif kind == 'suite':
                self.open_saved_composite('suite', values)
            elif kind == 'new':
                self.new_tab(values)
            else:
                self.open_tab(self._prefilled_ui(*values) if kind == 'ui' else self._prefilled(*values))
        if item or prefill:      # what the link asked for is open now: a reload must not open it again
            ui.navigate.history.replace(ROUTE + (f'?focus={self.focus}' if self.focus else ''))

    # ------------------------------------------------------------------ left: tree and history

    def _draw_tree(self):
        def set_mode(value):
            self.tree_mode = value
            self._set_tree_mode(value)
            self.tree_list.refresh()
        with ui.column().classes('wb-tree w-full gap-1 p-2 no-wrap'):
            with ui.row().classes('w-full items-center gap-1 no-wrap'):
                if self.focus in FOCUS_LABELS:      # several kinds: the selector already says which
                    badge(FOCUS_LABELS[self.focus][0], 'primary', classes='text-xs').mark('wb-focus')
                ui.space()
                # one kind, several or all (WB-21): the view changes when the list closes, not on every click
                chosen = {'value': list(self.kinds) if self.focus else []}
                ui.select({k: VIEW_OPTIONS[k] for k in SINGLE_KINDS}, multiple=True, value=chosen['value'],
                          on_change=lambda e: chosen.__setitem__('value', [e.value] if isinstance(e.value, str)
                                                                  else list(e.value or []))) \
                    .props(f'dense borderless options-dense display-value="{focus_label(self.focus)}"') \
                    .classes('text-sm').mark('wb-view') \
                    .tooltip('Qué tipos ves: uno, varios o ninguno (el banco completo, con flujos y suites)') \
                    .on('popup-hide', lambda: self.switch_view(','.join(chosen['value'])))
            ui.toggle({'saved': 'Pruebas', 'collections': 'Colecciones', 'history': 'Historial'}, value=self.tree_mode,
                      on_change=lambda e: set_mode(e.value)).props('dense no-caps spread').classes('w-full') \
                .mark('wb-tree-mode')
            with ui.row().classes('w-full items-center gap-1 no-wrap'):
                ui.input(placeholder='Filtrar').props('outlined dense clearable').classes('grow').mark('wb-search') \
                    .on_value_change(lambda e: (setattr(self, 'query', e.value or ''), self.tree_list.refresh()))
                ui.button(icon='search', on_click=lambda: search_view.search_dialog(self)) \
                    .props('flat round dense size=sm color=primary') \
                    .tooltip('Buscar en todo: pruebas, flujos, suites, colecciones e historial (Ctrl+K)') \
                    .mark('wb-search-all')
            self.tree_list()

    def _draw_tree_list(self):
        if self.tree_mode == 'history':
            self._draw_history()
        elif self.tree_mode == 'collections':
            collections_view.draw_tree(self)
        else:
            self._draw_saved()

    def _draw_saved(self):
        if not self.pid:
            ui.label('Sin proyecto activo: elige uno para ver lo guardado. Puedes enviar peticiones igual; quedan en '
                     'tu historial.').classes('text-gray-500 text-sm')
            return
        query = self.query.strip().lower()
        kinds = {KIND_OF_STEP[k] for k in self.kinds}
        implementations = [i for i in session.invoke('materialization.implementations.list', {'standalone': True},
                                                     project_id=self.pid)['implementations']
                           if i['kind'] in kinds and (not query or query in i['title'].lower())]
        flows = [] if self.focus else \
            [w for w in session.invoke('materialization.workflows.list', {}, project_id=self.pid)['workflows']
             if not query or query in w['title'].lower()]
        if any(i['kind'] == 'HTTP' for i in implementations):
            with ui.row().classes('w-full items-center no-wrap'):
                ui.space()
                with ui.button(icon='ios_share').props('flat round dense size=sm color=primary') \
                        .tooltip('Exportar las pruebas API a Postman o Bruno').mark('wb-tests-export'):
                    with ui.menu().props('auto-close'):
                        for fmt, label in collections_view.CLIENTS:
                            ui.menu_item(f'Exportar las pruebas API a {label}', on_click=lambda _, f=fmt: guard(
                                lambda: collections_view.export_client(
                                    'materialization.implementations.export_client', {'format': f}, self.pid))()) \
                                .mark(f'wb-tests-export-{fmt}')
        modules = self.modules(self.pid)
        groups = {}
        for implementation in implementations:
            module_id = (implementation.get('attributes') or {}).get('module_id')
            groups.setdefault(modules.get(module_id, NO_MODULE) if module_id else NO_MODULE, []).append(implementation)
        open_ids = {(t['draft'].get('source') or {}).get('id') for t in self.tabs}
        active_id = (self.tab['draft'].get('source') or {}).get('id')
        for name in sorted(groups, key=lambda n: (n == NO_MODULE, n.lower())):
            with ui.expansion(f'{name} ({len(groups[name])})', icon='folder', value=True) \
                    .props('dense header-class="text-xs text-gray-600 px-1"').classes('w-full').mark('wb-tree-group'):
                for implementation in sorted(groups[name], key=lambda i: i['title'].lower()):
                    self._saved_row(implementation, implementation['id'] in open_ids, implementation['id'] == active_id)
        if not implementations and not flows:
            ui.label('Nada guardado todavía: prueba algo y pulsa «Guardar».').classes('text-gray-500 text-sm')
        suites = [] if self.focus else \
            [x for x in session.invoke('test_design.suites.list', {}, project_id=self.pid)['suites']
             if not query or query in x['title'].lower()]
        composing = drafts.kind_of(self.tab['draft']) in drafts.COMPOSITES
        for label, icon, items, kind in (('Flujos', 'account_tree', flows, 'flow'),
                                         ('Suites', 'folder_special', suites, 'suite')):
            if not items:
                continue
            with ui.expansion(f'{label} ({len(items)})', icon=icon, value=True) \
                    .props('dense header-class="text-xs text-gray-600 px-1"').classes('w-full'):
                for item in items:
                    row = ui.row().classes('wb-tree-row items-center w-full no-wrap gap-1 cursor-pointer px-1 rounded '
                                           'hover:bg-gray-100' + (' bg-blue-50' if item['id'] == active_id else '')) \
                        .mark(f'wb-tree-{kind}')
                    row.on('click', lambda _, k=kind, i=item['id']: guard(lambda: self.open_saved_composite(k, i))())
                    with row:
                        ui.icon('playlist_play' if kind == 'flow' else 'folder_special', color='primary', size='sm')
                        ui.label(item['title']).classes('text-sm grow truncate')
                        if composing and kind == 'flow' and drafts.kind_of(self.tab['draft']) == 'suite':
                            ui.button(icon='add').props('flat round dense size=xs color=primary') \
                                .on('click.stop', lambda _, x=item: guard(lambda: self.add_to_composite('workflow', x))()) \
                                .tooltip('Agregar a la suite abierta').mark('wb-tree-add')

    def _saved_row(self, implementation, is_open, is_active):
        row = ui.row().classes('wb-tree-row items-center w-full no-wrap gap-1 cursor-pointer px-1 rounded hover:bg-gray-100'
                               + (' bg-blue-50' if is_active else '')).mark(f'wb-saved-{implementation["id"]}')
        row.on('click', lambda _, i=implementation: guard(lambda: self.open_implementation(i))())
        kind = implementation['kind']
        with row:
            if kind in KIND_ICONS:
                header.kind_tag(KIND_ICONS[kind])
            else:
                technical = (implementation.get('steps') or [{}])[0].get('technical') or {}
                header.method_tag(technical.get('method', 'GET'))
            ui.label(implementation['title']).classes('text-sm grow truncate' + (' font-medium' if is_open else ''))
            if implementation.get('specification_id'):
                ui.icon('link', size='xs', color='grey').tooltip('Implementa un caso de prueba')
            composing = drafts.kind_of(self.tab['draft'])
            if (composing == 'flow' and kind in ('HTTP', 'UI')) or (composing == 'suite' and kind == 'HTTP'):
                ui.button(icon='add').props('flat round dense size=xs color=primary') \
                    .on('click.stop', lambda _, x=implementation: guard(lambda: self.add_to_composite('implementation', x))()) \
                    .tooltip('Agregar al flujo o a la suite abierta').mark('wb-tree-add')

    def _draw_history(self):
        single = KIND_OF_STEP[self.kinds[0]] if self.focus and len(self.kinds) == 1 else None
        records = session.invoke('exploration.records.list', {'query': self.query[:255], 'limit': 200, 'kind': single},
                                project_id=self.pid)['records']
        if self.focus:      # several kinds: only theirs
            records = [r for r in records if r.get('kind') in {KIND_OF_STEP[k] for k in self.kinds}]
        if not records:
            ui.label('Aquí aparecerán tus peticiones (solo las ves tú).').classes('text-gray-500 text-sm p-2')
            return
        selected = self.tab['record_id']
        last = None
        for record in records:
            label = _day_label(record['occurred_at'])
            if label != last:
                ui.label(label).classes('text-xs text-gray-500 uppercase mt-2')
                last = label
            summary = record['summary'] or {}
            path, target = _short_target(summary.get('key'))
            row = ui.row().classes('wb-tree-row items-center w-full no-wrap gap-1 cursor-pointer px-1 rounded hover:bg-gray-100'
                                   + (' bg-blue-50' if selected == record['id'] else '')).mark('wb-history-item')
            row.on('click', lambda _, r=record: guard(lambda: self.open_record(r))())
            is_ui = record.get('kind') == 'UI'
            is_chat = record.get('kind') == 'CONVERSATION'
            with row:
                if is_ui or is_chat:
                    header.kind_tag('forum' if is_chat else 'web')
                else:
                    header.method_tag((record['request'] or {}).get('method'))
                with ui.column().classes('gap-0 grow').style('min-width:0'):
                    if is_chat:
                        ui.label(summary.get('name') or 'Conversación').classes('text-sm truncate').style('max-width:100%')
                        ui.label((summary.get('message') or '')[:80] + ('' if record['project_id'] else ' · suelta')) \
                            .classes('text-xs text-gray-500 truncate').style('max-width:100%')
                    elif is_ui:
                        ui.label(summary.get('name') or 'Prueba UI').classes('text-sm truncate').style('max-width:100%')
                        ui.label(f'{len((record["request"] or {}).get("steps") or [])} paso(s)'
                                 + ('' if record['project_id'] else ' · suelta')).classes('text-xs text-gray-500')
                    else:
                        ui.label(summary.get('name') or path).classes('text-sm truncate').style('max-width:100%')
                        ui.label((path if summary.get('name') else target) + ('' if record['project_id'] else ' · suelta')) \
                            .classes('text-xs text-gray-500 truncate').style('max-width:100%')
                if is_ui:
                    ui_editor.status_badge(summary.get('status'))
                else:
                    _status_chip(summary.get('http_status'), summary.get('status') == 'error')
                ui.button(icon='bookmark_add').props('flat round dense size=sm color=grey') \
                    .on('click.stop', lambda _, r=record: guard(lambda: collections_view.add_record(self, r))()) \
                    .tooltip('Agregar a una colección').mark('wb-history-keep')
                ui.button(icon='star' if record['starred'] else 'star_border',
                          color='amber' if record['starred'] else 'grey').props('flat round dense size=sm') \
                    .on('click.stop', lambda _, r=record: guard(lambda: self._star(r))())
        ui.button('Limpiar historial', icon='delete_sweep', on_click=lambda: confirm(
            'Se borran tus peticiones del historial de este proyecto y las sueltas (las marcadas con estrella se '
            'conservan).', guard(self._clear), 'Limpiar')).props('flat dense size=sm color=grey')

    def _star(self, record):
        session.invoke('exploration.records.star', {'record_id': record['id'], 'starred': not record['starred']},
                      project_id=record['project_id'])
        self.tree_list.refresh()

    def _clear(self):
        removed = sum(session.invoke('exploration.records.clear', {'kind': kind}, project_id=self.pid)['removed']
                      for kind in ([KIND_OF_STEP[k] for k in self.kinds] if self.focus else [None]))
        ui.notify(f'{removed} petición(es) quitadas del historial', type='positive')
        self.tree_list.refresh()

    # ------------------------------------------------------------------ center: tabs, request and response

    def _draw_strip(self):
        """The open tabs (favorites first) with ‹ › to scroll them, or wrapped on several lines to see them all;
        then «Nueva» and the wrap toggle."""
        wrapped = self.tabs_wrapped
        ordered = [t for t in self.tabs if t.get('pinned')] + [t for t in self.tabs if not t.get('pinned')]

        def scroll(by):
            ui.run_javascript(f'document.getElementById("{TABS_SCROLLER}")?.scrollBy({{left: {by}, behavior: "smooth"}})')
        with ui.row().classes('w-full items-end gap-0 no-wrap px-1 pt-1').style('min-height:38px'):
            if not wrapped:
                ui.button(icon='chevron_left', on_click=lambda: scroll(-300)).props('flat round dense size=sm color=grey') \
                    .classes('mb-1 shrink-0').mark('wb-tabs-left')
            scroller = ui.element('div').props(f'id={TABS_SCROLLER}').classes('wb-tabs').style(
                'display:flex;align-items:flex-end;flex:1 1 0;min-width:0;' +
                ('flex-wrap:wrap;row-gap:2px' if wrapped else 'overflow-x:auto;overflow-y:hidden;scrollbar-width:none'))
            with scroller:
                for tab in ordered:
                    self._draw_tab_chip(tab)
            if not wrapped:
                ui.button(icon='chevron_right', on_click=lambda: scroll(300)).props('flat round dense size=sm color=grey') \
                    .classes('mb-1 shrink-0').mark('wb-tabs-right')
            if self.focus in FOCUS_LABELS:
                ui.button(FOCUS_LABELS[self.focus][1].split(' ', 1)[0], icon='add', on_click=lambda: self.new_tab()) \
                    .props('flat dense no-caps color=primary').classes('ml-1 mb-1 shrink-0') \
                    .tooltip(FOCUS_LABELS[self.focus][1]).mark('wb-new-tab')
            else:
                with ui.button('Nueva', icon='add').props('flat dense no-caps color=primary icon-right=arrow_drop_down') \
                        .classes('ml-1 mb-1 shrink-0').mark('wb-new-tab'):
                    with ui.menu():
                        for kind, label in drafts.KINDS.items():
                            if not self.focus or kind in self.kinds:      # in a view of several kinds, theirs
                                ui.menu_item(label, on_click=lambda _, k=kind: self.new_tab(k)).mark(f'wb-new-{kind}')
            ui.button(icon='unfold_less' if wrapped else 'unfold_more', on_click=self.toggle_wrap) \
                .props('flat round dense size=sm color=grey').classes('mb-1 shrink-0').mark('wb-tabs-wrap') \
                .tooltip('Una sola fila de pestañas' if wrapped else 'Ver todas las pestañas')

    def _draw_tab_chip(self, tab):
        draft, active, pinned = tab['draft'], tab['id'] == self.active, bool(tab.get('pinned'))
        chip = ui.row().classes('wb-tab items-center gap-1 no-wrap px-2 py-1 cursor-pointer rounded-t shrink-0').style(
            'max-width:220px;' + (f'background:#fff;border:1px solid {BORDER};border-bottom-color:#fff;margin-bottom:-1px'
                                  if active else 'color:var(--ltw-text-muted)')).mark('wb-tab')
        chip.on('click', lambda _, i=tab['id']: self.focus_tab(i))
        with chip:
            ui.button(icon='star' if pinned else 'star_outline') \
                .props(f'flat round dense size=xs color={"amber-8" if pinned else "grey"}') \
                .classes('wb-star' + (' pinned' if pinned else '')) \
                .tooltip('Quitar de favoritas' if pinned else 'Favorita: aparece primero') \
                .on('click.stop', lambda _, i=tab['id']: self.toggle_pin(i)).mark('wb-tab-pin')
            if (draft.get('source') or {}).get('type') == 'collection_item':
                ui.icon('bookmark', size='xs', color='accent').tooltip('De una colección')
            if drafts.kind_of(draft) in KIND_ICONS_OF_TAB:
                ui.icon(KIND_ICONS_OF_TAB[drafts.kind_of(draft)], size='xs', color='primary')
            else:
                method = draft.get('method') or 'GET'
                ui.label(method).classes('text-xs font-semibold').style(f'color:{header.method_color(method)}')
            ui.label(drafts.title_of(draft)).classes('text-sm truncate')
            if self._dirty(tab) and drafts.is_saved(draft.get('source')):
                ui.label('●').classes('text-xs text-amber-600').tooltip('Cambios sin guardar')
            ui.button(icon='close').props('flat round dense size=xs color=grey') \
                .on('click.stop', lambda _, i=tab['id']: self.close_tab(i)).mark('wb-tab-close')

    def _draw_source(self):
        source = self.tab['draft'].get('source') or {}
        if source.get('type') == 'collection_item':
            badge('En una colección', 'accent', classes='text-xs') \
                .tooltip(f'«{source.get("collection_title")}» · ejecutarla nunca cuenta')
        elif drafts.is_saved(source):
            badge(f'Guardado · v{source.get("version")}', 'primary', classes='text-xs') \
                .tooltip('«Guardar» lo actualiza')
        elif source.get('type') == 'record':
            badge('Del historial', 'neutral', classes='text-xs').tooltip('«Guardar» la crea en el proyecto activo')
        else:
            badge('Sin guardar', 'neutral', classes='text-xs')

    def _draw_path_params(self, tab):
        """Path: one row per :name segment of the address (as Postman and Bruno), with its value."""
        draft = tab['draft']
        names = tab.get('path_names') or []
        if not names:
            return
        line = f'1px solid {BORDER}'
        ui.label('Ruta').classes('text-xs font-medium text-gray-600 mt-3')
        with ui.element('div').classes('w-full').style(f'border:{line};border-radius:6px;overflow:hidden') \
                .mark('wb-path-params'):
            for index, name in enumerate(names):
                with ui.row().classes('w-full items-center no-wrap gap-0') \
                        .style(f'border-bottom:{line}' if index < len(names) - 1 else ''):
                    ui.label(f':{name}').classes('px-2 text-sm font-mono text-gray-700').style('width:30%')
                    ui.input(placeholder='Valor (admite {{variables}})', value=(draft.get('path_params') or {}).get(name, '')) \
                        .props('borderless dense').classes('px-2 grow text-sm font-mono').style(f'border-left:{line}') \
                        .mark(f'wb-path-{name}') \
                        .on_value_change(lambda e, n=name: (draft.setdefault('path_params', {}).__setitem__(n, e.value or ''),
                                                            self.chips_view.refresh()))

    def _draw_chips(self):
        self._update_counts()      # the chips redraw on every change of params, headers, variables or address
        found = session.invoke('execution.requests.placeholders', {'request': drafts.request_of(self.tab['draft']),
                                                                   'collection_id': _collection_of(self.tab['draft'])},
                               project_id=self.pid)
        draft = self.tab['draft']
        names = found.get('path_parameters') or []
        if names != (self.tab.get('path_names') or []):
            # the :name segments of the address changed: the Path rows follow it (values of gone names are dropped)
            self.tab['path_names'] = names
            draft['path_params'] = {k: v for k, v in (draft.get('path_params') or {}).items() if k in names}
            if getattr(self, 'path_view', None):
                self.path_view.refresh()
        defined, automatic, missing = found['defined'], found['automatic'], found['missing']
        valued = {k for k, v in (draft.get('path_params') or {}).items() if str(v or '').strip()}
        # the address colours its own variables and :parameters: green has a value, grey is computed, red is missing
        highlighted_input.set_states('wb-url', {**{n: 'ok' for n in defined}, **{n: 'auto' for n in automatic},
                                                **{n: 'missing' for n in missing}},
                                     {n: 'ok' if n in valued else 'missing' for n in names})
        if not defined and not automatic and not missing:
            return
        with ui.row().classes('px-3 gap-1 items-center'):
            if defined or automatic or missing:
                ui.label('Variables:').classes('text-xs text-gray-500')
            for name in defined:
                badge('{{' + name + '}}', 'positive', classes='text-xs')
            for name in automatic:
                badge('{{' + name + '}}', 'neutral', classes='text-xs').tooltip('Se calcula sola en cada envío')
            for name in missing:
                badge('{{' + name + '}} sin valor', 'warning', classes='text-xs') \
                    .tooltip('Defínela en la pestaña Variables o en el ambiente')

    def _draw_editor(self):
        self.toolbar_slot.clear()
        if drafts.kind_of(self.tab['draft']) == 'ui':
            ui_editor.draw(self)
            return
        if drafts.kind_of(self.tab['draft']) == 'chat':
            with ui.column().classes('w-full grow no-wrap gap-0 ltw-chat-scroll').style('min-height:0;overflow:auto'):
                conversation.draw(self.context())
            return
        if drafts.kind_of(self.tab['draft']) == 'flow':
            composite_editor.draw_flow(self)
            return
        if drafts.kind_of(self.tab['draft']) == 'suite':
            composite_editor.draw_suite(self)
            return
        tab = self.tab
        draft = tab['draft']
        context = self.context()
        environments = self.environments()
        options = {'': 'URL completa', **{e['id']: f'{self.projects.get(e.get("project_id"), "sin proyecto")} · '
                                                    f'{e["name"]}' for e in environments}}
        header.name_row(draft, 'Petición sin nombre', 'http', options, status=self.source_view)
        with self.toolbar_slot:
            ui.button(icon='network_check', on_click=guard(self.probe)).props('flat round dense') \
                .tooltip('Probar conectividad de esta URL (DNS/TCP/TLS/HTTP)').mark('wb-probe')
            ui.button(icon='code', on_click=guard(self.show_code)).props('flat round dense') \
                .tooltip('Código: curl, Python, JavaScript, C#, Java, PowerShell o Go').mark('wb-code-open')
            ui.button(icon='cookie', on_click=guard(lambda: cookies_view.cookies_dialog(self))) \
                .props('flat round dense').tooltip('Cookies de este ambiente (u origen)').mark('wb-cookies-open')
            ui.button(icon='auto_awesome', on_click=guard(self.open_assistant)).props('flat round dense')                 .tooltip('Asistente de IA: mira la respuesta y los contratos y te propone cambios; tú decides')                 .mark('wb-assistant-open')
            for extension in self.extensions_for('toolbar'):
                extension.render(context)
            self.layout_toggle()

        def send_button():
            self.W['send'] = ui.button('Enviar', icon='send', on_click=guard(self.send)).props('color=primary')                 .mark('wb-send')
        url = header.request_bar(draft, 'ejemplo.com/api/recurso  ·  admite {{variables}}  ·  Ctrl+Enter para enviar',
                                 scheme_follows_env=draft, actions=send_button, highlight_key='wb-url')

        def follow(event):
            value = (event.value or '').strip().lower()
            for candidate in ('https', 'http'):
                if value.startswith(candidate + '://') and draft['scheme'] != candidate:
                    draft['scheme'] = candidate
            self.chips_view.refresh()
        url.on_value_change(follow)
        self.chips_view()
        self.result_split(self.request_view, self.response_view, 42)

    def _update_counts(self):
        """How many params, headers, tests and variables the request has, beside each tab name (as Bruno does);
        a dot on Body when it has one."""
        labels = getattr(self, '_req_counts', None) or {}
        if not labels or drafts.kind_of(self.tab['draft']) != 'api':
            return
        draft = self.tab['draft']

        def rows(key):
            return sum(1 for r in draft.get(key) or [] if (r.get('key') or '').strip() and r.get('on', True))
        path_values = sum(1 for v in (draft.get('path_params') or {}).values() if str(v or '').strip())
        mode = draft.get('body_mode') or 'json'
        has_body = mode != 'none' and (rows('body_fields') if mode in ('form', 'multipart') else
                                       (draft.get('graphql') or {}).get('query', '').strip() if mode == 'graphql'
                                       else (draft.get('body') or '').strip())
        own_auth = (draft.get('auth') or {}).get('type', 'inherit') != 'inherit'
        counts = {'Params': rows('query') + path_values, 'Headers': rows('headers'), 'Auth': '•' if own_auth else '',
                  'Body': '•' if has_body else '',
                  'Pruebas': len(draft.get('assertions') or []),
                  'Variables': rows('variables') + len(draft.get('extract') or [])}
        for name, label in labels.items():
            value = counts.get(name) or ''
            text = str(value)
            try:
                if label.text != text:
                    label.set_text(text)
            except Exception:
                pass      # a label of a tab already redrawn

    def _draw_request(self):
        tab = self.tab
        draft = tab['draft']
        names = ('Params', 'Headers', 'Auth', 'Body', 'Pruebas', 'Variables')
        overflow = ('Ajustes',)          # what is used less, behind «»» (as Bruno does)
        chosen = tab.get('req_tab') if tab.get('req_tab') in names + overflow else 'Params'
        self._req_counts = {}

        def choose(name):
            tab['req_tab'] = name
            self.request_view.refresh()
        with ui.row().classes('items-center gap-0 no-wrap px-2'):
            with ui.tabs(value=chosen, on_change=lambda e: tab.__setitem__('req_tab', e.value)) \
                    .props('dense align=left no-caps') as tabs:
                for name in names + tuple(n for n in overflow if n == chosen):
                    with ui.tab(name).mark(f'wb-req-{name.lower()}'):
                        self._req_counts[name] = ui.label('').classes('text-xs text-gray-500') \
                            .style('position:absolute;top:2px;right:0').mark(f'wb-req-count-{name.lower()}')
            with ui.button(icon='keyboard_double_arrow_right').props('flat round dense size=sm color=grey') \
                    .tooltip('Más').mark('wb-req-more'):
                with ui.menu().props('auto-close'):
                    for name in overflow:
                        ui.menu_item(name, on_click=lambda _, n=name: choose(n)).mark(f'wb-req-more-{name.lower()}')
            # always in sight: Ajustes is behind «»»
            badge('TLS sin verificar', 'negative', classes='text-xs ml-2').mark('wb-tls-unverified') \
                .tooltip('No se comprueba el certificado del servidor (» Ajustes)') \
                .bind_visibility_from(draft, 'verify_tls', backward=lambda v: v is False)
            badge('Sigue redirecciones', 'warning', classes='text-xs ml-2').mark('wb-follows-redirects') \
                .tooltip('Cada salto queda registrado; la respuesta es la del destino final (» Ajustes)') \
                .bind_visibility_from(draft, 'follow_redirects')
        self._update_counts()
        with ui.tab_panels(tabs, value=chosen).classes('w-full').props('keep-alive'):
            with ui.tab_panel('Params').classes('p-2'):
                ui.label('Se combinan con los que escribas en la URL.').classes('text-xs text-gray-500')
                key_value_rows(lambda: draft['query'], 'Parámetro', 'Valor', lambda: self.chips_view.refresh(), described=True)
                self.path_view = ui.refreshable(lambda: self._draw_path_params(tab))
                self.path_view()
            with ui.tab_panel('Headers').classes('p-2'):
                ui.label('Las filas desactivadas se conservan pero no se envían. La autenticación (pestaña Auth) se '
                         'agrega sola.').classes('text-xs text-gray-500')
                key_value_rows(lambda: draft['headers'], 'Header', 'Valor', lambda: self.chips_view.refresh(),
                               HEADER_SUGGESTIONS, described=True)
            with ui.tab_panel('Auth').classes('p-2'):
                self._draw_auth(tab)
            with ui.tab_panel('Body').classes('p-2'):
                self._draw_body(tab)
            with ui.tab_panel('Pruebas').classes('p-2'):
                self._draw_tests(tab)
            with ui.tab_panel('Variables').classes('p-2'):
                self._draw_variables(tab)
            with ui.tab_panel('Ajustes').classes('p-2'):
                ui.number('Tiempo de espera (s)', min=1, max=600, step=5, format='%.0f') \
                    .props('outlined dense').classes('w-48').bind_value(draft, 'timeout', forward=lambda v: v or 20) \
                    .mark('wb-timeout')
                ui.label('Si el servicio no responde en ese tiempo, el envío termina en error.') \
                    .classes('text-xs text-gray-500')
                ui.checkbox('Verificar el certificado TLS').bind_value(draft, 'verify_tls').classes('mt-2') \
                    .mark('wb-verify-tls')
                ui.label('Apágalo solo para un servidor de pruebas con certificado propio o vencido: sin verificar, '
                         'cualquiera en el camino podría hacerse pasar por él. Queda registrado en el historial, la '
                         'evidencia y el brief (el curl lleva -k).').classes('text-xs text-gray-500')
                ui.checkbox('Seguir redirecciones').bind_value(draft, 'follow_redirects').classes('mt-2') \
                    .mark('wb-follow-redirects')
                ui.label('Por omisión no se siguen: se prueba exactamente lo que responde este servicio (un 301/302 '
                         'con su Location). Si las sigues, cada salto queda registrado en el historial, la evidencia y '
                         'el brief; la respuesta y las aserciones son las del destino final, y Authorization no viaja '
                         'a otro origen. Máximo 10 saltos.').classes('text-xs text-gray-500')

    def _draw_body(self, tab):
        """The body by its kind (as Bruno): JSON, text, XML, a form, multipart, GraphQL or none."""
        draft = tab['draft']

        @ui.refreshable
        def editor_of_kind():
            mode = draft.get('body_mode') or 'json'
            if mode == 'json':
                self._draw_json_body(tab)
            elif mode in ('text', 'xml'):
                ui.codemirror(draft.get('body') or '', language='XML' if mode == 'xml' else None, line_wrapping=True,
                              on_change=lambda e: draft.__setitem__('body', e.value)) \
                    .classes('w-full').style('height:260px').mark('wb-body')
                ui.label('Si no pones un header Content-Type, se envía ' +
                         ('application/xml.' if mode == 'xml' else 'text/plain.')).classes('text-xs text-gray-500')
            elif mode == 'form':
                ui.label('Se envía como application/x-www-form-urlencoded.').classes('text-xs text-gray-500')
                key_value_rows(lambda: draft.setdefault('body_fields', []), 'Campo', 'Valor',
                               lambda: self.chips_view.refresh())
            elif mode == 'multipart':
                self._draw_multipart(tab)
            elif mode == 'graphql':
                graphql = draft.setdefault('graphql', {'query': '', 'variables': ''})
                ui.label('Query').classes('text-xs font-medium text-gray-600')
                ui.codemirror(graphql.get('query') or '', line_wrapping=True,
                              on_change=lambda e: graphql.__setitem__('query', e.value)) \
                    .classes('w-full').style('height:180px').mark('wb-graphql-query')
                ui.label('Variables (JSON)').classes('text-xs font-medium text-gray-600 mt-2')
                ui.codemirror(graphql.get('variables') or '', language='JSON', line_wrapping=True,
                              on_change=lambda e: graphql.__setitem__('variables', e.value)) \
                    .classes('w-full').style('height:120px').mark('wb-graphql-variables')
                ui.label('Se envía como JSON {query, variables} (application/json).').classes('text-xs text-gray-500')
            else:
                ui.label('Esta petición no lleva cuerpo.').classes('text-sm text-gray-500')

        def choose(mode):
            draft['body_mode'] = mode
            editor_of_kind.refresh()
            self._update_counts()
        ui.toggle(BODY_KINDS, value=draft.get('body_mode') or 'json', on_change=lambda e: choose(e.value)) \
            .props('dense no-caps size=sm').mark('wb-body-mode')
        editor_of_kind()

    def _draw_auth(self, tab):
        """Its own authentication, or its environment's (the default): the same AuthSpec an environment has."""
        draft = tab['draft']
        auth = draft.setdefault('auth', {'type': 'inherit'})

        def inherited() -> str:
            chosen = next((e for e in self.environments() if e['id'] == draft.get('env_id')), None)
            if chosen is None:
                return 'sin ambiente elegido, no se envía ninguna'
            return f'{describe_auth(chosen["auth"])} («{chosen["name"]}»)'
        names = session.invoke('governance.secrets.list')['names']
        auth_editor(auth, names, inherited=inherited, on_change=self._update_counts)

    def _draw_multipart(self, tab):
        """multipart/form-data: each part is a text field or a file. A file is kept in the database, inside the
        project (the test keeps only its reference), so it runs the same on any machine."""
        draft = tab['draft']
        limits = session.invoke('governance.limits.get')
        project_id = (draft.get('source') or {}).get('project_id') or self.pid
        line = f'1px solid {BORDER}'

        @ui.refreshable
        def parts():
            rows = draft.setdefault('body_fields', [])
            with ui.element('div').classes('w-full').style(f'border:{line};border-radius:6px;overflow:hidden') \
                    .mark('wb-multipart'):
                with ui.row().classes('w-full items-center no-wrap gap-0 text-xs font-medium text-gray-600') \
                        .style('background:var(--ltw-surface-muted);min-height:30px' + (f';border-bottom:{line}' if rows else '')):
                    ui.element('div').style('width:36px')
                    ui.label('Campo').classes('px-2').style(f'width:30%;border-left:{line}')
                    ui.label('Valor o archivo').classes('px-2 grow').style(f'border-left:{line}')
                    ui.element('div').style('width:68px')
                for index, item in enumerate(list(rows)):
                    with ui.row().classes('w-full items-center no-wrap gap-0') \
                            .style(f'border-bottom:{line}' if index < len(rows) - 1 else ''):
                        _part(rows, item)

        def _part(rows, item):
            with ui.element('div').classes('flex justify-center').style('width:36px'):
                ui.checkbox(value=item.get('on', True)).props('dense size=xs') \
                    .on_value_change(lambda e, r=item: r.__setitem__('on', e.value))
            ui.input(placeholder='Campo', value=item['key']).props('borderless dense') \
                .classes('px-2 text-sm font-mono').style(f'width:30%;border-left:{line}') \
                .on_value_change(lambda e, r=item: r.__setitem__('key', e.value))
            file = item.get('file')
            with ui.row().classes('px-2 grow items-center no-wrap gap-1').style(f'border-left:{line};min-height:32px'):
                if file:
                    ui.icon('attach_file', size='16px').classes('text-gray-500')
                    ui.label(file.get('filename') or 'archivo').classes('text-sm font-mono truncate') \
                        .mark('wb-multipart-file')
                    size = file.get('size')
                    ui.label(_weight(size) if isinstance(size, int) else '') \
                        .classes('text-xs text-gray-500')
                    ui.button(icon='close', on_click=lambda _, r=item: (r.pop('file', None), parts.refresh())) \
                        .props('flat round dense size=xs color=grey').tooltip('Quitar el archivo (vuelve a ser texto)')
                else:
                    ui.input(placeholder='Valor', value=item.get('value', '')).props('borderless dense') \
                        .classes('grow text-sm font-mono') \
                        .on_value_change(lambda e, r=item: r.__setitem__('value', e.value))

            async def attach(event, r=item):
                content = await event.file.read()
                event.sender.reset()
                try:
                    found = session.invoke('materialization.attachments.upload', {
                        'filename': event.file.name, 'content_type': event.file.content_type or 'application/octet-stream',
                        'content_base64': base64.b64encode(content).decode('ascii')}, project_id=project_id)
                except Exception as exc:          # too big, or no longer possible: said, nothing kept
                    ui.notify(str(getattr(exc, 'message', exc)), type='negative')
                    return
                r['file'] = found
                r['key'] = r.get('key') or 'file'
                parts.refresh()
            picker = ui.upload(on_upload=attach, auto_upload=True, max_files=1,
                               max_file_size=int(limits['attachment_mb'] * 1024 * 1024),
                               on_rejected=lambda: ui.notify(f'El archivo supera {limits["attachment_mb"]:g} MB '
                                                             '(Configuraciones → Límites)', type='negative')) \
                .classes('hidden')
            with ui.row().classes('items-center no-wrap gap-0').style('width:68px'):
                ui.button(icon='upload_file', on_click=lambda _, u=picker: u.run_method('pickFiles')) \
                    .props('flat round dense size=xs color=grey').tooltip('Adjuntar un archivo').mark('wb-multipart-attach')
                ui.button(icon='close', on_click=lambda _, r=item: (rows.remove(r), parts.refresh())) \
                    .props('flat round dense size=xs color=grey').tooltip('Quitar')

        ui.label(f'Se envía como multipart/form-data. Un archivo puede pesar hasta {limits["attachment_mb"]:g} MB y la '
                 f'petición completa {limits["request_mb"]:g} MB (Configuraciones → Límites); queda guardado en el '
                 'proyecto y la prueba lleva solo su referencia.').classes('text-xs text-gray-500')
        parts()
        with ui.row().classes('items-center gap-2'):
            ui.button('Agregar', icon='add', on_click=lambda: (draft.setdefault('body_fields', []).append(
                {'on': True, 'key': '', 'value': '', 'description': ''}), parts.refresh())) \
                .props('flat dense color=primary size=sm').mark('wb-multipart-add')

    def _draw_json_body(self, tab):
        draft = tab['draft']

        @ui.refreshable
        def body_status():
            text = (draft['body'] or '').strip()
            if not text:
                badge('vacío', 'neutral', classes='text-xs')
                return
            try:
                json.loads(text)
                badge('JSON válido', 'positive', classes='text-xs')
            except ValueError as exc:
                badge('JSON inválido', 'negative', classes='text-xs').tooltip(str(exc))

        def reformat(indent):
            try:
                data = json.loads(draft['body'])
            except ValueError as exc:
                raise ValueError(f'No se puede formatear: {exc}')
            draft['body'] = json.dumps(data, indent=indent, ensure_ascii=False) if indent \
                else json.dumps(data, ensure_ascii=False, separators=(',', ':'))
            editor.set_value(draft['body'])

        def use_last():
            draft['body'] = drafts.pretty((tab['result'] or {}).get('body'))
            editor.set_value(draft['body'])
        with ui.row().classes('w-full items-center gap-1'):
            body_status()
            ui.space()
            ui.button('Formatear', on_click=guard(lambda: reformat(2))).props('flat dense size=sm no-caps')
            ui.button('Minificar', on_click=guard(lambda: reformat(None))).props('flat dense size=sm no-caps')
            ui.button('Usar la última respuesta', on_click=guard(use_last)).props('flat dense size=sm no-caps') \
                .tooltip('Copia el cuerpo de la respuesta como body de la petición')

        def changed(event):
            draft['body'] = event.value
            body_status.refresh()
            self.chips_view.refresh()
        editor = ui.codemirror(draft['body'], language='JSON', line_wrapping=True, on_change=changed) \
            .classes('w-full').style('height:260px').mark('wb-body')

    def _response_paths(self):
        result = self.tab['result']
        if not result or result.get('status') == 'error':
            return []
        return (self.tab['inspection'] or {}).get('paths') or []

    def _draw_tests(self, tab):
        draft = tab['draft']
        ui.label('El resultado de la última respuesta aparece junto a cada regla.').classes('text-xs text-gray-500')
        self.W['tests_refresh'] = assertion_rows(lambda: draft['assertions'],
                                                 lambda: (self.tab['result'] or {}).get('assertions') or [],
                                                 get_paths=self._response_paths)
        ui.separator()
        ui.label('Generar desde la respuesta actual').classes('font-medium text-sm')
        mode = ui.select(GENERATE_MODES, value='exact').props('outlined dense options-dense').classes('w-full')
        ignore = ui.input('Ignorar campos (JSONPath, coma)', placeholder='$.requested_at',
                          value=', '.join(tab['volatile'])).props('outlined dense').classes('w-full')
        self.W['gen_ignore'] = ignore

        def generate():
            result = self.tab['result']
            if not result or result.get('status') == 'error':
                raise ValueError('Primero envía una petición que obtenga respuesta')
            paths = [p.strip() for p in (ignore.value or '').split(',') if p.strip()]
            draft['assertions'] = session.invoke('materialization.assertions.snapshot', {
                'http_status': result['http_status'], 'body': result.get('body') or '', 'mode': mode.value,
                'ignore': paths})['assertions']
            self.W['tests_refresh'].refresh()
            ui.notify(f'{len(draft["assertions"])} prueba(s) generadas desde la respuesta', type='positive')
        ui.button('Generar pruebas', icon='auto_fix_high', on_click=guard(generate)).props('outline dense no-caps') \
            .mark('wb-generate-tests')
        ui.label('Se reemplazan las pruebas actuales. Los campos que suelen cambiar se rellenan tras enviar.') \
            .classes('text-xs text-gray-500')
        ui.separator()

        def proposal_source():
            result = self.tab['result']
            if not result or result.get('status') == 'error':
                raise ValueError('Primero envía una petición que obtenga respuesta')
            return {'method': draft['method'], 'path': draft['url'], 'request_body': draft.get('body') or '',
                    'answer': {key: result.get(key) for key in ('http_status', 'duration_ms', 'headers', 'body')},
                    'existing': draft['assertions'], 'volatile': list(tab['volatile']),
                    'documentation': draft.get('docs') or ''}

        def add_proposed(rules):
            draft['assertions'] = draft['assertions'] + rules
            self.W['tests_refresh'].refresh()
            ui.notify(f'{len(rules)} regla(s) agregada(s) a las que ya tenía', type='positive')
        ui.button('Proponer con IA', icon='auto_awesome',
                  on_click=guard(lambda: rule_proposals.propose_dialog(proposal_source, add_proposed,
                                                                       self.pid or session.active_project_id()))) \
            .props('outline dense no-caps').mark('wb-propose-rules') \
            .tooltip('El modelo propone reglas desde la respuesta; tú eliges cuáles agregar (no reemplaza las que hay)')
        ui.separator()

        def case_source():
            request = drafts.request_of(draft)
            return {'component_id': draft.get('module_id'), 'method': draft['method'], 'path': draft['url'],
                    'query': request['query'], 'body': draft.get('body') or '', 'path_params': request['path_params'],
                    'documentation': draft.get('docs') or ''}

        def open_cases(cases):
            for case in cases:
                variant = copy.deepcopy(drafts.snapshot(draft))
                variant.update(name=f'{drafts.title_of(draft)} · {case["name"]}', url=re.sub(r'\{(\w+)\}', r':\1', draft['url']),   # the contract's {id} is the bench's :id
                               query=drafts.dict_to_rows(case['query']),
                               body=case['body'], path_params={k: str(v) for k, v in case['path_params'].items()},
                               assertions=case['assertions'], source=None)
                self.tabs.append(self._tab(variant, clean=''))      # unsaved: it counts as edited, and none replaces another
            self.focus_tab(self.tabs[-len(cases)]['id'])
            ui.notify(f'{len(cases)} caso(s) abierto(s) como pestañas nuevas; envíalos y guarda los que sirvan',
                      type='positive')
        ui.button('Proponer casos con IA', icon='playlist_add',
                  on_click=guard(lambda: case_proposals.propose_cases_dialog(
                      case_source, open_cases, self.pid or session.active_project_id())))             .props('outline dense no-caps').mark('wb-propose-cases')             .tooltip('El modelo propone casos nuevos (negativos, de límites) para la operación del contrato de esta '
                     'petición; tú eliges cuáles abrir')
        ui.separator()

        def add_contract():
            found = session.invoke('execution.requests.contract_rule',
                                   {'request': drafts.request_of(draft), 'component_id': draft.get('module_id')},
                                   project_id=self.pid)
            if not found['rule']:
                raise ValueError(found['problem'])
            draft['assertions'] = [r for r in draft['assertions'] if r != found['rule']] + [found['rule']]
            self.W['tests_refresh'].refresh()
            ui.notify(f'Validación del contrato agregada: {found["operation"]} de «{found["component"]}»',
                      type='positive')
        ui.button('Agregar validación del contrato', icon='verified', on_click=guard(add_contract)) \
            .props('outline dense no-caps').mark('wb-contract-rule') \
            .tooltip('Valida la respuesta contra el JSON Schema que declara el contrato de su componente')

    def _draw_variables(self, tab):
        draft = tab['draft']
        ui.label('Usa {{nombre}} en URL, headers, query o body. {{secret:NOMBRE}} toma el valor del almacén seguro.') \
            .classes('text-xs text-gray-500')
        key_value_rows(lambda: draft['variables'], 'Variable', 'Valor', lambda: self.chips_view.refresh(), described=True)
        ui.separator()
        ui.label('Extraer de la respuesta (para encadenar en un flujo)').classes('font-medium text-sm')

        @ui.refreshable
        def extract_view():
            for rule in draft['extract']:
                with ui.row().classes('w-full items-center gap-1 no-wrap'):
                    ui.input('Guardar como', value=rule.get('name', '')).props('outlined dense').classes('w-1/4') \
                        .on_value_change(lambda e, r=rule: r.__setitem__('name', e.value))
                    source = rule.get('source') or 'json'
                    ui.select(EXTRACTION_SOURCES, value=source, label='De',
                              on_change=lambda e, r=rule: (r.__setitem__('source', e.value), extract_view.refresh())) \
                        .props('outlined dense options-dense').classes('w-40')
                    if source == 'status':
                        ui.space()
                    else:
                        ui.input(EXTRACTION_PATHS[source], value=rule.get('path', '')).props('outlined dense') \
                            .classes('grow').on_value_change(lambda e, r=rule: r.__setitem__('path', e.value))
                    ui.button(icon='close', on_click=lambda _, r=rule: (draft['extract'].remove(r), extract_view.refresh())) \
                        .props('flat round dense size=sm color=grey')
            ui.button('Agregar extracción', icon='add', on_click=lambda: (
                draft['extract'].append({'name': '', 'source': 'json', 'path': ''}), extract_view.refresh())) \
                .props('flat dense size=sm color=primary')
        extract_view()

    def draw_counted(self, tab):
        """Whether the last try counted (an execution of the saved test) or was exploration."""
        if tab.get('counted') is None or tab['result'] is None:
            return
        if tab['counted']:
            badge('Ejecución de la prueba · cuenta', 'positive', classes='text-xs').mark('wb-counted') \
                .tooltip('Quedó en el historial de ejecuciones: cuenta para cobertura, reportes y defectos')
            return
        badge('Exploración · no cuenta', 'neutral', classes='text-xs').mark('wb-explored') \
            .tooltip('Quedó solo en tu historial')
        source = tab['draft'].get('source') or {}
        if source.get('type') == 'implementation':
            ui.label('Tiene cambios sin guardar: guárdala para que la próxima ejecución cuente.') \
                .classes('text-xs text-amber-700')

    def _draw_response(self):
        if drafts.kind_of(self.tab['draft']) == 'ui':
            ui_editor.draw_result(self)
            return
        if drafts.kind_of(self.tab['draft']) in drafts.COMPOSITES:
            composite_editor.draw_result(self)
            return
        tab = self.tab
        result = tab['result']
        with ui.row().classes('w-full items-center gap-2 px-3 pt-2'):
            ui.label('RESPUESTA').classes('text-xs font-semibold text-gray-400 tracking-wide')
            self.draw_counted(tab)
        if result is None and not tab['conn']:
            with ui.column().classes('w-full items-center justify-center text-gray-400 gap-3').style('min-height:200px'):
                ui.icon('send', size='xl')
                with ui.grid(columns=2).classes('gap-x-4 gap-y-1 text-sm').mark('wb-shortcuts'):
                    for action, keys in SHORTCUTS:
                        ui.label(action).classes('text-right')
                        ui.label(keys).classes('text-gray-500')
                ui.label('Lo que envías queda en tu historial; «Guardar» lo conserva en el proyecto.').classes('text-xs')
            return
        if result is not None:
            self._draw_redirects(result)
            with ui.row().classes('items-center gap-3 px-3 py-2'):
                if result.get('status') == 'error':
                    _status_chip(result.get('http_status'), True).classes('text-base')
                    ui.label(result.get('error') or 'Error').classes('text-red-700 text-sm')
                else:
                    code = result.get('http_status') or 0
                    tone = '#16a34a' if code < 300 else '#d97706' if code < 400 else '#dc2626'
                    ui.label(_status_line(code)).classes('text-sm font-semibold').style(f'color:{tone}') \
                        .mark('wb-status-line')
                    ui.label(_duration(result.get('duration_ms'))).classes('text-sm text-gray-600') \
                        .tooltip('Tiempo de respuesta')
                    body = result.get('body') or ''
                    complete = (result.get('size') or 0) <= len(body)
                    size = len(body.encode('utf-8')) if complete else (result.get('size') or 0)
                    ui.label(('' if complete else '≈ ') + _size(size)).classes('text-sm text-gray-600') \
                        .tooltip('Tamaño del cuerpo' + ('' if complete else ' (aproximado: se guardó recortado)'))
                rules = result.get('assertions') or []
                if rules:
                    ok = sum(1 for a in rules if a['passed'])
                    badge(f'{ok}/{len(rules)} pruebas', 'positive' if ok == len(rules) else 'negative', classes='text-xs')
                sent, received = result.get('cookies_sent') or [], result.get('set_cookies') or []
                if sent or received:      # by name only (WB-14)
                    ui.label(f'🍪 {len(sent)} · +{len(received)}').classes('text-xs text-gray-600').mark('wb-resp-cookies') \
                        .tooltip(('Enviadas: ' + ', '.join(sent) if sent else 'No se enviaron cookies')
                                 + ('. Recibidas: ' + ', '.join(received) if received else ''))
                if tab['run']:   # only for a fresh send, not a response loaded from history
                    ui.button('Ver detalle y evidencia', icon='fact_check', on_click=guard(self.show_execution)) \
                        .props('flat dense size=sm no-caps color=grey-8').mark('wb-evidence')
                    if failing(tab['run']):
                        ui.button('Explicar con IA', icon='auto_awesome', on_click=guard(self.explain_failure)) \
                            .props('flat dense size=sm no-caps color=primary').mark('wb-explain') \
                            .tooltip('Qué pasó y dónde mirar, según el modelo conectado; antes ves lo que se enviaría')
        available = ['Cuerpo', 'Headers', 'Pruebas', 'Tiempos', 'Diff'] if result is not None else []
        if tab['conn']:
            available.append('Conectividad')
        if tab['resp_tab'] not in available:
            tab['resp_tab'] = available[0]
        with ui.tabs(value=tab['resp_tab'], on_change=lambda e: tab.__setitem__('resp_tab', e.value)) \
                .props('dense align=left no-caps').classes('px-2') as tabs:
            received = len((result or {}).get('headers') or {})
            for name in available:
                ui.tab(name, label=f'{name} ({received})' if name == 'Headers' and received else name) \
                    .mark(f'wb-resp-{name.lower()}')
        with ui.tab_panels(tabs, value=tab['resp_tab']).classes('w-full grow').props('keep-alive'):
            if result is not None:
                with ui.tab_panel('Cuerpo').classes('p-2'):
                    body = result.get('body') or ''
                    try:
                        parsed = json.loads(body)
                    except ValueError:
                        parsed = None
                    self._draw_body_viewer(tab, body, parsed, result.get('headers'))
                    if (result.get('size') or 0) > len(body):
                        ui.label(f'Se muestran los primeros {len(body):,} de {result["size"]:,} caracteres: las pruebas '
                                 'se evaluaron con la respuesta completa.'.replace(',', '.')) \
                            .classes('text-xs text-amber-700').mark('wb-resp-cut')
                    if tab['volatile']:
                        ui.label('Campos que suelen cambiar: ' + ', '.join(tab['volatile'])).classes('text-xs text-amber-700')
                with ui.tab_panel('Headers').classes('p-2'):
                    self._draw_response_headers(result.get('headers') or {})
                with ui.tab_panel('Pruebas').classes('p-2'):
                    rules = result.get('assertions') or []
                    if not rules:
                        ui.label('Esta petición no tiene pruebas. Agrégalas en «Pruebas» (arriba) o genéralas desde esta '
                                 'respuesta.').classes('text-gray-500 text-sm')
                    descriptions = (tab['inspection'] or {}).get('descriptions') or []
                    for index, item in enumerate(rules):
                        with ui.row().classes('items-start gap-2 no-wrap'):
                            ui.icon('check_circle' if item['passed'] else 'cancel',
                                    color='positive' if item['passed'] else 'negative', size='sm')
                            ui.label(descriptions[index] if index < len(descriptions) else item['rule'].get('type', ''))                                 .classes('text-sm')
                            if not item['passed']:
                                actual = item['actual']
                                text = '\n'.join(actual) if isinstance(actual, list) and all(isinstance(x, str) for x in actual) \
                                    else json.dumps(actual, ensure_ascii=False)
                                ui.label('→ ' + text[:400]).classes('text-sm text-red-700 whitespace-pre-wrap')
                with ui.tab_panel('Tiempos').classes('p-2'):
                    draw_timeline(result.get('timeline') or [])
                with ui.tab_panel('Diff').classes('p-2'):
                    previous = tab['previous']
                    if previous is None:
                        ui.label('No hay una respuesta anterior de esta misma petición para comparar.') \
                            .classes('text-gray-500 text-sm')
                    else:
                        differences = (tab['inspection'] or {}).get('differences') or []
                        ui.label(f'Comparada con la respuesta del {_moment(previous["occurred_at"]).strftime("%d/%m/%Y %H:%M")} '
                                 f'(HTTP {previous["summary"].get("http_status")}):').classes('text-sm text-gray-600')
                        if not differences:
                            ui.label('Sin diferencias de estructura ni de valores.').classes('text-green-800 text-sm') \
                                .mark('wb-diff-none')
                        for line in differences:
                            ui.label('• ' + line).classes('text-sm font-mono')
            if tab['conn']:
                with ui.tab_panel('Conectividad').classes('p-2'):
                    conn = tab['conn']
                    with ui.row().classes('items-center gap-2'):
                        ui.icon('check_circle' if conn['ok'] else 'cancel', color='positive' if conn['ok'] else 'negative')
                        ui.label(f'{conn["url"]} — {"alcanzable" if conn["ok"] else "con problemas"}').classes('font-semibold')
                    for step in conn['steps']:
                        with ui.row().classes('items-center gap-2 pl-6'):
                            ui.icon('check' if step['ok'] else 'close', color='positive' if step['ok'] else 'negative', size='xs')
                            ui.label(f'{step["name"]} · {step["ms"]} ms').classes('w-32')
                            ui.label(step['detail']).classes('text-sm text-gray-600')

    # ------------------------------------------------------------------ right: inspector

    def _draw_inspector(self):
        panels = self.extensions_for('inspector') + self.extensions_for('assistant')
        tabs = [('details', 'Detalles', 'info'), ('docs', 'Documentación', 'description'), ('links', 'Vínculos', 'link')] + \
               [(e.id, e.label, e.icon) for e in panels]
        chosen = self.inspector_tab if any(t[0] == self.inspector_tab for t in tabs) else 'details'
        collapsed = self.inspector_collapsed
        context = self.context()
        # The panel on the left, the icon rail on the right (as workspace_layout does): every panel is one click
        # away, and clicking the active icon again leaves only the rail (VS Code style).
        with ui.row().classes('w-full no-wrap gap-0').style('height:100%'):
            with ui.column().classes('gap-0 min-w-0 layout-pane').style('flex:1 1 0;height:100%;overflow:auto') as body:
                title = next(label for key, label, _ in tabs if key == chosen)
                ui.label(title).classes('text-base font-semibold px-3 pt-3').mark('wb-inspector-title')
                with ui.tab_panels(None, value=chosen).classes('w-full'):
                    with ui.tab_panel('details').classes('p-3 gap-2'):
                        self._draw_details()
                    with ui.tab_panel('docs').classes('p-3 gap-2'):
                        self._draw_docs()
                    with ui.tab_panel('links').classes('p-3 gap-2'):
                        self._draw_links()
                    for extension in panels:
                        with ui.tab_panel(extension.id).classes('p-3 gap-2'):
                            extension.render(context)
            body.set_visibility(not collapsed)
            with ui.column().classes('shrink-0 gap-0').style(f'width:{RAIL_WIDTH}px;height:100%;border-left:1px solid {BORDER}'):
                with ui.tabs(value=None if collapsed else chosen).props('vertical dense no-caps').classes('w-full') \
                        .style('flex:0 0 auto;height:auto'):
                    for key, label, icon in tabs:
                        ui.tab(key, label='', icon=icon).tooltip(label).mark(f'wb-inspector-{key}') \
                            .on('click', lambda k=key: self._rail_click(k))
                ui.separator()
                with ui.column().classes('w-full items-center gap-1 py-2'):
                    self._draw_rail_actions()

    def _draw_docs(self):
        """Its documentation in Markdown (WB-18): what it is for, its data, what to know. Seen rendered or edited;
        «Guardar» keeps it with the test (or as the note of a collection item) and it goes with the exports."""
        draft = self.tab['draft']
        if drafts.kind_of(draft) in drafts.COMPOSITES:
            ui.label('Los flujos y las suites se documentan en su descripción.').classes('text-sm text-gray-500')
            return
        state = self.tab['state'].setdefault('docs', {'editing': not (draft.get('docs') or '').strip()})

        @ui.refreshable
        def view():
            if state['editing']:
                ui.textarea(placeholder='Para qué sirve, qué datos usa, qué hay que saber… (Markdown: # títulos, '
                                        '- listas, **negrita**, `código`, [enlaces](https://…))',
                            value=draft.get('docs') or '',
                            on_change=lambda e: draft.__setitem__('docs', e.value or ''))                     .props('outlined autogrow').classes('w-full font-mono text-sm').mark('wb-docs-editor')
            elif (draft.get('docs') or '').strip():
                ui.markdown(draft['docs']).classes('w-full text-sm wb-docs').mark('wb-docs-view')
            else:
                ui.label('Sin documentación todavía.').classes('text-sm text-gray-500')
        with ui.row().classes('items-center gap-1'):
            ui.toggle({False: 'Ver', True: 'Editar'}, value=state['editing'],
                      on_change=lambda e: (state.__setitem__('editing', e.value), view.refresh()))                 .props('dense no-caps size=sm').mark('wb-docs-mode')
            ui.label('Se guarda con «Guardar» (Ctrl+S).').classes('text-xs text-gray-500')
        view()

    def _draw_rail_actions(self):
        """What can be done with what the tab shows (as the rails of Historias and Casos de prueba do): always
        reachable, also with the inspector collapsed."""
        draft = self.tab['draft']
        source = draft.get('source') or {}

        def action(icon, tip, on_click, mark, color='primary'):
            return ui.button(icon=icon, on_click=on_click).props(f'flat round dense color={color}').tooltip(tip).mark(mark)
        action('save', 'Guardar (Ctrl+S): actualiza lo abierto, o lo crea en el proyecto activo', guard(self.save), 'wb-save')
        if source.get('type') == 'collection_item':
            return      # the rest of what a collection item allows is in its Detalles
        saved = drafts.is_saved(source)
        if saved:
            action('content_copy', 'Guardar como nueva', guard(lambda: self.save(as_new=True)), 'wb-save-as-new')
        if drafts.kind_of(draft) in drafts.ITEM_KINDS:
            action('bookmark_add', 'Agregar a una colección: una copia a mano, con su respuesta fijada si quieres; '
                                   'nunca cuenta', guard(lambda: collections_view.add_tab(self)), 'wb-keep-tab')
        kind = {'implementation': 'case', 'suite': 'suite'}.get(source.get('type')) if saved else None
        if kind:
            with action('assessment', 'Reporte: cómo le ha ido', None, 'wb-report'), \
                    ui.menu().props('auto-close'), ui.column().classes('p-2 gap-1'):
                report_export.menu_items(source.get('project_id'), {'kind': kind, 'ids': [source['id']]})
        if saved:
            action('delete', 'Eliminar del proyecto', self.delete, 'wb-delete', color='negative')

    def _rail_click(self, key):
        """The active icon collapses or expands the inspector; another icon opens it on that panel."""
        if key == self.inspector_tab and not self.inspector_collapsed:
            self.inspector_collapsed = True
            self.inner_split.set_value(COLLAPSED_SPLIT)
        else:
            if self.inspector_collapsed:
                self.inspector_collapsed = False
                self.inner_split.set_value(self._inspector_width)
            self.inspector_tab = key
            self._set_inspector_tab(key)
        self._set_inspector_collapsed(self.inspector_collapsed)
        self.inspector_view.refresh()

    def extensions_for(self, placement):
        kind = drafts.kind_of(self.tab['draft'])
        return [e for e in self.extensions if e.placement == placement and kind in e.kinds]

    def _draw_details(self):
        draft = self.tab['draft']
        source = draft.get('source') or {}
        if source.get('type') == 'collection_item':
            collections_view.draw_item_details(self)
            return
        saved = drafts.is_saved(source)
        project_id = source.get('project_id') if saved else self.pid
        if saved:
            ui.label(f'Guardado en «{self.projects.get(project_id, "?")}» · versión {source.get("version")}') \
                .classes('text-sm').mark('wb-details-state')
            ui.label('«Guardar» lo actualiza con lo que ves en la pestaña.').classes('text-xs text-gray-500')
        elif project_id:
            ui.label(f'Sin guardar. «Guardar» la crea en «{self.projects.get(project_id, "?")}».') \
                .classes('text-sm').mark('wb-details-state')
        else:
            ui.label('Sin guardar y sin proyecto activo: elige uno para poder guardarla.').classes('text-sm text-amber-700') \
                .mark('wb-details-state')
        if project_id and drafts.kind_of(draft) not in drafts.COMPOSITES:
            modules = self.modules(project_id)
            if draft.get('module_id') and draft['module_id'] not in modules:
                draft['module_id'] = None
            ui.select({None: NO_MODULE, **modules}, label='Componente').props('outlined dense options-dense') \
                .classes('w-full').bind_value(draft, 'module_id').mark('wb-module')
            ui.label('Agrupa la prueba en el árbol, junto a las de su componente.').classes('text-xs text-gray-500')

    def _draw_links(self):
        source = self.tab['draft'].get('source') or {}
        if source.get('type') == 'collection_item':
            collections_view.draw_item_links(self)
            return
        if source.get('type') == 'workflow':
            self._draw_flow_links(source)
            return
        if source.get('type') == 'suite':
            ui.label('Una suite junta flujos y pruebas para un reporte; no implementa casos de prueba.') \
                .classes('text-sm text-gray-500')
            return
        if source.get('type') != 'implementation':
            ui.label('Guarda la prueba para vincularla a un caso de prueba o verla en sus flujos.') \
                .classes('text-sm text-gray-500')
            return
        project_id = source['project_id']
        try:
            found = session.invoke('materialization.implementations.get', {'implementation_id': source['id']},
                                   project_id=project_id)
        except ValueError:   # a remembered tab whose test was deleted meanwhile: the page still opens
            ui.label('La prueba de esta pestaña ya no existe; «Guardar» la crea de nuevo.') \
                .classes('text-sm text-amber-700')
            return
        implementation = found['implementation']
        specifications = session.invoke('test_design.specifications.list', {}, project_id=project_id)['specifications']
        options = {s['id']: f'{s.get("code") or ""} {s["title"]}'.strip() for s in specifications}
        ui.label('Implementa el caso de prueba').classes('text-sm font-medium')

        def link(event):
            if event.value == implementation['specification_id']:
                return
            try:
                saved = session.invoke('materialization.implementations.update',
                                      {'implementation_id': source['id'], 'specification_id': event.value or None},
                                      project_id=project_id)['implementation']
            except ValueError as exc:
                ui.notify(str(exc), type='negative', multi_line=True)
                return
            self.tab['draft']['source'].update(updated_at=str(saved['updated_at']), version=saved['version'])
            ui.notify('Vínculo guardado' if event.value else 'Ya no implementa ningún caso de prueba', type='positive')
            self.tree_list.refresh()
            self.inspector_view.refresh()
            self.source_view.refresh()
        ui.select(options, value=implementation['specification_id'] if implementation['specification_id'] in options
                  else None, clearable=True, label='Caso de prueba', with_input=True) \
            .props('outlined dense options-dense').classes('w-full').mark('wb-implements').on_value_change(link)
        if found.get('outdated'):
            ui.label('Implementa una versión anterior del caso de prueba: revisa que siga ejecutándose así y guarda '
                     'para ponerla al día.').classes('text-xs text-amber-700')
        elif not options:
            ui.label('Este proyecto no tiene casos de prueba todavía.').classes('text-xs text-gray-500')
        flows = [w for w in session.invoke('materialization.workflows.list', {}, project_id=project_id)['workflows']
                 if any(s['implementation_id'] == source['id'] for s in w['steps'])]
        ui.label('Flujos que la usan').classes('text-sm font-medium mt-3')
        if not flows:
            ui.label('Ninguno.').classes('text-xs text-gray-500')
        for flow in flows:
            ui.label(flow['title']).classes('text-sm text-primary cursor-pointer').mark('wb-flow-link') \
                .on('click', lambda _, f=flow: guard(lambda: self.open_saved_composite('flow', f['id']))())

    def _draw_flow_links(self, source):
        """A flow can implement a test specification (E6.3c-1); the suites that run it."""
        project_id = source['project_id']
        specifications = session.invoke('test_design.specifications.list', {}, project_id=project_id)['specifications']
        options = {s['id']: f'{s.get("code") or ""} {s["title"]}'.strip() for s in specifications}
        current = source.get('specification_id')
        ui.label('Implementa el caso de prueba').classes('text-sm font-medium')

        def link(event):
            if event.value == current:
                return
            try:
                saved = session.invoke('materialization.workflows.update',
                                      {'workflow_id': source['id'], 'specification_id': event.value or None},
                                      project_id=project_id)['workflow']
            except ValueError as exc:
                ui.notify(str(exc), type='negative', multi_line=True)
                return
            source.update(updated_at=str(saved['updated_at']), version=saved['version'],
                          specification_id=saved.get('specification_id'))
            ui.notify('Vínculo guardado' if event.value else 'Ya no implementa ningún caso de prueba', type='positive')
            self.inspector_view.refresh()
            self.source_view.refresh()
        ui.select(options, value=current if current in options else None, clearable=True, label='Caso de prueba',
                  with_input=True).props('outlined dense options-dense').classes('w-full').mark('wb-implements') \
            .on_value_change(link)
        suites = [x for x in session.invoke('test_design.suites.list', {}, project_id=project_id)['suites']
                  if any(m['member_type'] == 'WORKFLOW' and m['member_id'] == source['id'] for m in x['members'])]
        ui.label('Suites que lo usan').classes('text-sm font-medium mt-3')
        if not suites:
            ui.label('Ninguna.').classes('text-xs text-gray-500')
        for item in suites:
            ui.label(item['title']).classes('text-sm text-primary cursor-pointer') \
                .on('click', lambda _, x=item: guard(lambda: self.open_saved_composite('suite', x['id']))())


# --------------------------------------------------------------------------- its routes

def _to_workbench(**params):
    query = urlencode({k: v for k, v in params.items() if v})
    ui.navigate.to(ROUTE + (f'?{query}' if query else ''))


def workbench_route(item: str = '', method: str = '', path: str = '', environment: str = '', module: str = '',
                    focus: str = '', name: str = '', url: str = '', flow: str = '', suite: str = '', new: str = ''):
    workbench_page(item, method, path, environment, module, focus, name, url, flow, suite, new)


def cases_route():
    """Casos API is the workbench focused on API requests (E6.2b-2c)."""
    _to_workbench(focus='api')


def case_edit_route(id: str = '', module: str = '', op: int = -1, environment: str = ''):
    """An API case opens in the focused workbench; «create from an operation» of a component opens a new tab for it,
    in the component and the environment given (one where it is served)."""
    if id:
        _to_workbench(focus='api', item=id)
        return
    operations = None
    if module:
        try:
            component = session.invoke('test_items.items.get', {'test_item_id': module},
                                       project_id=session.active_project_id())['item']
            operations = component['definition'].get('operations') or []
        except ValueError:   # the component is gone, or is not of the active project
            operations = None
    if operations is not None and 0 <= op < len(operations):
        _to_workbench(focus='api', method=operations[op]['method'], path=operations[op]['path'], module=module,
                      environment=environment)
    elif operations is not None:        # «Crear un caso API a mano»: a blank request of the component
        _to_workbench(focus='api', method='GET', path='', module=module, environment=environment)
    else:
        _to_workbench(focus='api')


def flow_edit_route(id: str = ''):
    """A flow is a tab of the full workbench (E6.2b-2e); the list of flows (/suites) keeps its batch actions."""
    _to_workbench(flow=id) if id else _to_workbench(new='flow')


def suite_edit_route(id: str = ''):
    """A suite is a tab of the full workbench (E6.2b-2e); the list of suites keeps its batch actions."""
    _to_workbench(suite=id) if id else _to_workbench(new='suite')


def chat_route(case: str = ''):
    """Conversaciones is the workbench focused on conversations (E6.2b-2d)."""
    _to_workbench(focus='chat', item=case)


def ui_cases_route(id: str = '', name: str = '', url: str = ''):
    """Casos UI is the workbench focused on browser tests; a view of a component starts a new one at its route."""
    _to_workbench(focus='ui', item=id, name=name, url=url)


def workspace_redirect(case: str = '', method: str = '', path: str = '', environment: str = '', module: str = ''):
    """The old Workspace is the workbench now (E6.2b-2b): old links keep working."""
    _to_workbench(item=case, method=method, path=path, environment=environment, module=module)


def lab_redirect():
    ui.navigate.to(ROUTE)


def register() -> None:
    protected_page(ROUTE)(workbench_route)
    protected_page('/cases')(cases_route)
    protected_page('/cases/edit')(case_edit_route)
    protected_page('/suites/edit')(flow_edit_route)
    protected_page('/suite-groups/edit')(suite_edit_route)
    protected_page('/chat')(chat_route)
    protected_page('/ui-cases')(ui_cases_route)
    protected_page('/workspace')(workspace_redirect)
    protected_page('/lab')(lab_redirect)
