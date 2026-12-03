"""The workbench (E6.2b-2b, E6.2b-2c): one screen to explore and to keep what is worth keeping, in three zones —
the tree of the project's tests (grouped by component) and the person's own history (exploration) | the open tabs,
each with the editor of its kind (an API request, a browser test) and its result | the inspector (details, links and
the panels of the tab's kind).

Two ways in (soft focus): the full workbench (`/workbench`) mixes every kind — where mixed flows are built — and
«Casos API» / «Casos UI» open it focused on one kind: the tree, the new tabs and the panels are only of that kind,
with «Abrir en el banco completo» to widen it without losing what is open. Each way in remembers its own tabs, per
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

import copy
import datetime as dt
import json
import uuid
from urllib.parse import urlencode

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, confirm, guard, key_value_rows
from feid_quality.entrypoints.web.design_system.components.preferences import remembered
from feid_quality.entrypoints.web.shared import execution_detail, report_export, run_follow

from feid_quality.entrypoints.web.shared.widgets import assertion_rows
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

from . import collections_view, composite_editor, conversation, drafts, panels, ui_editor
from .context import WorkbenchContext
from feid_quality.shared_kernel.http import HTTP_METHODS as _HTTP_METHODS

ROUTE = '/workbench'
FOCUS = {'': ('Banco de trabajo', ROUTE), 'api': ('Casos API', '/cases'), 'ui': ('Casos UI', '/ui-cases'),
         'chat': ('Conversaciones', '/chat')}
FOCUS_LABELS = {'api': ('Solo peticiones API', 'Nueva petición API'), 'ui': ('Solo pruebas UI', 'Nueva prueba UI'),
                'chat': ('Solo conversaciones', 'Nueva conversación')}
KIND_OF_STEP = {'api': 'HTTP', 'ui': 'UI', 'chat': 'CONVERSATION'}   # tab kind -> implementation / session kind
KIND_ICONS_OF_TAB = {'ui': 'web', 'chat': 'forum', 'flow': 'account_tree', 'suite': 'folder_special'}
HTTP_METHODS = list(_HTTP_METHODS)
GENERATE_MODES = {'exact': 'Respuesta exacta (ignorando campos volátiles)', 'structure': 'Solo estructura (JSON Schema)',
                  'status': 'Solo código HTTP'}
HEADER_SUGGESTIONS = (('+ Content-Type', 'Content-Type', 'application/json'), ('+ Accept', 'Accept', 'application/json'),
                      ('+ Bearer', 'Authorization', 'Bearer {{secret:TOKEN}}'))
METHOD_TONE = {'GET': 'positive', 'POST': 'primary', 'PUT': 'attention', 'PATCH': 'accent', 'DELETE': 'negative'}
KIND_ICONS = {'UI': 'web', 'CONVERSATION': 'forum'}
NO_MODULE = 'Sin componente'


EXTRACTION_SOURCES = {'json': 'Body (JSONPath)', 'header': 'Header', 'status': 'Código HTTP',
                      'regex': 'Body (regex)'}
EXTRACTION_PATHS = {'json': 'Ruta ($.token)', 'header': 'Nombre del header',
                    'regex': 'Expresión (el primer grupo, o todo)'}


def _method_badge(method):
    return badge(method or '—', METHOD_TONE.get(method, 'neutral'), classes='w-14 justify-center text-xs')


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


def workbench_page(item: str = '', method: str = '', path: str = '', environment: str = '', module: str = '',
                   focus: str = '', name: str = '', url: str = '', flow: str = '', suite: str = '', new: str = ''):
    focus = focus if focus in FOCUS else ''
    title, route = FOCUS[focus]
    with frame(title, route, wide=True):
        prefill = None
        if not item and method:
            prefill = ('api', (method, path, environment, module))
        elif not item and focus == 'ui' and (name or url):
            prefill = ('ui', (name, url, module))
        elif flow or suite:
            prefill = ('flow', flow) if flow else ('suite', suite)
        elif new in drafts.KINDS and (not focus or new == focus):
            prefill = ('new', new)
        _Workbench('' if prefill and prefill[0] in ('flow', 'suite') else focus).build(item, prefill)


def _tabs_key(actor_id, focus):
    return f'workbench_tabs:{actor_id}' + (f':{focus}' if focus else '')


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
                    and (not focus or drafts.kind_of(saved['draft']) == focus):
                if not same_version and drafts.kind_of(saved['draft']) in drafts.COMPOSITES:
                    continue    # a flow or suite remembered in another shape reopens from the tree instead
                self.tabs.append(self._tab(saved['draft'], saved.get('clean') if same_version else None, saved.get('id')))
        if not self.tabs:
            self.tabs.append(self._tab(drafts.new_draft(self.default_kind)))
        active = (stored or {}).get('active')
        self.active = active if any(t['id'] == active for t in self.tabs) else self.tabs[0]['id']
        self.tree_mode, self._set_tree_mode = remembered('workbench_tree_mode', 'saved')
        self.inspector_tab, self._set_inspector_tab = remembered('workbench_inspector_tab', 'details')
        self.query = ''
        self.extensions = panels.EXTENSIONS + conversation.EXTENSIONS
        self._persisted = None
        self._dirty_seen = None
        self.W = {}

    # ------------------------------------------------------------------ what the tabs choose from

    def environments(self):
        """[{id, name, project_id, base_url}] of every project the person sees: a request can go to any of them."""
        return [{'id': e['id'], 'name': e['name'], 'project_id': e['project_id'], 'base_url': e['base_url']}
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
    def default_kind(self):
        return self.focus or 'api'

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
        state = {'tabs': [{'id': t['id'], 'draft': t['draft'], 'clean': t['clean']} for t in self.tabs],
                 'active': self.active, 'version': drafts.FINGERPRINT_VERSION}
        text = json.dumps(state, sort_keys=True, default=str)
        if text != self._persisted:
            self._persisted = text
            self._store(json.loads(text))

    def _tick(self):
        """Every few seconds: remember the drafts and redraw the tab strip when a tab became (un)changed — never
        on each keystroke, which would recreate the input being typed in."""
        self.persist()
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

    def widen(self):
        """«Abrir en el banco completo»: the focused tabs join the full workbench's (none is duplicated)."""
        self.persist()
        full, set_full = remembered(_tabs_key(self.actor, ''), {})
        tabs = list((full or {}).get('tabs') or [])
        known = {((t.get('draft') or {}).get('source') or {}).get('id') for t in tabs} - {None}
        for tab in self.tabs:
            source_id = (tab['draft'].get('source') or {}).get('id')
            if source_id and source_id in known:
                continue
            if not source_id and not self._dirty(tab) and tab['result'] is None:
                continue     # an untouched blank tab is not worth carrying
            tabs.append({'id': tab['id'], 'draft': tab['draft'], 'clean': tab['clean']})
        set_full(json.loads(json.dumps({'tabs': tabs, 'active': self.active}, default=str)))
        ui.navigate.to(ROUTE)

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
                                explore=explore, open_saved=self.open_conversation)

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
                'execution.requests.send', {'request': drafts.request_of(draft), 'implementation_id': counted},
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

    def copy_curl(self):
        ui.clipboard.write(session.invoke('execution.requests.curl', {'request': drafts.request_of(self.tab['draft'])},
                                         project_id=self.pid)['command'])
        ui.notify('Comando curl copiado', type='positive')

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
        ui.keyboard(on_key=self._key, ignore=[])
        with ui.element('div').classes('w-full').style('height: calc(100vh - 50px)'):
            with ui.splitter(value=left, limits=(12, 35), on_change=lambda e: set_left(e.value)) \
                    .classes('w-full').style('height:100%') as outer:
                with outer.before:
                    with ui.element('div').classes('layout-pane'):
                        self._draw_tree()
                with outer.after:
                    with ui.splitter(value=right, limits=(45, 85), on_change=lambda e: set_right(e.value)) \
                            .classes('w-full').style('height:100%') as inner:
                        with inner.before:
                            with ui.column().classes('w-full no-wrap gap-0 ltw-capture-pane').style('height:100%'):
                                self.strip_view()
                                with ui.column().classes('w-full grow no-wrap gap-0').style('min-height:0'):
                                    self.editor_view()
                        with inner.after:
                            with ui.element('div').classes('layout-pane'):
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
        with ui.column().classes('w-full gap-1 p-2 no-wrap'):
            if self.focus:
                with ui.row().classes('w-full items-center gap-1 no-wrap'):
                    badge(FOCUS_LABELS[self.focus][0], 'primary', classes='text-xs').mark('wb-focus')
                    ui.space()
                    ui.button('Banco completo', icon='open_in_full', on_click=self.widen) \
                        .props('flat dense size=sm no-caps').mark('wb-widen') \
                        .tooltip('Abrir en el banco completo: todos los tipos de prueba y los flujos, con lo que '
                                 'tienes abierto')
            ui.toggle({'saved': 'Pruebas', 'collections': 'Colecciones', 'history': 'Historial'}, value=self.tree_mode,
                      on_change=lambda e: set_mode(e.value)).props('dense no-caps spread').classes('w-full') \
                .mark('wb-tree-mode')
            ui.input(placeholder='Buscar').props('outlined dense clearable').classes('w-full').mark('wb-search') \
                .on_value_change(lambda e: (setattr(self, 'query', e.value or ''), self.tree_list.refresh()))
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
        kinds = {KIND_OF_STEP[self.focus]} if self.focus else {'HTTP', 'UI', 'CONVERSATION'}
        implementations = [i for i in session.invoke('materialization.implementations.list', {'standalone': True},
                                                     project_id=self.pid)['implementations']
                           if i['kind'] in kinds and (not query or query in i['title'].lower())]
        flows = [] if self.focus else \
            [w for w in session.invoke('materialization.workflows.list', {}, project_id=self.pid)['workflows']
             if not query or query in w['title'].lower()]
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
                    row = ui.row().classes('items-center w-full no-wrap gap-1 cursor-pointer px-1 rounded '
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
        row = ui.row().classes('items-center w-full no-wrap gap-1 cursor-pointer px-1 rounded hover:bg-gray-100'
                               + (' bg-blue-50' if is_active else '')).mark(f'wb-saved-{implementation["id"]}')
        row.on('click', lambda _, i=implementation: guard(lambda: self.open_implementation(i))())
        kind = implementation['kind']
        with row:
            if kind in KIND_ICONS:
                ui.icon(KIND_ICONS[kind], color='primary', size='sm')
            else:
                technical = (implementation.get('steps') or [{}])[0].get('technical') or {}
                _method_badge(technical.get('method', 'GET'))
            ui.label(implementation['title']).classes('text-sm grow truncate' + (' font-medium' if is_open else ''))
            if implementation.get('specification_id'):
                ui.icon('link', size='xs', color='grey').tooltip('Implementa un caso de prueba')
            composing = drafts.kind_of(self.tab['draft'])
            if (composing == 'flow' and kind in ('HTTP', 'UI')) or (composing == 'suite' and kind == 'HTTP'):
                ui.button(icon='add').props('flat round dense size=xs color=primary') \
                    .on('click.stop', lambda _, x=implementation: guard(lambda: self.add_to_composite('implementation', x))()) \
                    .tooltip('Agregar al flujo o a la suite abierta').mark('wb-tree-add')

    def _draw_history(self):
        records = session.invoke('exploration.records.list', {'query': self.query[:255], 'limit': 200,
                                                             'kind': KIND_OF_STEP.get(self.focus)},
                                project_id=self.pid)['records']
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
            row = ui.row().classes('items-center w-full no-wrap gap-1 cursor-pointer px-1 rounded hover:bg-gray-100'
                                   + (' bg-blue-50' if selected == record['id'] else '')).mark('wb-history-item')
            row.on('click', lambda _, r=record: guard(lambda: self.open_record(r))())
            is_ui = record.get('kind') == 'UI'
            is_chat = record.get('kind') == 'CONVERSATION'
            with row:
                if is_ui or is_chat:
                    ui.icon('forum' if is_chat else 'web', color='primary', size='sm')
                else:
                    _method_badge((record['request'] or {}).get('method'))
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
        removed = session.invoke('exploration.records.clear', {'kind': KIND_OF_STEP.get(self.focus)},
                                project_id=self.pid)['removed']
        ui.notify(f'{removed} petición(es) quitadas del historial', type='positive')
        self.tree_list.refresh()

    # ------------------------------------------------------------------ center: tabs, request and response

    def _draw_strip(self):
        with ui.row().classes('w-full items-end gap-0 no-wrap px-1 pt-1').style(
                'overflow-x:auto;border-bottom:1px solid #e5e7eb;min-height:38px'):
            for tab in self.tabs:
                draft, active = tab['draft'], tab['id'] == self.active
                chip = ui.row().classes('items-center gap-1 no-wrap px-2 py-1 cursor-pointer rounded-t').style(
                    'max-width:220px;' + ('background:#fff;border:1px solid #e5e7eb;border-bottom-color:#fff;'
                                          'margin-bottom:-1px' if active else 'color:#6b7280')).mark('wb-tab')
                chip.on('click', lambda _, i=tab['id']: self.focus_tab(i))
                with chip:
                    if (draft.get('source') or {}).get('type') == 'collection_item':
                        ui.icon('bookmark', size='xs', color='accent').tooltip('De una colección')
                    if drafts.kind_of(draft) in KIND_ICONS_OF_TAB:
                        ui.icon(KIND_ICONS_OF_TAB[drafts.kind_of(draft)], size='xs', color='primary')
                    else:
                        method = draft.get('method') or 'GET'
                        ui.label(method).classes('text-xs font-semibold').style(
                            f'color:var(--q-{METHOD_TONE.get(method, "grey")}, #6b7280)')
                    ui.label(drafts.title_of(draft)).classes('text-sm truncate')
                    if self._dirty(tab) and drafts.is_saved(draft.get('source')):
                        ui.label('●').classes('text-xs text-amber-600').tooltip('Cambios sin guardar')
                    ui.button(icon='close').props('flat round dense size=xs color=grey') \
                        .on('click.stop', lambda _, i=tab['id']: self.close_tab(i)).mark('wb-tab-close')
            if self.focus:
                ui.button(icon='add', on_click=lambda: self.new_tab()).props('flat round dense size=sm') \
                    .classes('ml-1 mb-1').tooltip(FOCUS_LABELS[self.focus][1]).mark('wb-new-tab')
            else:
                with ui.button(icon='add').props('flat round dense size=sm').classes('ml-1 mb-1') \
                        .tooltip('Nueva pestaña').mark('wb-new-tab'):
                    with ui.menu():
                        for kind, label in drafts.KINDS.items():
                            ui.menu_item(label, on_click=lambda _, k=kind: self.new_tab(k)).mark(f'wb-new-{kind}')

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

    def _draw_chips(self):
        found = session.invoke('execution.requests.placeholders', {'request': drafts.request_of(self.tab['draft'])},
                               project_id=self.pid)
        defined, automatic, missing = found['defined'], found['automatic'], found['missing']
        if not defined and not automatic and not missing:
            return
        with ui.row().classes('px-3 gap-1 items-center'):
            ui.label('Variables:').classes('text-xs text-gray-500')
            for name in defined:
                badge('{{' + name + '}}', 'positive', classes='text-xs')
            for name in automatic:
                badge('{{' + name + '}}', 'neutral', classes='text-xs').tooltip('Se calcula sola en cada envío')
            for name in missing:
                badge('{{' + name + '}} sin valor', 'warning', classes='text-xs') \
                    .tooltip('Defínela en la pestaña Variables o en el ambiente')

    def _draw_editor(self):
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
        with ui.row().classes('w-full items-center gap-2 no-wrap px-3 pt-2'):
            ui.input(placeholder='Petición sin nombre').props('borderless dense').classes('text-lg font-medium grow') \
                .bind_value(draft, 'name').mark('wb-name')
            self.source_view()
            ui.button('Conectividad', icon='network_check', on_click=guard(self.probe)).props('flat dense no-caps') \
                .tooltip('Probar conectividad de esta URL (DNS/TCP/TLS/HTTP)')
            ui.button(icon='terminal', on_click=guard(self.copy_curl)).props('flat round dense').tooltip('Copiar como curl')
            for extension in self.extensions_for('toolbar'):
                extension.render(context)
            ui.button('Guardar', icon='save', on_click=guard(self.save)).props('outline dense no-caps color=primary') \
                .mark('wb-save').tooltip('Actualiza lo abierto, o lo crea en el proyecto activo')
        with ui.row().classes('w-full items-center gap-2 no-wrap px-3'):
            options = {'': 'URL completa', **{e['id']: f'{self.projects.get(e.get("project_id"), "sin proyecto")} · '
                                                        f'{e["name"]}' for e in environments}}
            if draft.get('env_id') not in options:
                draft['env_id'] = ''
            ui.select(options, label='Ambiente').props('outlined dense options-dense').classes('w-40') \
                .bind_value(draft, 'env_id').mark('wb-env')
            ui.select(HTTP_METHODS, label='Método').props('outlined dense').classes('w-24').bind_value(draft, 'method')
            ui.select(['https', 'http'], label='Proto.').props('outlined dense').classes('w-20') \
                .bind_value(draft, 'scheme').bind_visibility_from(draft, 'env_id', backward=lambda v: not v)
            url = ui.input(placeholder='ejemplo.com/api/recurso  ·  admite {{variables}}  ·  Ctrl+Enter para enviar') \
                .props('outlined dense').classes('grow').bind_value(draft, 'url').mark('wb-url')

            def follow(event):
                value = (event.value or '').strip().lower()
                for candidate in ('https', 'http'):
                    if value.startswith(candidate + '://') and draft['scheme'] != candidate:
                        draft['scheme'] = candidate
                self.chips_view.refresh()
            url.on_value_change(follow)
            self.W['send'] = ui.button('Enviar', icon='send', on_click=guard(self.send)).props('color=primary') \
                .mark('wb-send')
        self.chips_view()
        with ui.splitter(horizontal=True, value=42, limits=(15, 85)).classes('w-full grow').style('min-height:0') as split:
            with split.before:
                self.request_view()
            with split.after:
                with ui.column().classes('w-full no-wrap gap-0').style('height:100%;overflow:auto'):
                    self.response_view()

    def _draw_request(self):
        tab = self.tab
        draft = tab['draft']
        names = ('Params', 'Headers', 'Body', 'Pruebas', 'Variables', 'Ajustes')
        chosen = tab.get('req_tab') if tab.get('req_tab') in names else 'Params'
        with ui.tabs(value=chosen, on_change=lambda e: tab.__setitem__('req_tab', e.value)) \
                .props('dense align=left no-caps').classes('px-2') as tabs:
            for name in names:
                ui.tab(name).mark(f'wb-req-{name.lower()}')
        with ui.tab_panels(tabs, value=chosen).classes('w-full').props('keep-alive'):
            with ui.tab_panel('Params').classes('p-2'):
                ui.label('Se combinan con los que escribas en la URL.').classes('text-xs text-gray-500')
                key_value_rows(lambda: draft['query'], 'Parámetro', 'Valor', lambda: self.chips_view.refresh())
            with ui.tab_panel('Headers').classes('p-2'):
                ui.label('Las filas desactivadas se conservan pero no se envían. La autenticación del ambiente se '
                         'agrega sola.').classes('text-xs text-gray-500')
                key_value_rows(lambda: draft['headers'], 'Header', 'Valor', lambda: self.chips_view.refresh(),
                               HEADER_SUGGESTIONS)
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

    def _draw_body(self, tab):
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
            ui.label('Body JSON').classes('font-medium')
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
            self.W['tests_refresh']()
            ui.notify(f'{len(draft["assertions"])} prueba(s) generadas desde la respuesta', type='positive')
        ui.button('Generar pruebas', icon='auto_fix_high', on_click=guard(generate)).props('outline dense no-caps') \
            .mark('wb-generate-tests')
        ui.label('Se reemplazan las pruebas actuales. Los campos que suelen cambiar se rellenan tras enviar.') \
            .classes('text-xs text-gray-500')
        ui.separator()

        def add_contract():
            found = session.invoke('execution.requests.contract_rule',
                                   {'request': drafts.request_of(draft), 'component_id': draft.get('module_id')},
                                   project_id=self.pid)
            if not found['rule']:
                raise ValueError(found['problem'])
            draft['assertions'] = [r for r in draft['assertions'] if r != found['rule']] + [found['rule']]
            self.W['tests_refresh']()
            ui.notify(f'Validación del contrato agregada: {found["operation"]} de «{found["component"]}»',
                      type='positive')
        ui.button('Agregar validación del contrato', icon='verified', on_click=guard(add_contract)) \
            .props('outline dense no-caps').mark('wb-contract-rule') \
            .tooltip('Valida la respuesta contra el JSON Schema que declara el contrato de su componente')

    def _draw_variables(self, tab):
        draft = tab['draft']
        ui.label('Usa {{nombre}} en URL, headers, query o body. {{secret:NOMBRE}} toma el valor del almacén seguro.') \
            .classes('text-xs text-gray-500')
        key_value_rows(lambda: draft['variables'], 'Variable', 'Valor', lambda: self.chips_view.refresh())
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
            with ui.column().classes('w-full items-center justify-center text-gray-400 gap-1').style('min-height:200px'):
                ui.icon('send', size='xl')
                ui.label('Escribe una URL y pulsa Enviar (Ctrl+Enter).')
                ui.label('Lo que envías queda en tu historial; «Guardar» lo conserva en el proyecto.').classes('text-sm')
            return
        if result is not None:
            with ui.row().classes('items-center gap-3 px-3 py-2'):
                _status_chip(result.get('http_status'), result.get('status') == 'error').classes('text-base')
                if result.get('status') == 'error':
                    ui.label(result.get('error') or 'Error').classes('text-red-700 text-sm')
                else:
                    ui.label(f'{result.get("duration_ms")} ms · {result.get("size", 0)} caracteres') \
                        .classes('text-sm text-gray-600')
                rules = result.get('assertions') or []
                if rules:
                    ok = sum(1 for a in rules if a['passed'])
                    badge(f'{ok}/{len(rules)} pruebas', 'positive' if ok == len(rules) else 'negative', classes='text-xs')
                if tab['run']:   # only for a fresh send, not a response loaded from history
                    ui.button('Ver detalle y evidencia', icon='fact_check', on_click=guard(self.show_execution)) \
                        .props('flat dense size=sm no-caps color=grey-8').mark('wb-evidence')
        available = ['Cuerpo', 'Headers', 'Pruebas', 'Diff'] if result is not None else []
        if tab['conn']:
            available.append('Conectividad')
        if tab['resp_tab'] not in available:
            tab['resp_tab'] = available[0]
        with ui.tabs(value=tab['resp_tab'], on_change=lambda e: tab.__setitem__('resp_tab', e.value)) \
                .props('dense align=left no-caps').classes('px-2') as tabs:
            for name in available:
                ui.tab(name).mark(f'wb-resp-{name.lower()}')
        with ui.tab_panels(tabs, value=tab['resp_tab']).classes('w-full grow').props('keep-alive'):
            if result is not None:
                with ui.tab_panel('Cuerpo').classes('p-2'):
                    body = result.get('body') or ''
                    try:
                        parsed = json.loads(body)
                    except ValueError:
                        parsed = None
                    if parsed is not None:
                        ui.toggle(['Texto', 'Árbol'], value=tab['view'], on_change=lambda e: (
                            tab.__setitem__('view', e.value), self.response_view.refresh())).props('dense no-caps')
                    if tab['view'] == 'Árbol' and parsed is not None:
                        ui.json_editor({'content': {'json': parsed}, 'readOnly': True}).classes('w-full')
                    else:
                        ui.code((drafts.pretty(body) if parsed is not None else body)[:200000] or '(vacío)',
                                language='json' if parsed is not None else 'text').classes('w-full').mark('wb-resp-body')
                    if (result.get('size') or 0) > len(body):
                        ui.label(f'Se muestran los primeros {len(body):,} de {result["size"]:,} caracteres: las pruebas '
                                 'se evaluaron con la respuesta completa.'.replace(',', '.')) \
                            .classes('text-xs text-amber-700').mark('wb-resp-cut')
                    if tab['volatile']:
                        ui.label('Campos que suelen cambiar: ' + ', '.join(tab['volatile'])).classes('text-xs text-amber-700')
                with ui.tab_panel('Headers').classes('p-2'):
                    for key, value in (result.get('headers') or {}).items():
                        with ui.row().classes('gap-2 no-wrap'):
                            ui.label(key).classes('font-mono text-sm font-medium')
                            ui.label(str(value)).classes('font-mono text-sm text-gray-700')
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
        tabs = [('details', 'Detalles', 'info'), ('links', 'Vínculos', 'link')] + \
               [(e.id, e.label, e.icon) for e in panels]
        chosen = self.inspector_tab if any(t[0] == self.inspector_tab for t in tabs) else 'details'

        def pick(value):
            self.inspector_tab = value
            self._set_inspector_tab(value)
        with ui.tabs(value=chosen, on_change=lambda e: pick(e.value)) \
                .props('dense no-caps align=left outside-arrows mobile-arrows').classes('w-full') as strip:
            for key, label, icon in tabs:
                ui.tab(key, label, icon).mark(f'wb-inspector-{key}')
        context = self.context()
        with ui.tab_panels(strip, value=chosen).classes('w-full'):
            with ui.tab_panel('details').classes('p-3 gap-2'):
                self._draw_details()
            with ui.tab_panel('links').classes('p-3 gap-2'):
                self._draw_links()
            for extension in panels:
                with ui.tab_panel(extension.id).classes('p-3 gap-2'):
                    extension.render(context)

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
        with ui.row().classes('gap-1 mt-2'):
            ui.button('Guardar', icon='save', on_click=guard(self.save)).props('color=primary dense no-caps') \
                .mark('wb-details-save')
            if saved:
                ui.button('Guardar como nueva', icon='content_copy', on_click=guard(lambda: self.save(as_new=True))) \
                    .props('outline dense no-caps').mark('wb-save-as-new')
                ui.button(icon='delete', on_click=self.delete).props('flat dense color=negative') \
                    .tooltip('Eliminar del proyecto').mark('wb-delete')
                kind = {'implementation': 'case', 'suite': 'suite'}.get(source['type'])
                if kind:
                    with ui.button(icon='assessment').props('flat dense').tooltip('Reporte: cómo le ha ido')                             .mark('wb-report'), ui.menu().props('auto-close'), ui.column().classes('p-2 gap-1'):
                        report_export.menu_items(project_id, {'kind': kind, 'ids': [source['id']]})
        if drafts.kind_of(draft) in drafts.ITEM_KINDS:
            ui.button('Agregar a una colección', icon='bookmark_add',
                      on_click=guard(lambda: collections_view.add_tab(self))).props('flat dense no-caps') \
                .tooltip('Una copia para tenerla a mano, con su respuesta fijada si quieres; nunca cuenta') \
                .mark('wb-keep-tab')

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
