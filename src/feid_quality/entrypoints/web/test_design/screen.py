"""The test case screen (E6.1): the list of a project's test specifications and one specification's page. The form
is drawn from the specification's `FieldSchema` (`SchemaForm`), each section of it a panel beside the document as it
reads (`DocumentWorkspace`); steps are edited with their identity; what the specification verifies (a requirement and
some of its criteria) is a trace link; how each step is carried out is in `step_editor`, its automation, export and assistant in `panels`. Talks
only to capabilities (R4), through the web session."""
from __future__ import annotations

import copy
import uuid

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, confirm, dict_editor, empty_state, guard
from feid_quality.entrypoints.web.design_system.components.schema_form import SchemaForm, declared_values
from feid_quality.entrypoints.web.design_system.layouts import DocumentWorkspace, Panel, RailAction

from feid_quality.entrypoints.web.shared import assistant_memory, document_page
from feid_quality.entrypoints.web.shared.document_page import FREE_STATUSES, PRIORITY_LABELS, STATUS_LABELS
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

from . import panels, step_editor
from .context import FormHandle, SpecContext

ROUTE = '/test-specs'
TYPE_LABELS = {'FUNCTIONAL': 'Funcional', 'REGRESSION': 'Regresión', 'SMOKE': 'Smoke', 'EXPLORATORY': 'Exploratorio'}
ESSENTIALS = ('title', 'story_id', 'preconditions', 'steps')


def _invoke(capability, payload=None, project_id=None):
    return session.invoke(capability, payload, project_id=project_id)


def _notify_error(exc):
    ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)


# --------------------------------------------------------------------------- list

def specifications_list():
    with frame('Casos de prueba', ROUTE, doc_style=True):
        pid = require_project()
        if not pid:
            return
        ui.label('El plan (precondición, pasos y resultado esperado) antes de automatizar, se automatice o no.') \
            .classes('text-sm text-gray-500')
        ui.button('Nuevo caso de prueba', icon='add', on_click=lambda: ui.navigate.to(f'{ROUTE}/edit')) \
            .props('color=primary').mark('specifications-new')
        found = _invoke('test_design.specifications.list', {}, pid)['specifications']
        if not found:
            empty_state('Este proyecto no tiene casos de prueba todavía.')
            return
        requirements = {r['id']: f'{r.get("code") or ""} {r["title"]}'.strip()
                        for r in _invoke('requirements.list', {}, pid)['requirements']}
        automated = {r['spec']['id'] for r in _invoke('test_design.specifications.coverage', {}, pid)['rows'] if r['automated']}
        found.sort(key=lambda s: s['updated_at'], reverse=True)

        def row(s):
            return {'id': s['id'], 'code': s.get('code') or '—', 'title': s['title'],
                    'requirement': requirements.get(s.get('requirement_id'), '—'),
                    'type': TYPE_LABELS.get(s['test_type'], s['test_type']),
                    'priority': PRIORITY_LABELS.get(s['priority'], s['priority']),
                    'status': STATUS_LABELS.get(s['lifecycle_status'], s['lifecycle_status']),
                    'status_key': s['lifecycle_status'], 'automated': 'Sí' if s['id'] in automated else '—',
                    'steps': len(s['steps']), 'version': s['version'],
                    'updated': str(s['updated_at'])[:16].replace('T', ' ')}

        state = {'text': '', 'status': None, 'requirement': None}

        def visible():
            text = state['text'].strip().lower()
            return [row(s) for s in found
                    if (not text or text in s['title'].lower() or text in (s.get('code') or '').lower())
                    and (not state['status'] or s['lifecycle_status'] == state['status'])
                    and (not state['requirement'] or s.get('requirement_id') == state['requirement'])]

        def apply_filter(key, value):
            state[key] = value
            table.rows = visible()
            table.update()

        with ui.row().classes('items-center gap-2 w-full'):
            ui.input(placeholder='Buscar por código o título').props('outlined dense clearable').classes('w-72') \
                .on_value_change(lambda e: apply_filter('text', e.value or '')).mark('specifications-search')
            ui.select({None: 'Todos los estados', **STATUS_LABELS}, value=None, label='Estado') \
                .props('outlined dense').classes('w-48').on_value_change(lambda e: apply_filter('status', e.value))
            ui.select({None: 'Todos los requisitos', **requirements}, value=None, label='Requisito') \
                .props('outlined dense').classes('w-72').on_value_change(lambda e: apply_filter('requirement', e.value)) \
                .mark('specifications-filter-requirement')
            ui.space()
            ui.label(f'{len(found)} caso(s) de prueba').classes('text-sm text-gray-500')
        columns = [
            {'name': 'code', 'label': 'Código', 'field': 'code', 'align': 'left', 'sortable': True},
            {'name': 'title', 'label': 'Título', 'field': 'title', 'align': 'left', 'sortable': True},
            {'name': 'requirement', 'label': 'Requisito', 'field': 'requirement', 'align': 'left', 'sortable': True},
            {'name': 'type', 'label': 'Tipo', 'field': 'type', 'align': 'left', 'sortable': True},
            {'name': 'priority', 'label': 'Prioridad', 'field': 'priority', 'align': 'left', 'sortable': True},
            {'name': 'status', 'label': 'Estado', 'field': 'status', 'align': 'left', 'sortable': True},
            {'name': 'automated', 'label': 'Automatizado', 'field': 'automated', 'sortable': True},
            {'name': 'steps', 'label': 'Pasos', 'field': 'steps', 'sortable': True},
            {'name': 'version', 'label': 'Versión', 'field': 'version', 'sortable': True},
            {'name': 'updated', 'label': 'Actualizado', 'field': 'updated', 'align': 'left', 'sortable': True},
        ]
        table = ui.table(columns=columns, rows=visible(), row_key='id', pagination=20).classes('w-full cursor-pointer') \
            .mark('test-specs-table')
        table.add_slot('body-cell-status', '''
            <q-td :props="props"><q-badge :color="{DRAFT:'grey',IN_REVIEW:'warning',APPROVED:'positive',ACTIVE:'primary',
              DEPRECATED:'orange',ARCHIVED:'grey'}[props.row.status_key]">{{ props.value }}</q-badge></q-td>''')
        table.on('rowClick', lambda e: ui.navigate.to(f'{ROUTE}/edit?id={e.args[1]["id"]}'))


# --------------------------------------------------------------------------- one specification

def specification_edit(id: str = '', story_id: str = ''):
    specification_id = id
    with frame('Caso de prueba' if specification_id else 'Nuevo caso de prueba', ROUTE, full_width=True, doc_style=True):
        pid = require_project()
        if not pid:
            return
        current = None
        if specification_id:
            try:
                current = _invoke('test_design.specifications.get', {'specification_id': specification_id}, pid)
            except ValueError:
                ui.link('← Volver a Casos de prueba', ROUTE).classes('text-sm')
                ui.label('Este caso de prueba ya no existe en el proyecto activo.').classes('text-amber-700')
                return
        _page(pid, current, story_id or None)


def _page(pid, current, story_id):
    requirements = _invoke('requirements.list', {}, pid)['requirements']
    by_id = {r['id']: r for r in requirements}
    schemas = [s for s in _invoke('representation.schemas.list', {'artifact_type': 'TEST_SPECIFICATION'}, pid)['schemas']
               if s['status'] == 'ACTIVE']
    if current:
        loaded = _invoke('representation.schemas.get', {'key': current['schema_ref'], 'version': current['schema_version']}, pid)
        schema, latest = loaded['field_schema'], max(loaded['versions'])
    else:
        project = _invoke('projects.get', {}, pid)
        default_key = ((project.get('settings') or {}).get('default_templates') or {}).get('test_case') or 'test_case_istqb'
        schema = next((s for s in schemas if s['key'] == default_key), None) or \
            next((s for s in schemas if s['key'] == 'test_case_istqb'), schemas[0])
        latest = schema['version']

    state = {'title': (current or {}).get('title', ''), 'preconditions': (current or {}).get('preconditions', ''),
             'priority': (current or {}).get('priority', 'MEDIUM'), 'test_type': (current or {}).get('test_type', 'FUNCTIONAL'),
             'feature_id': (current or {}).get('feature_id'),
             'requirement_id': (current or {}).get('requirement_id') or (story_id if story_id in by_id else None),
             'criterion_ids': list((current or {}).get('criterion_ids') or []),
             'attributes': copy.deepcopy((current or {}).get('attributes') or {}),
             'steps': [dict(s) for s in (current or {}).get('steps') or []], 'schema': schema, 'dirty': False}
    context = SpecContext(project_id=pid, specification=current)
    if current:
        row = _invoke('test_design.specifications.coverage', {'specification_id': current['id']}, pid)['rows'][0]
        context.coverage, context.linked_id = row, row['spec']['linked_case_id']
        own = _invoke('materialization.implementations.for_specification', {'specification_id': current['id']}, pid)['implementation']
        context.how = {s['test_step_id']: {'kind': s['kind'], 'technical': s['technical']} for s in (own or {}).get('steps') or []}

    def changed():
        state['dirty'] = True
        workspace.document_changed()

    # ---------------------------------------------------------------- core fields (FIELDs the schema does not own)

    def slot_title(attributes):
        ui.input(attributes.get('label') or 'Título', value=state['title']).props('outlined dense').classes('w-full') \
            .mark('spec-title').on_value_change(lambda e: (state.__setitem__('title', e.value), changed()))

    def criterion_dialog(requirement, criterion):
        """One criterion in full, to decide whether this test case verifies it."""
        met = criterion['id'] in _invoke('test_design.specifications.coverage', {'requirement_id': requirement['id']},
                                         pid)['met_criteria']
        with ui.dialog() as dialog, ui.card().classes('w-[560px] max-w-full gap-2').mark('spec-criterion-dialog'):
            ui.label(' '.join(filter(None, (criterion.get('code'), criterion['text']))) or 'Criterio de aceptación') \
                .classes('text-lg font-semibold')
            for label, key in (('Dado (contexto inicial)', 'given'), ('Cuando (acción)', 'when'),
                               ('Entonces (resultado esperado)', 'then')):
                if (criterion['attributes'] or {}).get(key):
                    ui.label(label).classes('text-xs font-semibold text-gray-500')
                    ui.label(criterion['attributes'][key]).classes('text-sm').style('white-space:pre-wrap')
            ui.label('Cumplido: lo que lo verifica corrió y todo pasó.' if met else
                     'Pendiente: todavía no lo verifica nada que haya corrido y pasado.').classes('text-xs text-gray-500')
            with ui.row().classes('justify-end w-full'):
                ui.button('Cerrar', on_click=dialog.close).props('flat')
        dialog.open()

    @ui.refreshable
    def criteria_view():
        requirement = by_id.get(state['requirement_id'])
        if not requirement:
            ui.label('Elige primero el requisito que verifica.').classes('text-sm text-gray-400')
            return
        if not requirement['criteria']:
            ui.label('Ese requisito todavía no tiene criterios de aceptación.').classes('text-sm text-gray-400')
            return

        def toggle(value, criterion_id):
            if value and criterion_id not in state['criterion_ids']:
                state['criterion_ids'].append(criterion_id)
            elif not value and criterion_id in state['criterion_ids']:
                state['criterion_ids'].remove(criterion_id)
            changed()
        for c in requirement['criteria']:
            gherkin = [f'{label} {v}' for label, v in zip(('Dado', 'cuando', 'entonces'),
                                                          ((c['attributes'] or {}).get(k) for k in ('given', 'when', 'then'))) if v]
            text = ' · '.join(part for part in (c['text'], ', '.join(gherkin)) if part)
            with ui.row().classes('items-center gap-2 w-full no-wrap'):
                ui.checkbox(f'{c.get("code") or "•"} {text}', value=c['id'] in state['criterion_ids']) \
                    .classes('text-sm grow min-w-0').mark(f'spec-criterion-check-{c["id"]}') \
                    .on_value_change(lambda e, cid=c['id']: toggle(e.value, cid))
                ui.button('Ver más', on_click=guard(lambda c=c: criterion_dialog(requirement, c))) \
                    .props('flat dense no-caps size=sm color=primary').classes('shrink-0').mark(f'spec-criterion-detail-{c["id"]}')

    @ui.refreshable
    def verifies_link():
        requirement = by_id.get(state['requirement_id'])
        if requirement:
            ui.link(f'Verifica: {requirement.get("code") or ""} {requirement["title"]}'.strip(),
                    f'/stories/edit?id={requirement["id"]}').classes('text-sm').mark('spec-verifies-link')

    def slot_requirement(attributes):
        def pick(value):
            state['requirement_id'] = value
            state['criterion_ids'] = []   # criteria of the previous requirement no longer apply
            changed()
            criteria_view.refresh()
            verifies_link.refresh()
        options = {r['id']: f'{r.get("code") or ""} {r["title"]}'.strip() for r in requirements}
        ui.select(options, value=state['requirement_id'], label=attributes.get('label') or 'Requisito que verifica',
                  clearable=True).props('outlined dense').classes('w-full').mark('spec-story') \
            .on_value_change(lambda e: pick(e.value))

    def slot_feature(attributes):
        options = {None: '— Sin funcionalidad —', **{f['id']: f['name'] for f in _invoke('projects.features.list', {}, pid)['features']}}
        ui.select(options, value=state['feature_id'] if state['feature_id'] in options else None,
                  label=attributes.get('label') or 'Funcionalidad').props('outlined dense').classes('w-full') \
            .mark('spec-feature').on_value_change(lambda e: (state.__setitem__('feature_id', e.value), changed()))

    def slot_priority(attributes):
        ui.select(PRIORITY_LABELS, value=state['priority'], label=attributes.get('label') or 'Prioridad') \
            .props('outlined dense').classes('w-full').mark('spec-priority') \
            .on_value_change(lambda e: (state.__setitem__('priority', e.value), changed()))

    def slot_type(attributes):
        ui.select(TYPE_LABELS, value=state['test_type'], label=attributes.get('label') or 'Tipo') \
            .props('outlined dense').classes('w-full').mark('spec-type') \
            .on_value_change(lambda e: (state.__setitem__('test_type', e.value), changed()))

    def slot_preconditions(attributes):
        ui.textarea(attributes.get('label') or 'Precondición', value=state['preconditions']) \
            .props('outlined dense autogrow').classes('w-full').mark('spec-preconditions') \
            .on_value_change(lambda e: (state.__setitem__('preconditions', e.value), changed()))

    def step_dialog(step):
        """A step's business data and mapping (the what), and how it is carried out; nothing changes until accepted."""
        data, mapping = dict(step.get('data') or {}), dict(step.get('mapping') or {})
        how = copy.deepcopy(context.how.get(step['id']) or {'kind': 'MANUAL', 'technical': {}})
        with ui.dialog() as dialog, ui.card().classes('w-[720px] max-w-full gap-2'):
            ui.label('Configurar paso').classes('text-lg font-semibold')
            ui.label('Datos de entrada (negocio)').classes('text-sm font-semibold mt-2')
            dict_editor(data, 'Campo', 'Valor')
            ui.label('Mapeo (campo de negocio → ubicación técnica)').classes('text-sm font-semibold mt-2')
            dict_editor(mapping, 'Campo de negocio', 'Ubicación técnica')
            ui.separator().classes('my-1')
            step_editor.step_how(context, how)

            def accept():
                step['data'], step['mapping'] = data, mapping
                context.how[step['id']] = how
                changed()
                dialog.close()
                step_rows.refresh()
            with ui.row().classes('justify-end gap-2 w-full'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                ui.button('Aceptar', icon='check', on_click=accept).props('color=primary').mark('spec-step-config-save')
        dialog.open()

    @ui.refreshable
    def step_rows():
        if not state['steps']:
            ui.label('Ningún paso todavía.').classes('text-sm text-gray-400')
        labels = step_editor.badges(context, state['steps'])
        for index, step in enumerate(state['steps']):
            with ui.row().classes('items-start gap-2 w-full no-wrap').mark('spec-step'):
                ui.label(str(index + 1)).classes('w-6 text-gray-500 pt-3')
                ui.textarea('Paso', value=step.get('action', '')).props('outlined dense autogrow').classes('grow') \
                    .mark('spec-step-action').on_value_change(lambda e, s=step: (s.__setitem__('action', e.value), changed()))
                ui.textarea('Resultado esperado', value=step.get('expected', '')).props('outlined dense autogrow') \
                    .classes('grow').mark('spec-step-expected') \
                    .on_value_change(lambda e, s=step: (s.__setitem__('expected', e.value), changed()))
                with ui.column().classes('gap-0 items-center pt-1'):
                    label = labels.get(step['id'])
                    if label:
                        badge(label, 'accent')
                    with ui.row().classes('gap-0 no-wrap'):
                        ui.button(icon='arrow_upward', on_click=lambda _, i=index: move(i, -1)).props('flat round dense size=sm') \
                            .tooltip('Subir')
                        ui.button(icon='settings', on_click=lambda _, s=step: step_dialog(s)).props('flat round dense size=sm') \
                            .tooltip('Datos, mapeo y cómo se ejecuta').mark(f'spec-step-config-{index}')
                        ui.button(icon='delete', on_click=lambda _, s=step: (state['steps'].remove(s), changed(), step_rows.refresh())) \
                            .props('flat round dense size=sm color=negative')

    def move(index, delta):
        target = index + delta
        if 0 <= target < len(state['steps']):
            state['steps'][index], state['steps'][target] = state['steps'][target], state['steps'][index]
            changed()
            step_rows.refresh()

    def slot_steps(attributes):
        ui.label(attributes.get('label') or 'Pasos y resultado esperado').classes('text-sm text-gray-600')
        step_rows()
        # a new step carries its id from the start: how it is carried out can be said before the first save
        ui.button('Agregar paso', icon='add', on_click=lambda: (state['steps'].append(
            {'id': str(uuid.uuid4()), 'action': '', 'expected': '', 'data': {}, 'mapping': {}}), changed(),
            step_rows.refresh())).props('outline dense color=primary').mark('spec-add-step')

    def slot_linked(attributes):
        tests = _invoke('materialization.implementations.list', {'standalone': True}, pid)['implementations']
        options = {t['id']: t['title'] for t in tests}
        ui.select(options, value=context.linked_id if context.linked_id in options else None, clearable=True,
                  label=attributes.get('label') or 'Caso API/UI automatizado (opcional)') \
            .props('outlined dense').classes('w-full').mark('spec-linked-case') \
            .on_value_change(lambda e: (setattr(context, 'linked_id', e.value), changed()))

    slots = {'title': slot_title, 'story_id': slot_requirement, 'feature_id': slot_feature, 'priority': slot_priority,
             'type': slot_type, 'preconditions': slot_preconditions, 'steps': slot_steps, 'linked_case_id': slot_linked}

    # ---------------------------------------------------------------- the form handle the panels work with

    def values():
        return {'title': state['title'], 'preconditions': state['preconditions'], 'priority': state['priority'],
                'test_type': state['test_type'], 'feature_id': state['feature_id'],
                'attributes': dict(state['attributes']), 'steps': [dict(s) for s in state['steps']],
                'verifies': {'requirement_id': state['requirement_id'], 'criterion_ids': list(state['criterion_ids'])}}

    def apply(draft):
        for key in ('title', 'preconditions', 'priority', 'test_type', 'feature_id'):
            if key in draft:
                state[key] = draft[key]
        if 'steps' in draft:
            state['steps'] = [{'id': s.get('id') or str(uuid.uuid4()), 'action': s.get('action', ''),
                               'expected': s.get('expected', ''), 'data': dict(s.get('data') or {}),
                               'mapping': dict(s.get('mapping') or {})} for s in draft['steps']]
        declared = {f['key'] for f in state['schema']['fields']}
        for key, value in (draft.get('attributes') or {}).items():
            if key in declared:
                state['attributes'][key] = value
        state['dirty'] = True
        workspace.refresh_fields()

    context.form = FormHandle(values=values, apply=apply)

    # ---------------------------------------------------------------- actions

    def save():
        if not state['title'].strip():
            raise ValueError('El título es obligatorio')
        payload = {'title': state['title'].strip(), 'preconditions': state['preconditions'] or '',
                   'priority': state['priority'], 'test_type': state['test_type'],
                   'feature_id': state['feature_id'] or None,
                   'attributes': declared_values(state['schema']['fields'], state['attributes']),
                   'steps': [{k: s.get(k) for k in ('id', 'action', 'expected', 'data', 'mapping')} for s in state['steps']],
                   'verifies': {'requirement_id': state['requirement_id'], 'criterion_ids': state['criterion_ids']}}
        if not current:
            payload['schema_ref'] = state['schema']['key']
        step_ids = [s['id'] for s in state['steps']]
        out = _invoke('test_design.specifications.save', {
            'specification_id': (current or {}).get('id'), 'specification': payload,
            'automation': {'linked_implementation_id': context.linked_id,
                           'steps': [{'test_step_id': i, **context.how[i]} for i in step_ids if i in context.how]}}, pid)
        saved = out['specification']
        note = f' · flujo «{out["flow"]["title"]}» al día' if out['flow'] else ''
        session.notify_next((f'Caso de prueba guardado (versión {saved["version"]})' if current else
                   f'Caso de prueba creado{" " + saved["code"] if saved.get("code") else ""}') + note, type='positive')
        if not current:
            assistant_memory.keep_new(context.assistant, assistant_memory.TEST_SPECIFICATION, saved['id'], pid)
        if out['warning']:
            session.notify_next(f'Guardado, pero {out["warning"]}.', type='warning', multi_line=True)
        ui.navigate.to(f'{ROUTE}/edit?id={saved["id"]}')

    def lifecycle(capability, payload, done):
        if state['dirty']:
            raise ValueError('Tienes cambios sin guardar: guárdalos antes de cambiar el estado.')
        _invoke(capability, {'specification_id': current['id'], **payload}, pid)
        session.notify_next(done, type='positive')
        ui.navigate.to(f'{ROUTE}/edit?id={current["id"]}')

    def remove():
        def really():
            try:
                _invoke('test_design.specifications.delete', {'specification_id': current['id']}, pid)
                session.notify_next('Caso de prueba eliminado', type='positive')
                ui.navigate.to(ROUTE)
            except Exception as exc:
                _notify_error(exc)
        confirm(f'¿Eliminar «{current["title"]}»? No se puede deshacer.', really)

    def archive():
        def really():
            try:
                lifecycle('test_design.specifications.archive', {}, 'Caso de prueba archivado')
            except Exception as exc:
                _notify_error(exc)
        confirm(f'¿Archivar «{current["title"]}»? Deja de estar vigente, sin perder su historia.', really, 'Archivar')

    # ---------------------------------------------------------------- the page

    status = (current or {}).get('lifecycle_status', 'DRAFT')

    def layout():
        return document_page.with_essentials(state['schema'].get('capture_layout'), ESSENTIALS)

    def record():
        document_page.schema_lines(state['schema'], current, latest, 'este caso')
        verifies_link()
        if current:
            document_page.created_line(current)
            document_page.lifecycle_line(status)

    def side_panels():
        form = SchemaForm(layout(), state['schema']['fields'], state['attributes'], slots=slots, on_change=changed)
        titled = document_page.places(layout(), 'title')

        def section(n, children):
            if n == 0 and not titled:
                slot_title({})   # every test case has one, whatever its schema places
            form.grid(children)
        found = [Panel(s['id'], s['label'], s['icon'], lambda n=n, s=s: section(n, s['children']))
                 for n, s in enumerate(form.sections())]
        found += [Panel('criteria', 'Criterios', 'checklist', criteria_view),
                  Panel('automation', 'Automatización', 'smart_toy', lambda: panels.automation_panel(context)),
                  Panel('record', 'Ficha', 'badge', record)]
        if current:
            found.append(Panel('versions', 'Versiones', 'history', lambda: document_page.versions(
                _invoke('test_design.specifications.history', {'specification_id': current['id']}, pid)['versions'])))
        return [*found, Panel('export', 'Exportar', 'download', lambda: panels.export_panel(context))]

    def document():
        document_page.document(pid, state['title'], {
            'kind': 'test_case', 'schema_ref': state['schema']['key'], 'schema_version': state['schema']['version'],
            'attributes': state['attributes'], 'priority': state['priority'], 'test_type': state['test_type'],
            'preconditions': state['preconditions'], 'requirement_id': state['requirement_id'],
            'criterion_ids': state['criterion_ids'],
            'steps': [{k: s.get(k) for k in ('action', 'expected')} for s in state['steps']]}, 'spec-document')

    actions = [RailAction('save', 'Guardar' if current else 'Crear caso de prueba', guard(save), mark='spec-save')]
    if current:
        if status != 'ARCHIVED':
            actions.append(RailAction('archive', 'Archivar', archive, color='grey-8', mark='spec-archive'))
        actions.append(RailAction('delete', 'Eliminar', remove, color='negative', mark='spec-delete'))
    assistant = panels.assistant_of(context)
    workspace = DocumentWorkspace('spec', panels=side_panels, document=document, assistant=assistant.draw, rail_actions=actions)

    def pick_schema(e):
        state['schema'] = next(s for s in schemas if s['key'] == e.value)
        workspace.rebuild()

    with ui.row().classes('items-center gap-2 w-full no-wrap'):
        ui.link('← Casos de prueba', ROUTE).classes('text-sm')
        if current and current.get('code'):
            ui.label(current['code']).classes('font-mono text-gray-500').mark('spec-code')
        ui.label(current['title'] if current else 'Nuevo caso de prueba').classes('text-lg font-semibold truncate')
        if current:
            document_page.status_badge(status).mark('spec-status')
            ui.label(f'v{current["version"]}').classes('text-xs text-gray-400').mark('spec-version')
            ui.button(icon='tab', on_click=lambda: ui.navigate.to(f'{ROUTE}/view?id={current["id"]}', new_tab=True)) \
                .props('flat round dense').mark('spec-open-viewer').tooltip('Abrir el visor del reporte')
        ui.space()
        if not current and len(schemas) > 1:
            ui.select({s['key']: s['name'] for s in schemas}, value=state['schema']['key'], label='Esquema de captura') \
                .props('outlined dense').classes('w-80').on_value_change(pick_schema).mark('spec-schema')
        if current and status != 'ARCHIVED':
            with ui.button('Mover a', icon='swap_horiz').props('outline dense no-caps').mark('spec-move'):
                with ui.menu():
                    for to in FREE_STATUSES:
                        if to != status:
                            ui.menu_item(STATUS_LABELS[to], on_click=guard(
                                lambda to=to: lifecycle('test_design.specifications.transition', {'to': to},
                                                        f'Estado: {STATUS_LABELS[to]}'))).mark(f'spec-move-{to}')
            if status != 'APPROVED':
                ui.button('Aprobar', icon='verified', on_click=guard(
                    lambda: lifecycle('test_design.specifications.approve', {}, 'Caso de prueba aprobado'))) \
                    .props('outline dense no-caps color=positive').mark('spec-approve')
        workspace.toolbar()
    workspace.draw()


def register() -> None:
    protected_page(ROUTE)(specifications_list)
    protected_page(f'{ROUTE}/edit')(specification_edit)
