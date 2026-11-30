"""The editors of the composites of the full workbench (E6.2b-2e): a flow (saved tests — API requests and browser
tests, mixed — run in order, each step with its environment and the rules that feed it from earlier steps) and a
suite (flows and tests run together for one report); and their result. Steps are added from the selector here or
with the «+» each test and flow shows in the tree while a flow or suite tab is open. Running a flow or a suite
always counts, so it runs what is saved: a tab with changes asks to save first."""
from __future__ import annotations

import re
import unicodedata

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, dict_editor, guard
from feid_quality.entrypoints.web.shared import execution_detail, run_follow

from . import drafts, enrichment

POLICIES = {'continue': 'Continuar tras un fallo', 'stop': 'Detener al primer fallo'}
STATUS_TONES = {'passed': ('Pasó', 'positive'), 'failed': ('Falló', 'negative'), 'error': ('Error', 'negative'),
                'skipped': ('Omitido', 'neutral'), 'cancelled': ('Cancelado', 'warning')}
KIND_ICONS = {'HTTP': 'http', 'UI': 'web', 'CONVERSATION': 'forum'}


def _status(status):
    label, tone = STATUS_TONES.get(status or '', (status or '—', 'neutral'))
    return badge(label, tone, classes='text-xs')


def tests_of(wb, project_id):
    """{id: implementation} of the project's standalone tests a flow can run (API requests and browser tests)."""
    if not project_id:
        return {}
    found = session.invoke('materialization.implementations.list', {'standalone': True},
                        project_id=project_id)['implementations']
    return {i['id']: i for i in found if i['kind'] in ('HTTP', 'UI')}


def flows_of(wb, project_id):
    if not project_id:
        return {}
    return {w['id']: w for w in session.invoke('materialization.workflows.list', {}, project_id=project_id)['workflows']}


def _alias_base(title):
    """An alias usable in {{@alias:$.path}}: ASCII letters, digits and «_», not starting with a digit."""
    plain = unicodedata.normalize('NFKD', title or '').encode('ascii', 'ignore').decode('ascii').lower()
    base = re.sub(r'[^a-z0-9_]+', '_', plain).strip('_') or 'paso'
    return ('p_' + base if base[0].isdigit() else base)[:36]


def add_step(draft, implementation):
    """Appends a test as the flow's last step, with an alias no other step uses. A flow without a default
    environment takes the one of its first test."""
    taken = {s['alias'] for s in draft['steps']}
    base = _alias_base(implementation['title'])
    alias, n = base, 2
    while alias in taken:
        alias, n = f'{base}_{n}', n + 1
    draft['steps'].append({'implementation_id': implementation['id'], 'alias': alias, 'environment_id': None, 'enrich': []})
    if not draft.get('env_id') and implementation.get('environment_id'):
        draft['env_id'] = implementation['environment_id']


def add_member(draft, kind, item_id, environment_id=None):
    """Appends a flow or an API test to the suite; a suite without environment for its loose tests takes the one
    of the first test added."""
    if any(m['type'] == kind and m['id'] == item_id for m in draft['members']):
        raise ValueError('Ya está en la suite')
    draft['members'].append({'type': kind, 'id': item_id})
    if kind == 'case' and not draft.get('env_id') and environment_id:
        draft['env_id'] = environment_id


def _header(wb, draft, kind):
    with ui.row().classes('w-full items-center gap-2 no-wrap px-3 pt-2'):
        ui.icon('account_tree' if kind == 'flow' else 'folder_special', color='primary')
        ui.input(placeholder=f'{drafts.KINDS[kind]} sin nombre').props('borderless dense') \
            .classes('text-lg font-medium grow').bind_value(draft, 'name').mark('wb-name')
        wb.source_view()
        ui.button('Guardar', icon='save', on_click=guard(wb.save)).props('outline dense no-caps color=primary') \
            .mark('wb-save')
        ui.button('Ejecutar', icon='play_arrow', on_click=guard(wb.run_composite)).props('color=primary') \
            .mark('wb-run').tooltip('Ejecuta lo guardado: cuenta para cobertura, reportes y defectos')
        ui.button('Guardar y ejecutar', icon='playlist_play', on_click=guard(wb.save_and_run)) \
            .props('outline dense no-caps color=positive').mark('wb-save-run')


def _environments(wb, project_id):
    return {e['id']: e['name'] for e in wb.environments() if e.get('project_id') == project_id}


def draw_flow(wb):
    tab = wb.tab
    draft = tab['draft']
    project_id = (draft.get('source') or {}).get('project_id') or wb.pid
    tests = tests_of(wb, project_id)
    envs = _environments(wb, project_id)
    _header(wb, draft, 'flow')
    with ui.row().classes('w-full items-center gap-2 no-wrap px-3'):
        if draft.get('env_id') not in envs:
            draft['env_id'] = ''      # taken from the first test added, or chosen here
        ui.select({'': 'Elige un ambiente', **envs}, label='Ambiente por defecto') \
            .props('outlined dense options-dense').classes('w-56').bind_value(draft, 'env_id').mark('wb-flow-env')
        ui.select(POLICIES, label='Política de fallo').props('outlined dense').classes('w-56') \
            .bind_value(draft, 'on_failure')
        ui.number('Reintentos por paso', min=0, max=5, precision=0).props('outlined dense').classes('w-40') \
            .bind_value(draft, 'retries')
        ui.number('Espera entre reintentos (s)', min=0, max=300).props('outlined dense').classes('w-48') \
            .bind_value(draft, 'retry_delay_s')

    @ui.refreshable
    def steps_view():
        if not draft['steps']:
            ui.label('Sin pasos todavía: agrégalos abajo o con «+» en el árbol (API y UI, en cualquier orden).') \
                .classes('text-sm text-gray-500')
        for index, step in enumerate(draft['steps']):
            test = tests.get(step['implementation_id'])
            with ui.row().classes('items-center w-full gap-2 no-wrap').mark('wb-flow-step'):
                ui.label(f'{index + 1}.').classes('w-6 text-gray-500')
                ui.icon(KIND_ICONS.get((test or {}).get('kind'), 'help'), color='primary', size='sm')
                with ui.column().classes('gap-0 grow').style('min-width:0'):
                    if test:
                        ui.label(test['title']).classes('text-sm font-medium truncate cursor-pointer text-primary') \
                            .on('click', lambda _, t=test: wb.open_implementation(t)).tooltip('Abrir en una pestaña')
                    else:
                        ui.label('(prueba eliminada)').classes('text-sm text-red-700')
                    ui.input('Nombre del paso', value=step['alias']).props('outlined dense').classes('w-48') \
                        .on_value_change(lambda e, s=step: s.__setitem__('alias', (e.value or '').strip()))
                ui.select({'': 'Ambiente por defecto', **envs}, value=step.get('environment_id') or '', label='Ambiente') \
                    .props('outlined dense').classes('w-48') \
                    .on_value_change(lambda e, s=step: s.__setitem__('environment_id', e.value or None))
                if (test or {}).get('kind') == 'HTTP':
                    count = len(step.get('enrich') or [])
                    ui.button(f'Enriquecer ({count})' if count else 'Enriquecer', icon='auto_fix_high',
                              on_click=lambda _, i=index: enrichment.enrichment_dialog((draft.get('source') or {}).get('project_id') or wb.pid, draft['steps'], i, steps_view.refresh)) \
                        .props('outline dense no-caps' + (' color=primary' if count else '')) \
                        .tooltip('Agregar o cambiar campos de este paso con datos de pasos anteriores')

                def move(delta, i=index):
                    j = i + delta
                    if 0 <= j < len(draft['steps']):
                        draft['steps'][i], draft['steps'][j] = draft['steps'][j], draft['steps'][i]
                        steps_view.refresh()
                ui.button(icon='arrow_upward', on_click=lambda _, m=move: m(-1)).props('flat round dense size=sm')
                ui.button(icon='arrow_downward', on_click=lambda _, m=move: m(1)).props('flat round dense size=sm')
                ui.button(icon='close', on_click=lambda _, i=index: (draft['steps'].pop(i), steps_view.refresh())) \
                    .props('flat round dense size=sm color=negative').tooltip('Quitar')
    wb.W['composite_refresh'] = steps_view.refresh

    names = ('Pasos', 'Opciones')
    chosen = tab.get('req_tab') if tab.get('req_tab') in names else 'Pasos'
    with ui.splitter(horizontal=True, value=60, limits=(20, 90)).classes('w-full grow').style('min-height:0') as split:
        with split.before:
            with ui.tabs(value=chosen, on_change=lambda e: tab.__setitem__('req_tab', e.value)) \
                    .props('dense align=left no-caps').classes('px-2') as tabs:
                for name in names:
                    ui.tab(name).mark(f'wb-flow-{name.lower()}')
            with ui.tab_panels(tabs, value=chosen).classes('w-full').props('keep-alive'):
                with ui.tab_panel('Pasos').classes('p-2 gap-2'):
                    steps_view()
                    with ui.row().classes('w-full items-center gap-2 no-wrap'):
                        picker = ui.select({i: f'{"UI" if t["kind"] == "UI" else "API"} · {t["title"]}'
                                            for i, t in tests.items()}, label='Agregar una prueba', with_input=True) \
                            .props('outlined dense options-dense').classes('grow').mark('wb-flow-add')

                        def add():
                            if not picker.value:
                                raise ValueError('Elige la prueba que quieres agregar')
                            add_step(draft, tests[picker.value])
                            picker.set_value(None)
                            steps_view.refresh()
                        ui.button('Agregar', icon='add', on_click=guard(add)).props('outline dense no-caps color=primary') \
                            .mark('wb-flow-add-button')
                    ui.label('Un paso solo usa respuestas de pasos anteriores a él; al guardar se vuelve a validar.') \
                        .classes('text-xs text-gray-500')
                with ui.tab_panel('Opciones').classes('p-2 gap-2'):
                    _draw_flow_options(wb, draft, project_id)
        with split.after:
            with ui.column().classes('w-full no-wrap gap-0').style('height:100%;overflow:auto'):
                wb.response_view()


def _draw_flow_options(wb, draft, project_id):
    features = wb.features(project_id) if project_id else {}
    if draft.get('feature_id') not in features:
        draft['feature_id'] = None
    ui.select({None: 'Sin funcionalidad', **features}, label='Funcionalidad (opcional)') \
        .props('outlined dense').classes('w-72').bind_value(draft, 'feature_id')
    ui.label('Variables compartidas iniciales').classes('text-sm font-medium mt-2')
    ui.label('Disponibles como {{nombre}} en todos los pasos; lo que un paso extrae se suma para los siguientes.') \
        .classes('text-xs text-gray-500')
    dict_editor(draft.setdefault('variables', {}), 'Variable', 'Valor')
    ui.number('Consecutivo propio del flujo (opcional)', precision=0).props('outlined dense clearable').classes('w-72') \
        .bind_value(draft, 'seq_start').tooltip('{{seq}} arranca en este número y sube de a uno por paso en cada corrida')
    datasets = wb.datasets(project_id) if project_id else {}
    ui.label('Sorteos (una fila al azar por corrida, compartida por todos los pasos: {{draw:alias.columna}})') \
        .classes('text-sm font-medium mt-2')

    @ui.refreshable
    def draws_view():
        if not datasets:
            ui.label('No hay conjuntos de datos en este proyecto.').classes('text-xs text-gray-500')
            return
        for draw in draft['draws']:
            with ui.row().classes('w-full items-center gap-2 no-wrap'):
                ui.input('Nombre del sorteo', value=draw.get('alias', '')).props('outlined dense').classes('w-44') \
                    .on_value_change(lambda e, d=draw: d.__setitem__('alias', (e.value or '').strip()))
                ui.select(datasets, value=draw['dataset_id'] if draw.get('dataset_id') in datasets else None,
                          label='Conjunto de datos') \
                    .props('outlined dense').classes('grow') \
                    .on_value_change(lambda e, d=draw: d.__setitem__('dataset_id', e.value))
                ui.button(icon='delete', on_click=lambda _, d=draw: (draft['draws'].remove(d), draws_view.refresh())) \
                    .props('flat round dense color=negative')
        ui.button('Agregar sorteo', icon='add', on_click=lambda: (
            draft['draws'].append({'alias': f'dato{len(draft["draws"]) + 1}', 'dataset_id': next(iter(datasets))}),
            draws_view.refresh())).props('flat dense no-caps color=primary')
    draws_view()


def draw_suite(wb):
    tab = wb.tab
    draft = tab['draft']
    project_id = (draft.get('source') or {}).get('project_id') or wb.pid
    tests = {i: t for i, t in tests_of(wb, project_id).items() if t['kind'] == 'HTTP'}
    flows = flows_of(wb, project_id)
    envs = _environments(wb, project_id)
    _header(wb, draft, 'suite')
    with ui.row().classes('w-full items-center gap-2 no-wrap px-3'):
        if draft.get('env_id') not in envs:
            draft['env_id'] = ''      # taken from the first loose test added, or chosen here
        ui.select({'': 'Elige un ambiente', **envs}, label='Ambiente (para las pruebas sueltas)').props('outlined dense options-dense') \
            .classes('w-72').bind_value(draft, 'env_id')
        ui.select(POLICIES, label='Política de fallo').props('outlined dense').classes('w-56') \
            .bind_value(draft, 'on_failure')

    @ui.refreshable
    def members_view():
        if not draft['members']:
            ui.label('Sin miembros todavía: agrega flujos y pruebas API abajo o con «+» en el árbol.') \
                .classes('text-sm text-gray-500')
        for index, member in enumerate(draft['members']):
            item = (flows if member['type'] == 'flow' else tests).get(member['id'])
            with ui.row().classes('items-center w-full gap-2 no-wrap').mark('wb-suite-member'):
                ui.label(f'{index + 1}.').classes('w-6 text-gray-500')
                badge('Flujo' if member['type'] == 'flow' else 'Prueba',
                      'attention' if member['type'] == 'flow' else 'primary', classes='text-xs')
                ui.label(item['title'] if item else '(eliminado)').classes('text-sm grow truncate')

                def move(delta, i=index):
                    j = i + delta
                    if 0 <= j < len(draft['members']):
                        draft['members'][i], draft['members'][j] = draft['members'][j], draft['members'][i]
                        members_view.refresh()
                ui.button(icon='arrow_upward', on_click=lambda _, m=move: m(-1)).props('flat round dense size=sm')
                ui.button(icon='arrow_downward', on_click=lambda _, m=move: m(1)).props('flat round dense size=sm')
                ui.button(icon='close', on_click=lambda _, i=index: (draft['members'].pop(i), members_view.refresh())) \
                    .props('flat round dense size=sm color=negative')
    wb.W['composite_refresh'] = members_view.refresh
    with ui.splitter(horizontal=True, value=60, limits=(20, 90)).classes('w-full grow').style('min-height:0') as split:
        with split.before:
            with ui.column().classes('w-full p-2 gap-2'):
                members_view()
                options = {f'flow:{i}': f'Flujo · {f["title"]}' for i, f in flows.items()}
                options.update({f'case:{i}': f'API · {t["title"]}' for i, t in tests.items()})
                with ui.row().classes('w-full items-center gap-2 no-wrap'):
                    picker = ui.select(options, label='Agregar un flujo o una prueba API', with_input=True) \
                        .props('outlined dense options-dense').classes('grow').mark('wb-suite-add')

                    def add():
                        if not picker.value:
                            raise ValueError('Elige el flujo o la prueba que quieres agregar')
                        kind, item_id = picker.value.split(':', 1)
                        add_member(draft, kind, item_id, (tests.get(item_id) or {}).get('environment_id'))
                        picker.set_value(None)
                        members_view.refresh()
                    ui.button('Agregar', icon='add', on_click=guard(add)).props('outline dense no-caps color=primary')
                ui.label('Cada flujo usa sus propios ambientes; las pruebas sueltas usan el ambiente de la suite.') \
                    .classes('text-xs text-gray-500')
        with split.after:
            with ui.column().classes('w-full no-wrap gap-0').style('height:100%;overflow:auto'):
                wb.response_view()


def draw_result(wb):
    """The last run of a flow or a suite: its status and the outcome of each step (or member)."""
    tab = wb.tab
    result = tab['result']
    with ui.row().classes('w-full items-center gap-2 px-3 pt-2'):
        ui.label('RESULTADO').classes('text-xs font-semibold text-gray-400 tracking-wide')
        if result is not None:
            badge('Ejecución · cuenta', 'positive', classes='text-xs').mark('wb-counted') \
                .tooltip('Quedó en el historial de ejecuciones')
    if result is None:
        with ui.column().classes('w-full items-center justify-center text-gray-400 gap-1').style('min-height:140px'):
            ui.icon('playlist_play', size='xl')
            ui.label('Guarda y pulsa Ejecutar: la corrida cuenta y queda en el historial de ejecuciones.')
        return
    entries = run_follow.entries_of(result)
    flow = result.get('target_type') == 'WORKFLOW'
    project_id = (tab['draft'].get('source') or {}).get('project_id') or wb.pid
    with ui.row().classes('items-center gap-3 px-3 py-2'):
        _status(run_follow.status_of(result)).mark('wb-composite-status')
        ui.label(f'{len(entries)} paso(s)' if flow else f'{len(entries)} miembro(s)').classes('text-sm text-gray-600')
        ui.button('Ver detalle y evidencia', icon='fact_check',
                  on_click=lambda: execution_detail.show(project_id, result['id'])) \
            .props('flat dense size=sm no-caps color=grey-8').mark('wb-evidence')
    for entry in entries:
        with ui.row().classes('items-center gap-2 px-3 no-wrap'):
            _status(entry.get('status'))
            ui.label(entry.get('alias') or entry.get('name') or entry.get('case_name') or '—').classes('text-sm font-medium')
            detail = entry.get('case_name') if entry.get('alias') else ''
            if entry.get('environment'):
                detail = f'{detail} · {entry["environment"]}' if detail else entry['environment']
            if (entry.get('attempts') or 1) > 1:
                detail += f' · {entry["attempts"]} intentos'
            if detail:
                ui.label(detail).classes('text-xs text-gray-500 truncate')
            if entry.get('error'):
                ui.label(entry['error']).classes('text-xs text-red-700 truncate')
