"""The editor of a browser test inside a workbench tab (E6.2b-2c): browse or record on a separate browser, the steps
(each an action with its locator and values, in order), the options of a run and the Codegen importer; and its
result (the outcome of each step, with the run's evidence). The steps vocabulary, the browser on the desktop and
the Codegen translation are capabilities; nothing here knows Playwright."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, guard

LOCATOR_LABELS = {'label': 'Etiqueta (label)', 'text': 'Texto', 'role': 'Rol ARIA', 'testid': 'data-testid',
                  'placeholder': 'Placeholder'}
ROLES = ['button', 'link', 'heading', 'textbox', 'checkbox', 'combobox', 'listitem', 'row', 'cell', 'tab', 'dialog', 'img']
FIELD_LABELS = {'url': 'URL o ruta', 'value': 'Valor', 'expected': 'Esperado'}
STATUS_TONES = {'passed': ('Pasó', 'positive'), 'failed': ('Falló', 'negative'), 'error': ('Error', 'negative')}


def status_badge(status):
    label, tone = STATUS_TONES.get(status or '', (status or '—', 'neutral'))
    return badge(label, tone, classes='text-xs')


def vocabulary(wb):
    """{action: {label, needs}}, asked once per bench."""
    if getattr(wb, 'ui_vocabulary', None) is None:
        wb.ui_vocabulary = session.invoke('materialization.ui_steps.vocabulary')['actions']
    return wb.ui_vocabulary


def _blank_step():
    return {'action': 'click', 'locator': {'by': 'role', 'role': 'button', 'name': ''}}


def draw(wb):
    """The UI tab's editor: name and actions, environment, browse/record, then steps | options | Codegen."""
    tab = wb.tab
    draft = tab['draft']
    context = wb.context()
    actions = vocabulary(wb)
    environments = [e for e in wb.h.environments()
                    if not (draft.get('source') or {}).get('project_id')
                    or e.get('project_id') == draft['source']['project_id'] or e['id'] == draft.get('env_id')]
    with ui.row().classes('w-full items-center gap-2 no-wrap px-3 pt-2'):
        ui.input(placeholder='Prueba UI sin nombre').props('borderless dense').classes('text-lg font-medium grow') \
            .bind_value(draft, 'name').mark('wb-name')
        wb.source_view()
        for extension in wb.extensions_for('toolbar'):
            extension.render(context)
        ui.button('Guardar', icon='save', on_click=guard(wb.save)).props('outline dense no-caps color=primary') \
            .mark('wb-save').tooltip('Actualiza lo abierto, o lo crea en el proyecto activo')
    with ui.row().classes('w-full items-center gap-2 no-wrap px-3'):
        options = {e['id']: f'{wb.projects.get(e.get("project_id"), "sin proyecto")} · {e["name"]}' for e in environments}
        if draft.get('env_id') not in options:
            draft['env_id'] = ''
        ui.select({'': 'Elige un ambiente', **options}, label='Ambiente').props('outlined dense options-dense') \
            .classes('w-56').bind_value(draft, 'env_id').mark('wb-env')
        scheme = ui.select(['https', 'http'], value='https', label='Proto.').props('outlined dense').classes('w-20')
        target = ui.input(placeholder='Dirección a navegar o grabar: ejemplo.com/login').props('outlined dense') \
            .classes('grow').mark('wb-ui-target')

        def address():
            if not (target.value or '').strip():
                raise ValueError('Escribe la dirección a navegar o grabar')
            return {'url': target.value, 'scheme': scheme.value}

        async def browse():
            opening = session.in_background('execution.browser.open', address())
            ui.notify('Se abrirá una ventana de navegador aparte en tu escritorio. Ciérrala al terminar; no se guarda '
                      'nada.', type='info')
            await run.io_bound(opening)

        async def record():
            recording = session.in_background('execution.browser.record', address())
            ui.notify('Se abrirán, aparte en tu escritorio, el navegador y el Inspector de grabación. Interactúa ahí y '
                      'cierra el navegador para terminar.', type='info')
            add_recorded(await run.io_bound(recording))
        ui.button('Navegar', icon='travel_explore', on_click=guard(browse)).props('outline dense no-caps') \
            .tooltip('Solo mira: no cambia la prueba')
        ui.button('Grabar', icon='fiber_manual_record', on_click=guard(record)).props('dense no-caps color=negative') \
            .tooltip('Agrega al final de los pasos lo que hagas en la ventana')
        ui.button('Ejecutar', icon='play_arrow', on_click=guard(wb.run_ui)).props('color=primary').mark('wb-run')
    report = ui.column().classes('w-full gap-1 px-3')

    def add_recorded(result):
        if not result['steps'] and not result['unsupported']:
            raise ValueError('No se generó ninguna grabación')
        draft['steps'].extend(result['steps'])
        report.clear()
        with report:
            ui.label(f'{len(result["steps"])} paso(s) agregado(s), {len(result["unsupported"])} instrucción(es) no '
                     'soportada(s).').classes('text-sm font-medium')
            for item in result['unsupported']:
                ui.label(f'⚠ Línea {item["line"]}: {item["reason"]}').classes('text-xs text-amber-700 font-mono')
        steps_view.refresh()
        ui.notify(f'{len(result["steps"])} paso(s) agregado(s) a la prueba', type='positive')

    @ui.refreshable
    def steps_view():
        _draw_steps(draft, actions, steps_view)

    names = ('Pasos', 'Opciones', 'Codegen')
    chosen = tab.get('req_tab') if tab.get('req_tab') in names else 'Pasos'
    with ui.splitter(horizontal=True, value=62, limits=(20, 90)).classes('w-full grow').style('min-height:0') as split:
        with split.before:
            with ui.tabs(value=chosen, on_change=lambda e: tab.__setitem__('req_tab', e.value)) \
                    .props('dense align=left no-caps').classes('px-2') as tabs:
                for name in names:
                    ui.tab(name).mark(f'wb-ui-{name.lower()}')
            with ui.tab_panels(tabs, value=chosen).classes('w-full').props('keep-alive'):
                with ui.tab_panel('Pasos').classes('p-2 gap-2'):
                    ui.label('Cada paso se ejecuta en orden. Los valores admiten {{variables}} del ambiente o del '
                             'flujo.').classes('text-xs text-gray-500')
                    steps_view()
                    ui.button('Agregar paso', icon='add', on_click=lambda: (draft['steps'].append(_blank_step()),
                                                                             steps_view.refresh())) \
                        .props('outline dense no-caps color=primary').mark('wb-ui-add-step')
                with ui.tab_panel('Opciones').classes('p-2 gap-2'):
                    ui.number('Tiempo de espera por paso (ms)', min=500, max=120000).props('outlined dense') \
                        .classes('w-64').bind_value(draft, 'timeout_ms')
                    ui.checkbox('Grabar video de la ejecución').bind_value(draft, 'record_video') \
                        .tooltip('A demanda: queda como evidencia junto a la captura y la traza. No disponible con '
                                 '«Navegador en vivo» ni con la sesión MCP.').mark('wb-ui-record-video')
                    ui.checkbox('Capturar pantalla en cada paso').bind_value(draft, 'record_step_screenshots') \
                        .tooltip('Una captura después de cada paso, no solo al final. No disponible con la sesión MCP.') \
                        .mark('wb-ui-step-screenshots')
                with ui.tab_panel('Codegen').classes('p-2 gap-2'):
                    ui.label('Pega un script de Playwright Codegen para importar sus pasos sin abrir un navegador.') \
                        .classes('text-xs text-gray-500')
                    pasted = ui.textarea('Script Python de Codegen').props('outlined autogrow') \
                        .classes('w-full font-mono').mark('wb-ui-codegen')
                    ui.button('Importar pasos', icon='playlist_add',
                              on_click=guard(lambda: add_recorded(session.invoke(
                                  'materialization.ui_steps.from_codegen', {'script': pasted.value or ''})))) \
                        .props('outline dense no-caps')
        with split.after:
            with ui.column().classes('w-full no-wrap gap-0').style('height:100%;overflow:auto'):
                wb.response_view()


def _draw_steps(draft, actions, steps_view):
    if not draft['steps']:
        ui.label('Sin pasos todavía: agrégalos, grábalos o impórtalos desde Codegen.').classes('text-sm text-gray-500')
    for index, step in enumerate(draft['steps']):
        if step.get('action') not in actions:
            step['action'] = 'click'
        needs = actions[step['action']]['needs']
        with ui.card().classes('w-full').props('flat bordered').mark('wb-ui-step'):
            with ui.row().classes('w-full items-center gap-2 no-wrap'):
                ui.label(str(index + 1)).classes('w-6 text-gray-500')

                def change_action(event, s=step):
                    s['action'] = event.value
                    if 'locator' in actions[event.value]['needs'] and not isinstance(s.get('locator'), dict):
                        s['locator'] = {'by': 'label', 'value': ''}
                    steps_view.refresh()
                ui.select({k: v['label'] for k, v in actions.items()}, value=step['action'], on_change=change_action) \
                    .props('outlined dense options-dense').classes('w-48')
                if 'locator' in needs:
                    spec = step.setdefault('locator', {'by': 'label', 'value': ''})

                    def change_by(event, sp=spec):
                        frame = sp.get('frame')
                        sp.clear()
                        sp['by'] = event.value
                        if frame:
                            sp['frame'] = frame     # the iframe does not depend on the kind of locator
                        steps_view.refresh()
                    ui.select(LOCATOR_LABELS, value=spec.get('by', 'label'), on_change=change_by) \
                        .props('outlined dense').classes('w-40')
                    if spec.get('by') == 'role':
                        ui.select(ROLES, value=spec.get('role'), label='Rol', new_value_mode='add-unique', with_input=True) \
                            .props('outlined dense').classes('w-32') \
                            .on_value_change(lambda e, sp=spec: sp.__setitem__('role', e.value))
                        ui.input('Nombre accesible', value=spec.get('name', '')).props('outlined dense').classes('grow') \
                            .on_value_change(lambda e, sp=spec: sp.__setitem__('name', e.value))
                    else:
                        ui.input('Valor del locator', value=spec.get('value', '')).props('outlined dense').classes('grow') \
                            .on_value_change(lambda e, sp=spec: sp.__setitem__('value', e.value))
                for field in ('url', 'value', 'expected'):
                    if field in needs:
                        ui.input(FIELD_LABELS[field], value=str(step.get(field, ''))).props('outlined dense') \
                            .classes('w-48' if 'locator' in needs else 'grow') \
                            .on_value_change(lambda e, s=step, f=field: s.__setitem__(f, e.value))

                def move(delta, i=index):
                    j = i + delta
                    if 0 <= j < len(draft['steps']):
                        draft['steps'][i], draft['steps'][j] = draft['steps'][j], draft['steps'][i]
                        steps_view.refresh()
                ui.button(icon='arrow_upward', on_click=lambda _, m=move: m(-1)).props('flat round dense size=sm') \
                    .tooltip('Subir')
                ui.button(icon='arrow_downward', on_click=lambda _, m=move: m(1)).props('flat round dense size=sm') \
                    .tooltip('Bajar')
                ui.button(icon='delete', on_click=lambda _, s=step: (draft['steps'].remove(s), steps_view.refresh())) \
                    .props('flat round dense size=sm color=negative').tooltip('Quitar')
            if 'locator' in needs:
                with ui.row().classes('w-full items-center gap-2 no-wrap pl-8'):
                    spec = step['locator']
                    ui.input('Iframe CSS (opcional)', value=spec.get('frame', '')).props('outlined dense').classes('w-48') \
                        .tooltip('Selector CSS del <iframe> que contiene el elemento; vacío si no está en un iframe') \
                        .on_value_change(lambda e, sp=spec: sp.__setitem__('frame', e.value) if (e.value or '').strip()
                                         else sp.pop('frame', None))
                    ui.checkbox('Solo el primero que coincida', value=bool(spec.get('first'))).props('dense') \
                        .on_value_change(lambda e, sp=spec: sp.__setitem__('first', True) if e.value else sp.pop('first', None))


def draw_result(wb):
    """The result of the tab's last run: the outcome of each step, and the run's evidence when it was just run."""
    tab = wb.tab
    result = tab['result']
    with ui.row().classes('w-full items-center gap-2 px-3 pt-2'):
        ui.label('RESULTADO').classes('text-xs font-semibold text-gray-400 tracking-wide')
        wb.draw_counted(tab)
    if result is None:
        with ui.column().classes('w-full items-center justify-center text-gray-400 gap-1').style('min-height:160px'):
            ui.icon('play_circle', size='xl')
            ui.label('Elige un ambiente y pulsa Ejecutar (Ctrl+Enter).')
            ui.label('Lo que ejecutas sin guardar queda en tu historial; una prueba guardada y sin cambios cuenta.') \
                .classes('text-sm')
        return
    steps = result.get('steps') or []
    with ui.row().classes('items-center gap-3 px-3 py-2'):
        status_badge(result.get('status')).mark('wb-ui-status')
        if result.get('duration_ms') is not None:
            ui.label(f'{result["duration_ms"]} ms · {len(steps)} paso(s) ejecutado(s)').classes('text-sm text-gray-600')
        if tab['run']:
            ui.button('Ver detalle y evidencia', icon='fact_check', on_click=guard(wb.show_execution)) \
                .props('flat dense size=sm no-caps color=grey-8').mark('wb-evidence')
    if result.get('error'):
        ui.label(result['error']).classes('text-sm text-red-700 px-3 whitespace-pre-wrap')
    labels = {k: v['label'] for k, v in vocabulary(wb).items()}
    planned = tab['draft'].get('steps') or []
    for outcome in steps:
        index = outcome.get('index', 0)
        step = planned[index] if index < len(planned) else {}
        with ui.row().classes('items-center gap-2 px-3 no-wrap'):
            ui.icon('check_circle' if outcome.get('passed') else 'cancel',
                    color='positive' if outcome.get('passed') else 'negative', size='sm')
            ui.label(f'{index + 1}. {labels.get(outcome.get("action"), outcome.get("action"))}').classes('text-sm')
            locator = step.get('locator') or {}
            detail = locator.get('name') or locator.get('value') or step.get('url') or step.get('value') or ''
            if detail:
                ui.label(str(detail)).classes('text-xs text-gray-500 truncate')

