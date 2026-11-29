"""The workbench's own panels (CR-3): what a tab offers besides its editor — capturing the bench as evidence and
reporting a defect with what the tab tried. Each one is an `Extension` like the host's, drawn by the screen in its
place; everything goes through capabilities."""
from __future__ import annotations

import copy

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard
from feid_quality.entrypoints.web.materialization.widgets import status_chip
from feid_quality.entrypoints.web.shared import execution_detail, screen_capture
from feid_quality.entrypoints.web.shared.defect_report import report_dialog

from . import drafts
from .host import Extension, WorkbenchContext

CAPTURE_PANE = '.ltw-capture-pane'


# --------------------------------------------------------------------------- screen captures (toolbar)

def _render_capture(context: WorkbenchContext) -> None:
    state = {'recording': False}
    client = ui.context.client

    def show(capture):
        """At the page's root: inside the clicked button, the refresh of the buttons would take the dialog away."""
        try:
            with client.layout:
                execution_detail.show(context.project_id or session.active_project_id(), capture['id'])
        except RuntimeError:
            pass   # the capture is kept anyway; the page went away before its detail could open

    async def screenshot():
        capture = await screen_capture.screenshot(CAPTURE_PANE, drafts.title_of(context.draft()), context.project_id,
                                                  client=client)
        ui.notify('Captura guardada', type='positive')
        show(capture)

    async def toggle():
        if state['recording']:
            capture = await screen_capture.stop_recording(drafts.title_of(context.draft()), context.project_id,
                                                          client=client)
            state['recording'] = False
            ui.notify('Video guardado', type='positive')
            buttons.refresh()
            show(capture)
        else:
            await screen_capture.start_recording(CAPTURE_PANE, client=client)
            state['recording'] = True
            buttons.refresh()
            ui.notify('Grabando — toca de nuevo para detener', type='info')

    @ui.refreshable
    def buttons():
        ui.button(icon='photo_camera', on_click=guard(screenshot)).props('flat round dense').mark('wb-capture-screenshot') \
            .tooltip('Capturar la pantalla del banco (como evidencia)')
        ui.button(icon='stop_circle' if state['recording'] else 'videocam', on_click=guard(toggle)) \
            .props(f'flat round dense color={"negative" if state["recording"] else ""}').mark('wb-record-video') \
            .tooltip('Detener grabación' if state['recording'] else 'Capturar video (sucesión de fotos) del banco')
    buttons()


# --------------------------------------------------------------------------- reporting a defect (toolbar)

def report_from_tab(context: WorkbenchContext) -> None:
    """With the evidence of the tab's last try: its execution if it just ran (counted or not), or the answer it
    shows from the person's history."""
    project_id = context.project_id
    if not project_id:
        raise ValueError('Elige un proyecto activo para reportar el defecto')
    draft, run, result = context.draft(), context.run(), context.result()
    source = draft.get('source') or {}
    implementation_id = source.get('id') if source.get('type') == 'implementation' else None
    counted = bool(run) and bool(run.get('implementation_id')) and context.counted()
    detection = {'kind': 'EXECUTION' if counted else ('EXPLORATION' if (run or result) else 'MANUAL'),
                 'execution_id': run['id'] if counted else None, 'record_id': None if counted else context.record(),
                 'implementation_id': implementation_id,
                 'environment_id': (run or {}).get('environment_id') or draft.get('env_id') or None}   # where it ran
    if run:
        ref = {'record_id': run['id']} if counted else {'unsaved': run}
        brief = session.invoke('execution.failure.get', {**ref, 'within_flow': False}, project_id=project_id)['failure']
    elif result:
        brief = session.invoke('execution.failure.of_answer', {'request': drafts.request_of(draft), 'answer': result},
                               project_id=project_id)['failure']
    else:
        brief = {}
    report_dialog(project_id=project_id, title=brief.get('title') or draft.get('name') or '', failure_brief=brief,
                  detection=detection,
                  on_reported=lambda d: ui.notify(f'Defecto {d["code"]} reportado: lo encuentras en «Defectos»',
                                                  type='positive'))


def _render_report_defect(context: WorkbenchContext) -> None:
    ui.button(icon='bug_report', on_click=guard(lambda: report_from_tab(context))) \
        .props('flat round dense color=negative').tooltip('Reportar un defecto con la evidencia de esta pestaña') \
        .mark('wb-report-defect')


# --------------------------------------------------------------------------- the same request with several inputs

BATCH_MODES = {'exact': 'Respuesta exacta (ignorando campos volátiles)', 'structure': 'Solo estructura (JSON Schema)',
               'status': 'Solo código HTTP'}


def _names(draft: dict) -> tuple[list[str], str | None]:
    """The {{variables}} of the request, or why it cannot say yet."""
    found = session.invoke('execution.requests.placeholders', {'request': drafts.request_of(draft)})
    return found['names'], found['problem']


def _with_values(draft: dict, values: dict) -> dict:
    request = drafts.request_of(draft)
    request['variables'] = {**request['variables'], **values}
    return request


def _render_batch(context: WorkbenchContext) -> None:
    """Each row runs the request with its values (a try: nothing counts); the batch can be saved as a flow of the
    active project — one test per row, checked against the answer that row got."""
    state = {'rows': [{'name': 'fila 1', 'values': {}}], 'results': {}}
    ui.label('Misma petición con distintas entradas').classes('font-medium')
    ui.label('Escribe {{variables}} en la petición (p. ej. /api/users/{{id}}) y define un valor por fila.') \
        .classes('text-xs text-gray-500')

    @ui.refreshable
    def rows_view():
        names, problem = _names(context.draft())
        if problem:
            ui.label(f'Define primero la petición: {problem}').classes('text-amber-700 text-sm')
            return
        if not names:
            ui.label('La petición no tiene {{variables}} todavía.').classes('text-amber-700 text-sm')
            return
        for index, row in enumerate(state['rows']):
            with ui.row().classes('w-full items-center gap-1 no-wrap'):
                ui.input('Nombre', value=row['name']).props('outlined dense').classes('w-28') \
                    .on_value_change(lambda e, r=row: r.__setitem__('name', e.value))
                for name in names:
                    ui.input(name, value=str(row['values'].get(name, ''))).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, r=row, n=name: r['values'].__setitem__(n, e.value))
                result = state['results'].get(index)
                if result:
                    status_chip(result.get('http_status'), result['status'] == 'error')
                ui.button(icon='close', on_click=lambda _, i=index: (state['rows'].pop(i), state['results'].clear(),
                                                                     rows_view.refresh(), results_view.refresh())) \
                    .props('flat round dense size=sm color=grey')

    @ui.refreshable
    def results_view():
        for index, row in enumerate(state['rows']):
            result = state['results'].get(index)
            if not result:
                continue
            with ui.expansion().classes('w-full border rounded mb-1').props('dense') as item:
                with item.add_slot('header'):
                    with ui.row().classes('items-center gap-2 w-full no-wrap'):
                        status_chip(result.get('http_status'), result['status'] == 'error')
                        ui.label(row['name']).classes('font-medium')
                        ui.label(f'{result.get("duration_ms", "—")} ms').classes('text-xs text-gray-500')
                ui.code(drafts.pretty(result.get('body') or result.get('error') or '')[:20000], language='json').classes('w-full')

    rows_view()
    with ui.row().classes('gap-1'):
        ui.button('Agregar fila', icon='add', on_click=lambda: (
            state['rows'].append({'name': f'fila {len(state["rows"]) + 1}', 'values': {}}), rows_view.refresh())) \
            .props('flat dense size=sm color=primary no-caps')
        ui.button('Actualizar columnas', icon='refresh', on_click=lambda: rows_view.refresh()).props('flat dense size=sm no-caps')
    paste = ui.textarea('Pegar filas: una por línea, valores separados por coma').props('outlined dense autogrow').classes('w-full')

    def load_pasted():
        names, problem = _names(context.draft())
        if problem:
            raise ValueError(problem)
        rows = [{'name': f'fila {i}', 'values': dict(zip(names, [p.strip() for p in line.split(',')]))}
                for i, line in enumerate((paste.value or '').splitlines(), 1) if line.strip()]
        if not rows:
            raise ValueError('No hay líneas para importar')
        state['rows'][:] = rows
        state['results'].clear()
        rows_view.refresh()
        results_view.refresh()
    ui.button('Cargar filas', icon='content_paste', on_click=guard(load_pasted)).props('flat dense size=sm no-caps')

    async def run_batch():
        draft = context.draft()
        names, problem = _names(draft)
        if problem:
            raise ValueError(problem)
        if not names:
            raise ValueError('La petición no tiene {{variables}}')
        state['results'].clear()
        for index, row in enumerate(state['rows']):
            request = _with_values(draft, {n: row['values'].get(n, '') for n in names})
            request['name'] = row['name']
            sent = await run.io_bound(session.in_background('execution.requests.send', {'request': request}))
            state['results'][index] = sent['result']
        rows_view.refresh()
        results_view.refresh()
    ui.button('Ejecutar lote', icon='play_arrow', on_click=guard(run_batch)).props('color=positive dense no-caps') \
        .mark('wb-batch-run')
    results_view()
    ui.separator()
    flow_name = ui.input('Nombre del flujo', value='Regresión (lote)').props('outlined dense').classes('w-full')
    batch_mode = ui.select(BATCH_MODES, value='exact').props('outlined dense options-dense').classes('w-full')
    batch_ignore = ui.input('Ignorar campos (JSONPath, coma)').props('outlined dense').classes('w-full')

    def save_batch():
        project_id = context.project_id
        if not project_id:
            raise ValueError('Elige un proyecto activo para guardar el lote')
        draft = context.draft()
        names, problem = _names(draft)
        if problem:
            raise ValueError(problem)
        if len(state['results']) != len(state['rows']) or any(r['status'] == 'error' for r in state['results'].values()):
            raise ValueError('Ejecuta el lote completo (sin errores de conexión) antes de guardarlo')
        ignore = [p.strip() for p in (batch_ignore.value or '').split(',') if p.strip()]
        name = (flow_name.value or 'Lote').strip()
        parts = session.invoke('execution.requests.implementation_parts', {'kind': 'api', 'request': drafts.request_of(draft)},
                               project_id=project_id)
        base = parts['steps'][0]['technical']
        tests = []
        for index, row in enumerate(state['rows'], 1):
            result = state['results'][index - 1]
            technical = {**copy.deepcopy(base), 'variables': {**base['variables'],
                                                               **{n: row['values'].get(n, '') for n in names}}}
            technical['assertions'] = session.invoke('materialization.assertions.snapshot', {
                'http_status': result['http_status'], 'body': result.get('body') or '', 'mode': batch_mode.value,
                'ignore': ignore})['assertions']
            tests.append(session.invoke('materialization.implementations.create', {
                'title': f'{name} · {row["name"] or index}', 'steps': [{'kind': 'HTTP', 'technical': technical}],
                'environment_id': parts['environment_id'], 'attributes': parts['attributes']},
                project_id=project_id)['implementation'])
        flow = session.invoke('materialization.workflows.create', {
            'title': name, 'environment_id': parts['environment_id'],
            'steps': [{'implementation_id': t['id']} for t in tests]}, project_id=project_id)['workflow']
        context.refresh()
        ui.notify(f'{len(tests)} casos guardados en el flujo «{flow["title"]}»', type='positive')
    ui.button('Guardar lote como flujo', icon='playlist_add_check', on_click=guard(save_batch)) \
        .props('outline dense no-caps')
    ui.label('Se guarda en el proyecto activo.').classes('text-xs text-gray-500')


EXTENSIONS = [
    Extension('capture', 'Capturas', 'photo_camera', _render_capture, placement='toolbar', kinds=('api', 'ui')),
    Extension('defect', 'Reportar defecto', 'bug_report', _render_report_defect, placement='toolbar',
              kinds=('api', 'ui')),
    Extension('batch', 'Lote', 'table_rows', _render_batch, kinds=('api',)),
]
