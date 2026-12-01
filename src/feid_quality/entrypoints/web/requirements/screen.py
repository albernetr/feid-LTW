"""The requirements screen (E5.5): the list of a project's requirements and one requirement's page. The form is
drawn from the requirement's `FieldSchema` (`schema_form`), so what the Designer shapes is what is captured; the
lifecycle and the version history are visible; its test cases, export and assistant are in `panels`, importing and
the matrix in `importing`. Talks only to capabilities (R4), through the web session."""
from __future__ import annotations

import copy

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, confirm, empty_state, guard
from feid_quality.entrypoints.web.design_system.components.schema_form import declared_values, placed_keys, schema_form

from feid_quality.entrypoints.web.shared import assistant_memory, people
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

from . import importing, panels
from .context import FormHandle, PageContext

ROUTE = '/stories'
STATUS_LABELS = {'DRAFT': 'Borrador', 'IN_REVIEW': 'En revisión', 'APPROVED': 'Aprobado', 'ACTIVE': 'Activo',
                 'DEPRECATED': 'Obsoleto', 'ARCHIVED': 'Archivado'}
STATUS_TONES = {'DRAFT': 'neutral', 'IN_REVIEW': 'warning', 'APPROVED': 'positive', 'ACTIVE': 'primary',
                'DEPRECATED': 'attention', 'ARCHIVED': 'neutral'}
FREE_STATUSES = ('DRAFT', 'IN_REVIEW', 'ACTIVE', 'DEPRECATED')
TYPE_LABELS = {'BUSINESS': 'Negocio', 'FUNCTIONAL': 'Funcional', 'NON_FUNCTIONAL': 'No funcional',
               'TECHNICAL': 'Técnico', 'REGULATORY': 'Regulatorio', 'CONSTRAINT': 'Restricción'}
PRIORITY_LABELS = {'CRITICAL': 'Crítica', 'HIGH': 'Alta', 'MEDIUM': 'Media', 'LOW': 'Baja'}
ORIGIN_LABELS = {'USER': 'persona', 'AGENT': 'agente', 'MIGRATION': 'migración'}


def _invoke(capability, payload=None, project_id=None):
    return session.invoke(capability, payload, project_id=project_id)


def _features(project_id):
    return {f['id']: f['name'] for f in _invoke('projects.features.list', {}, project_id)['features']}


def _summary(text):
    """A version's change summary in words (a transition records the status code)."""
    if text and text.startswith('Estado: '):
        code = text[len('Estado: '):]
        return f'Estado: {STATUS_LABELS.get(code, code)}'
    return text or 'Cambio'


def _notify_error(exc):
    ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)


# --------------------------------------------------------------------------- list

def requirements_list():
    with frame('Requisitos', ROUTE, doc_style=True):
        pid = require_project()
        if not pid:
            return
        with ui.row().classes('items-center gap-2'):
            ui.button('Nuevo requisito', icon='add', on_click=lambda: ui.navigate.to(f'{ROUTE}/edit')) \
                .props('color=primary').mark('requirements-new')
            ui.button('Importar', icon='upload_file', on_click=lambda: importing.open_import(pid)) \
                .props('outline color=primary').mark('stories-import')
            ui.button('Exportar matriz', icon='table_view', on_click=lambda: importing.open_export_matrix(pid)) \
                .props('outline color=primary').mark('stories-export-matrix')
        found = _invoke('requirements.list', {}, pid)['requirements']
        if not found:
            empty_state('Todavía no hay requisitos en este proyecto. Crea el primero o impórtalos.')
            return
        features = _features(pid)
        found.sort(key=lambda r: r['updated_at'], reverse=True)

        def row(r):
            return {'id': r['id'], 'code': r.get('code') or '—', 'title': r['title'],
                    'type': TYPE_LABELS.get(r['requirement_type'], r['requirement_type']),
                    'status': STATUS_LABELS.get(r['lifecycle_status'], r['lifecycle_status']),
                    'status_key': r['lifecycle_status'],
                    'priority': PRIORITY_LABELS.get(r['priority'], r['priority']),
                    'feature': features.get(r['feature_id'], '—'), 'criteria': len(r['criteria']),
                    'version': r['version'], 'updated': str(r['updated_at'])[:16].replace('T', ' ')}

        state = {'text': '', 'status': None, 'feature': None}

        def visible():
            text = state['text'].strip().lower()
            return [row(r) for r in found
                    if (not text or text in r['title'].lower() or text in (r.get('code') or '').lower())
                    and (not state['status'] or r['lifecycle_status'] == state['status'])
                    and (not state['feature'] or r['feature_id'] == state['feature'])]

        def apply_filter(key, value):
            state[key] = value
            table.rows = visible()
            table.update()

        with ui.row().classes('items-center gap-2 w-full'):
            ui.input(placeholder='Buscar por código o título').props('outlined dense clearable').classes('w-72') \
                .on_value_change(lambda e: apply_filter('text', e.value or '')).mark('requirements-search')
            ui.select({None: 'Todos los estados', **STATUS_LABELS}, value=None, label='Estado') \
                .props('outlined dense').classes('w-48').on_value_change(lambda e: apply_filter('status', e.value)) \
                .mark('requirements-filter-status')
            ui.select({None: 'Todas las funcionalidades', **features}, value=None, label='Funcionalidad') \
                .props('outlined dense').classes('w-60').on_value_change(lambda e: apply_filter('feature', e.value))
            ui.space()
            ui.label(f'{len(found)} requisito(s)').classes('text-sm text-gray-500')
        columns = [
            {'name': 'code', 'label': 'Código', 'field': 'code', 'align': 'left', 'sortable': True},
            {'name': 'title', 'label': 'Título', 'field': 'title', 'align': 'left', 'sortable': True},
            {'name': 'type', 'label': 'Tipo', 'field': 'type', 'align': 'left', 'sortable': True},
            {'name': 'status', 'label': 'Estado', 'field': 'status', 'align': 'left', 'sortable': True},
            {'name': 'priority', 'label': 'Prioridad', 'field': 'priority', 'align': 'left', 'sortable': True},
            {'name': 'feature', 'label': 'Funcionalidad', 'field': 'feature', 'align': 'left', 'sortable': True},
            {'name': 'criteria', 'label': 'Criterios', 'field': 'criteria', 'sortable': True},
            {'name': 'version', 'label': 'Versión', 'field': 'version', 'sortable': True},
            {'name': 'updated', 'label': 'Actualizado', 'field': 'updated', 'align': 'left', 'sortable': True},
        ]
        table = ui.table(columns=columns, rows=visible(), row_key='id', pagination=20).classes('w-full cursor-pointer') \
            .mark('requirements-table')
        table.add_slot('body-cell-status', '''
            <q-td :props="props"><q-badge :color="{DRAFT:'grey',IN_REVIEW:'warning',APPROVED:'positive',ACTIVE:'primary',
              DEPRECATED:'orange',ARCHIVED:'grey'}[props.row.status_key]">{{ props.value }}</q-badge></q-td>''')
        table.on('rowClick', lambda e: ui.navigate.to(f'{ROUTE}/edit?id={e.args[1]["id"]}'))


# --------------------------------------------------------------------------- one requirement

def _criteria_state(criteria):
    result = []
    for c in criteria or []:
        attributes = c.get('attributes') or {}
        result.append({'id': c.get('id'), 'code': c.get('code'), 'text': c.get('text') or '',
                       'given': attributes.get('given', ''), 'when': attributes.get('when', ''),
                       'then': attributes.get('then', ''), 'legacy': attributes.get('legacy'),
                       'gherkin': c.get('format') == 'GHERKIN'})
    return result


def _criteria_payload(criteria):
    payload = []
    for c in criteria:
        item = {'text': c.get('text') or ''}
        if c.get('gherkin'):
            item.update(given=c.get('given') or '', when=c.get('when') or '', then=c.get('then') or '')
        if c.get('id'):
            item['id'] = c['id']
        if c.get('legacy'):
            item['legacy'] = c['legacy']
        payload.append(item)
    return payload


def _edit(requirement_id: str = ''):
    with frame('Requisito' if requirement_id else 'Nuevo requisito', ROUTE, full_width=True, doc_style=True):
        pid = require_project()
        if not pid:
            return
        current = None
        if requirement_id:
            try:
                current = _invoke('requirements.get', {'requirement_id': requirement_id}, pid)
            except ValueError:
                ui.link('← Volver a Requisitos', ROUTE).classes('text-sm')
                ui.label('Este requisito ya no existe en el proyecto activo.').classes('text-amber-700')
                return
        _page(pid, current)


def _page(pid, current):
    others = [r for r in _invoke('requirements.list', {}, pid)['requirements'] if not current or r['id'] != current['id']]
    schemas = [s for s in _invoke('representation.schemas.list', {'artifact_type': 'REQUIREMENT'}, pid)['schemas']
               if s['status'] == 'ACTIVE']
    if current:
        loaded = _invoke('representation.schemas.get', {'key': current['schema_ref'], 'version': current['schema_version']}, pid)
        schema, latest = loaded['field_schema'], max(loaded['versions'])
    else:
        project = _invoke('projects.get', {}, pid)
        default_key = ((project.get('settings') or {}).get('default_templates') or {}).get('user_story') or 'user_story'
        schema = next((s for s in schemas if s['key'] == default_key), None) or \
            next((s for s in schemas if s['key'] == 'user_story'), schemas[0])
        latest = schema['version']

    state = {'title': (current or {}).get('title', ''), 'description': (current or {}).get('description', ''),
             'priority': (current or {}).get('priority', 'MEDIUM'),
             'requirement_type': (current or {}).get('requirement_type', 'FUNCTIONAL'),
             'feature_id': (current or {}).get('feature_id'), 'depends_on': list((current or {}).get('depends_on') or []),
             'attributes': copy.deepcopy((current or {}).get('attributes') or {}),
             'criteria': _criteria_state((current or {}).get('criteria')), 'schema': schema, 'dirty': False}

    def changed():
        state['dirty'] = True

    # ---------------------------------------------------------------- core fields (FIELDs the schema does not own)

    def slot_title(attributes):
        ui.input(attributes.get('label') or 'Título', value=state['title']).props('outlined dense').classes('w-full') \
            .mark('requirement-title').on_value_change(lambda e: (state.__setitem__('title', e.value), changed()))

    def slot_feature(attributes):
        options = {None: '— Sin funcionalidad —', **_features(pid)}
        ui.select(options, value=state['feature_id'] if state['feature_id'] in options else None,
                  label=attributes.get('label') or 'Funcionalidad').props('outlined dense').classes('w-full') \
            .mark('requirement-feature').on_value_change(lambda e: (state.__setitem__('feature_id', e.value), changed()))

    def slot_priority(attributes):
        ui.select(PRIORITY_LABELS, value=state['priority'], label=attributes.get('label') or 'Prioridad') \
            .props('outlined dense').classes('w-full').mark('requirement-priority') \
            .on_value_change(lambda e: (state.__setitem__('priority', e.value), changed()))

    def slot_status(attributes):
        status = (current or {}).get('lifecycle_status', 'DRAFT')
        ui.label(attributes.get('label') or 'Estado').classes('text-sm text-gray-600')
        badge(STATUS_LABELS.get(status, status), STATUS_TONES.get(status, 'neutral'))

    def slot_depends(attributes):
        options = {r['id']: f'{r.get("code") or ""} {r["title"]}'.strip() for r in others}
        ui.select(options, value=[i for i in state['depends_on'] if i in options], multiple=True,
                  label=attributes.get('label') or 'Depende de').props('outlined dense use-chips').classes('w-full') \
            .on_value_change(lambda e: (state.__setitem__('depends_on', list(e.value or [])), changed()))

    def slot_content(attributes):
        ui.textarea(attributes.get('label') or 'Contenido', value=state['description']).props('outlined dense autogrow') \
            .classes('w-full').mark('requirement-description') \
            .on_value_change(lambda e: (state.__setitem__('description', e.value), changed()))

    @ui.refreshable
    def criteria_rows(gherkin_default=False):
        if not state['criteria']:
            ui.label('Ningún criterio todavía.').classes('text-sm text-gray-400')
        for c in state['criteria']:
            with ui.column().classes('w-full gap-1 p-2 border rounded').style('border-color:#e5e7eb') \
                    .mark('requirement-criterion'):
                with ui.row().classes('items-center gap-2 w-full no-wrap'):
                    ui.label(c.get('code') or '•').classes('text-xs text-gray-500 font-mono w-14')
                    ui.toggle({False: 'Texto', True: 'Gherkin'}, value=bool(c['gherkin'])).props('dense no-caps') \
                        .mark('requirement-criterion-gherkin') \
                        .on_value_change(lambda e, c=c: (c.__setitem__('gherkin', e.value), changed(), criteria_rows.refresh()))
                    ui.space()
                    ui.button(icon='delete', on_click=lambda _, c=c: (state['criteria'].remove(c), changed(), criteria_rows.refresh())) \
                        .props('flat round dense color=negative')
                if c['gherkin']:
                    for part, label in (('given', 'Dado'), ('when', 'Cuando'), ('then', 'Entonces')):
                        ui.textarea(label, value=c.get(part) or '').props('outlined dense autogrow').classes('w-full') \
                            .mark(f'requirement-criterion-{part}') \
                            .on_value_change(lambda e, c=c, part=part: (c.__setitem__(part, e.value), changed()))
                else:
                    ui.textarea('Criterio', value=c.get('text') or '').props('outlined dense autogrow').classes('w-full') \
                        .mark('requirement-criterion-text') \
                        .on_value_change(lambda e, c=c: (c.__setitem__('text', e.value), changed()))
        ui.button('Agregar criterio', icon='add', on_click=lambda: (state['criteria'].append(
            {'id': None, 'code': None, 'text': '', 'given': '', 'when': '', 'then': '', 'legacy': None,
             'gherkin': gherkin_default}), changed(), criteria_rows.refresh())) \
            .props('outline dense color=primary').mark('requirement-add-criterion')

    def slot_criteria(attributes, gherkin_default=False):
        criteria_rows(gherkin_default)

    def nothing(attributes):
        pass

    context = PageContext(project_id=pid, requirement=current)

    def slot_test_cases(attributes):
        ui.label(attributes.get('label') or 'Casos de prueba').classes('text-sm text-gray-600')
        panels.test_cases_panel(context)

    def slot_assigned(attributes):
        options = {None: '— Sin asignar —', **{p['id']: p['name'] for p in people.people()}}
        stored = state['attributes'].get('assigned_to')
        ui.select(options, value=stored if stored in options else None, label=attributes.get('label') or 'Asignado a') \
            .props('outlined dense').classes('w-full').on_value_change(lambda e: set_attribute('assigned_to', e.value))

    slots = {'title': slot_title, 'feature_id': slot_feature, 'priority': slot_priority, 'status': slot_status,
             'depends_on': slot_depends, 'content': slot_content, 'criteria': slot_criteria,
             'given': lambda a: slot_criteria(a, True), 'when': nothing, 'then': nothing,
             'linked_test_cases': slot_test_cases, 'assigned_to': slot_assigned}

    # ---------------------------------------------------------------- the form handle the panels work with

    def values():
        return {'title': state['title'], 'description': state['description'], 'priority': state['priority'],
                'feature_id': state['feature_id'], 'attributes': dict(state['attributes']),
                'criteria': _criteria_payload(state['criteria'])}

    def apply(draft):
        for key in ('title', 'description', 'priority', 'feature_id'):
            if key in draft:
                state[key] = draft[key]
        declared = {f['key'] for f in state['schema']['fields']}
        for key, value in (draft.get('attributes') or {}).items():
            if key in declared:
                state['attributes'][key] = value
        if 'criteria' in draft:
            state['criteria'] = _criteria_state([
                {'text': c.get('text', ''), 'format': 'GHERKIN' if (c.get('given') or c.get('when') or c.get('then')) else 'FREE_TEXT',
                 'attributes': {k: c.get(k, '') for k in ('given', 'when', 'then')}} for c in draft['criteria']])
        changed()
        form_view.refresh()

    def set_attribute(key, value):
        state['attributes'][key] = value
        changed()

    context.form = FormHandle(values=values, apply=apply, set_attribute=set_attribute)

    # ---------------------------------------------------------------- actions

    def save():
        if not state['title'].strip():
            raise ValueError('El título es obligatorio')
        fields = state['schema']['fields']
        attributes = declared_values(fields, state['attributes'])
        if not current and 'source' in {f['key'] for f in fields} and not attributes.get('source'):
            attributes['source'] = 'manual'
        payload = {'title': state['title'].strip(), 'description': state['description'] or '',
                   'priority': state['priority'], 'requirement_type': state['requirement_type'],
                   'feature_id': state['feature_id'] or None, 'attributes': attributes,
                   'criteria': _criteria_payload(state['criteria']), 'depends_on': state['depends_on']}
        if current:
            saved = _invoke('requirements.update', {'requirement_id': current['id'], **payload}, pid)
            session.notify_next(f'Guardado (versión {saved["version"]})', type='positive')
            ui.navigate.to(f'{ROUTE}/edit?id={current["id"]}')
        else:
            saved = _invoke('requirements.create', {**payload, 'schema_ref': state['schema']['key']}, pid)
            session.notify_next(f'Requisito creado{" " + saved["code"] if saved.get("code") else ""}', type='positive')
            assistant_memory.keep_new(context.assistant, assistant_memory.REQUIREMENT, saved['id'], pid)
            ui.navigate.to(f'{ROUTE}/edit?id={saved["id"]}')

    def lifecycle(capability, payload, done):
        if state['dirty']:
            raise ValueError('Tienes cambios sin guardar: guárdalos antes de cambiar el estado.')
        _invoke(capability, {'requirement_id': current['id'], **payload}, pid)
        session.notify_next(done, type='positive')
        ui.navigate.to(f'{ROUTE}/edit?id={current["id"]}')

    def remove():
        def really():
            try:
                _invoke('requirements.delete', {'requirement_id': current['id']}, pid)
                session.notify_next('Requisito eliminado', type='positive')
                ui.navigate.to(ROUTE)
            except Exception as exc:
                _notify_error(exc)
        confirm(f'¿Eliminar «{current["title"]}»? No se puede deshacer.', really)

    def archive():
        def really():
            try:
                lifecycle('requirements.archive', {}, 'Requisito archivado')
            except Exception as exc:
                _notify_error(exc)
        confirm(f'¿Archivar «{current["title"]}»? Deja de estar vigente, sin perder su historia.', really, 'Archivar')

    # ---------------------------------------------------------------- header

    status = (current or {}).get('lifecycle_status', 'DRAFT')
    with ui.row().classes('items-center gap-2 w-full no-wrap'):
        ui.link('← Requisitos', ROUTE).classes('text-sm')
        if current and current.get('code'):
            ui.label(current['code']).classes('font-mono text-gray-500').mark('requirement-code')
        ui.label(current['title'] if current else 'Nuevo requisito').classes('text-lg font-semibold truncate')
        if current:
            badge(STATUS_LABELS.get(status, status), STATUS_TONES.get(status, 'neutral')).mark('requirement-status')
            ui.label(f'v{current["version"]}').classes('text-xs text-gray-400').mark('requirement-version')
        ui.space()
        if current and status != 'ARCHIVED':
            with ui.button('Mover a', icon='swap_horiz').props('outline dense no-caps').mark('requirement-move'):
                with ui.menu():
                    for to in FREE_STATUSES:
                        if to != status:
                            ui.menu_item(STATUS_LABELS[to], on_click=guard(
                                lambda to=to: lifecycle('requirements.transition', {'to': to}, f'Estado: {STATUS_LABELS[to]}'))) \
                                .mark(f'requirement-move-{to}')
            if status != 'APPROVED':
                ui.button('Aprobar', icon='verified', on_click=guard(
                    lambda: lifecycle('requirements.approve', {}, 'Requisito aprobado'))) \
                    .props('outline dense no-caps color=positive').mark('requirement-approve')
        ui.button('Guardar' if current else 'Crear requisito', icon='save', on_click=guard(save)) \
            .props('color=primary dense no-caps').mark('requirement-save')
        if current:
            with ui.button(icon='more_vert').props('flat round dense').mark('requirement-more'):
                with ui.menu():
                    if status != 'ARCHIVED':
                        ui.menu_item('Archivar', on_click=archive).mark('requirement-archive')
                    ui.menu_item('Eliminar', on_click=guard(remove)).mark('requirement-delete')

    placed = placed_keys((state['schema'].get('capture_layout') or {}).get('body'))
    side = [('tests', 'Casos de prueba', 'science', panels.test_cases_panel)] if 'linked_test_cases' not in placed else []
    side.append(('export', 'Exportar', 'download', panels.export_panel))

    def panel_card(mark, label, icon, render, classes=''):
        with ui.card().classes(f'w-full {classes}').mark(f'requirement-extension-{mark}'):
            with ui.row().classes('items-center gap-2'):
                ui.icon(icon).classes('text-gray-500')
                ui.label(label).classes('font-semibold')
            render(context)

    with ui.element('div').classes('grid grid-cols-12 gap-4 w-full items-start'):
        with ui.column().classes('col-span-12 lg:col-span-8 gap-3'):
            if not current and len(schemas) > 1:
                def pick_schema(e):
                    state['schema'] = next(s for s in schemas if s['key'] == e.value)
                    form_view.refresh()
                    schema_line.refresh()
                ui.select({s['key']: s['name'] for s in schemas}, value=state['schema']['key'], label='Esquema de captura') \
                    .props('outlined dense').classes('w-80').on_value_change(pick_schema).mark('requirement-schema')

            @ui.refreshable
            def form_view():
                if 'title' not in placed_keys((state['schema'].get('capture_layout') or {}).get('body')):
                    slot_title({})   # every requirement has one, whatever its schema places
                schema_form(state['schema'].get('capture_layout') or {}, state['schema']['fields'], state['attributes'],
                            slots=slots, on_change=changed)
            form_view()
            panel_card('assistant', 'Asistente de IA', 'smart_toy', panels.assistant_panel_of)

        with ui.column().classes('col-span-12 lg:col-span-4 gap-3'):
            with ui.card().classes('w-full gap-2').mark('requirement-card-record'):
                ui.label('Ficha').classes('font-semibold')
                ui.select(TYPE_LABELS, value=state['requirement_type'], label='Tipo de requisito') \
                    .props('outlined dense').classes('w-full').mark('requirement-type') \
                    .on_value_change(lambda e: (state.__setitem__('requirement_type', e.value), changed()))

                @ui.refreshable
                def schema_line():
                    ui.label(f'Esquema: {state["schema"]["name"]} · v{state["schema"]["version"]}').classes('text-xs text-gray-500')
                schema_line()
                if current and latest > current['schema_version']:
                    ui.label(f'El esquema ya va en la versión {latest}: este requisito conserva la versión con la '
                             'que se capturó.').classes('text-xs text-amber-700')
                if current:
                    ui.label(f'Creado por {people.actor_name(current["created_by"])} · '
                             f'{str(current["created_at"])[:16].replace("T", " ")}').classes('text-xs text-gray-500')
            if current:
                with ui.card().classes('w-full gap-1').mark('requirement-card-lifecycle'):
                    ui.label('Ciclo de vida').classes('font-semibold')
                    with ui.row().classes('items-center gap-1 flex-wrap'):
                        for i, step in enumerate(('DRAFT', 'IN_REVIEW', 'APPROVED', 'ACTIVE', 'DEPRECATED')):
                            if i:
                                ui.icon('chevron_right').classes('text-gray-300')
                            if step == status:
                                badge(STATUS_LABELS[step], STATUS_TONES[step])
                            else:
                                ui.label(STATUS_LABELS[step]).classes('text-xs text-gray-400')
                    if status == 'ARCHIVED':
                        ui.label('Archivado: ya no está vigente.').classes('text-xs text-gray-500')
                with ui.card().classes('w-full gap-1').mark('requirement-card-history'):
                    ui.label('Versiones').classes('font-semibold')
                    history = _invoke('requirements.history', {'requirement_id': current['id']}, pid)['versions']
                    if not history:
                        ui.label('Sin versiones registradas.').classes('text-xs text-gray-400')
                    for v in history[:12]:
                        with ui.row().classes('items-baseline gap-2 w-full no-wrap'):
                            ui.label(f'v{v["version"]}').classes('text-xs font-mono w-8')
                            with ui.column().classes('gap-0 grow min-w-0'):
                                ui.label(_summary(v.get('change_summary'))).classes('text-xs')
                                ui.label(f'{people.actor_name(v["created_by"])} · {ORIGIN_LABELS.get(v["origin"], v["origin"])} · '
                                         f'{str(v["created_at"])[:16].replace("T", " ")}').classes('text-xs text-gray-400')
                    if len(history) > 12:
                        ui.label(f'… y {len(history) - 12} más').classes('text-xs text-gray-400')
            for mark, label, icon, render in side:
                panel_card(mark, label, icon, render, 'gap-2')


def requirement_edit(id: str = ''):
    _edit(id)


def register() -> None:
    protected_page(ROUTE)(requirements_list)
    protected_page(f'{ROUTE}/edit')(requirement_edit)
