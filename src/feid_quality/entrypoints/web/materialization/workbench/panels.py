"""The workbench's own panels (CR-3): what a tab offers besides its editor — capturing the bench as evidence and
reporting a defect with what the tab tried. Each one is an `Extension` like the conversation's, drawn by the screen in its
place; everything goes through capabilities."""
from __future__ import annotations

import copy
import json
import os

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, guard, source_text
from feid_quality.entrypoints.web.shared.widgets import status_chip
from feid_quality.entrypoints.web.shared import execution_detail, screen_capture
from feid_quality.entrypoints.web.shared.defect_report import report_dialog

from . import drafts
from .context import Extension, WorkbenchContext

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


def _names(context: WorkbenchContext) -> tuple[list[str], str | None]:
    """The {{variables}} of the request, or why it cannot say yet."""
    draft = context.draft()
    source = draft.get('source') or {}
    collection_id = source.get('collection_id') if source.get('type') == 'collection_item' else None
    found = session.invoke('execution.requests.placeholders', {'request': drafts.request_of(draft),
                                                               'collection_id': collection_id},
                           project_id=context.project_id)
    return found['names'], found['problem']


def _with_values(draft: dict, values: dict) -> dict:
    request = drafts.request_of(draft)
    request['variables'] = {**request['variables'], **values}
    return request


def _render_batch(context: WorkbenchContext) -> None:
    """Each row runs the request with its values (a try: nothing counts); the batch can be saved as a flow of the
    active project — one test per row, checked against the answer that row got."""
    state = context.state().setdefault('batch', {'rows': [{'name': 'fila 1', 'values': {}}], 'results': {}})
    # ^ the tab's: the inspector is redrawn after each send, and the rows typed stay
    ui.label('Misma petición con distintas entradas').classes('font-medium')
    ui.label('Escribe {{variables}} en la petición (p. ej. /api/users/{{id}}) y define un valor por fila.') \
        .classes('text-xs text-gray-500')

    @ui.refreshable
    def rows_view():
        names, problem = _names(context)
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
        names, problem = _names(context)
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
        names, problem = _names(context)
        if problem:
            raise ValueError(problem)
        if not names:
            raise ValueError('La petición no tiene {{variables}}')
        state['results'].clear()
        for index, row in enumerate(state['rows']):
            request = _with_values(draft, {n: row['values'].get(n, '') for n in names})
            request['name'] = row['name']
            sent = await run.io_bound(session.in_background('execution.requests.send', {'request': request},
                                                             project_id=context.project_id))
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
        names, problem = _names(context)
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


# --------------------------------------------------------------------------- the agents' protocol

def failing(execution: dict | None) -> bool:
    """The tab's last execution failed (an error, or a check that did not pass)."""
    return execution is not None and (execution['outcome'] == 'ERROR'
                                      or any(not e['passed'] for e in execution.get('evaluations', [])))


def failure_of(context: WorkbenchContext) -> dict:
    """The ltw.failure/1 of the tab's last execution, on its own (not within a flow)."""
    execution = context.run()
    ref = {'record_id': execution['id']} if context.counted() else {'unsaved': execution}
    return session.invoke('execution.failure.get', {**ref, 'within_flow': False},
                          project_id=context.project_id or session.active_project_id())['failure']


def import_spec(context: WorkbenchContext, text: str, import_all: bool, out) -> None:
    """Validates a pasted ltw.spec/1; then imports it into the active project, or opens its first case in a tab."""
    try:
        spec = json.loads(text or '')
    except ValueError as exc:
        raise ValueError(f'No es JSON válido: {exc}')
    result = session.invoke('agents.specs.validate', {'spec': spec}, project_id=context.project_id)
    out.clear()
    with out:
        for e in result['errors']:
            ui.label(f'✗ {e["path"]}: {e["message"]}').classes('text-sm text-red-700')
        for w in result['warnings']:
            ui.label(f'⚠ {w["path"]}: {w["message"]}').classes('text-sm text-amber-700')
        if result['valid']:
            ui.label('✓ Especificación válida').classes('text-sm text-green-800')
    if not result['valid']:
        return
    if import_all:
        if not context.project_id:
            raise ValueError('Elige un proyecto activo para importar')
        imported = session.invoke('agents.specs.import', {'spec': spec}, project_id=context.project_id)
        context.refresh()
        ui.notify(f'Importado: {len(imported["cases"])} caso(s), {len(imported["suites"])} suite(s), '
                  f'{len(imported["environments"])} ambiente(s)', type='positive')
        return
    environments = spec.get('environments') or []
    wanted = spec['cases'][0].get('environment') or spec.get('default_environment') or \
        (environments[0]['name'] if environments else None)
    environment = next((e for e in environments if e['name'] == wanted), None)
    context.load(drafts.from_spec_case(spec['cases'][0], environment))
    ui.notify('Primer caso abierto en una pestaña nueva', type='positive')


def _render_agent(context: WorkbenchContext) -> None:
    base = f'http://127.0.0.1:{os.environ.get("LTW_PORT", "8080")}'
    ui.label('Protocolo para agentes').classes('font-medium')
    ui.label('Otro agente puede entregar casos en formato ltw.spec/1 y recibir los fallos como ltw.failure/1, con todo '
             'lo necesario para ir directo al código.').classes('text-xs text-gray-500')
    execution = context.run()
    with ui.expansion('Brief del último fallo', icon='bug_report', value=failing(execution)).classes('w-full border rounded'):
        if not failing(execution):
            ui.label('Cuando una petición con pruebas falle, aquí aparece el brief listo para pasárselo a un agente.') \
                .classes('text-xs text-gray-500')
        elif not (context.project_id or session.active_project_id()):
            ui.label('Elige el proyecto activo para ver el brief de este fallo.').classes('text-xs text-amber-700')
        else:
            brief = failure_of(context)
            ui.label(f'{brief["title"]} · {brief["diagnosis"]["category"]}').classes('text-sm font-medium')
            with ui.row().classes('gap-1'):
                ui.button('Copiar brief (Markdown)', icon='content_copy', on_click=lambda: (
                    ui.clipboard.write(brief['brief_markdown']), ui.notify('Brief copiado', type='positive'))) \
                    .props('dense size=sm no-caps')
                ui.button('Descargar failure.json', icon='download', on_click=lambda: ui.download(
                    json.dumps(brief, indent=2, ensure_ascii=False).encode('utf-8'), 'failure.ltw.json')) \
                    .props('flat dense size=sm no-caps')
            source_text(brief['brief_markdown'], '260px')
    with ui.expansion('Esta petición como especificación', icon='description').classes('w-full border rounded'):
        try:
            spec_text = json.dumps(session.invoke('agents.specs.from_request', {'request': drafts.request_of(context.draft())})
                                   ['spec'], indent=2, ensure_ascii=False)
        except ValueError as exc:
            spec_text = None
            ui.label(f'Completa la petición para exportarla: {exc}').classes('text-xs text-amber-700')
        if spec_text:
            with ui.row().classes('gap-1'):
                ui.button('Copiar', icon='content_copy', on_click=lambda: (
                    ui.clipboard.write(spec_text), ui.notify('Especificación copiada', type='positive'))) \
                    .props('dense size=sm no-caps')
                ui.button('Descargar', icon='download', on_click=lambda: ui.download(spec_text.encode('utf-8'), 'caso.ltw.json')) \
                    .props('flat dense size=sm no-caps')
            ui.code(spec_text, language='json').classes('w-full').style('max-height:260px;overflow:auto')
    with ui.expansion('Importar una especificación', icon='upload').classes('w-full border rounded'):
        pasted = ui.textarea('Pega aquí un ltw.spec/1').props('outlined dense autogrow input-class=font-mono').classes('w-full')
        out = ui.column().classes('w-full gap-0')
        with ui.row().classes('gap-1'):
            ui.button('Validar y cargar el primer caso', icon='input',
                      on_click=guard(lambda: import_spec(context, pasted.value, False, out))).props('dense size=sm no-caps')
            ui.button('Importar todo al proyecto', icon='playlist_add',
                      on_click=guard(lambda: import_spec(context, pasted.value, True, out))).props('outline dense size=sm no-caps')
        ui.label('Se importa en el proyecto activo.').classes('text-xs text-gray-500')
    with ui.expansion('API local y línea de comandos', icon='terminal').classes('w-full border rounded'):
        found = session.invoke('agents.token.get')
        token = found['token']
        ui.label('Token (cabecera Authorization: Bearer …)').classes('text-xs text-gray-500')
        with ui.row().classes('items-center gap-1 w-full no-wrap'):
            shown = ui.input(value=token, password=True, password_toggle_button=True).props('outlined dense readonly') \
                .classes('grow')
            ui.button(icon='content_copy', on_click=lambda: (ui.clipboard.write(shown.value),
                                                             ui.notify('Token copiado', type='positive'))) \
                .props('flat round dense size=sm')

            def rotate():
                shown.set_value(session.invoke('agents.token.rotate')['token'])
                ui.notify('Token regenerado: el anterior deja de valer', type='warning')
            if not found['fixed']:
                ui.button(icon='autorenew', on_click=lambda: confirm('El token actual dejará de funcionar. '
                                                                     '¿Regenerarlo?', rotate, 'Regenerar')) \
                    .props('flat round dense size=sm').tooltip('Regenerar')
        if found['fixed']:
            ui.label('Lo fija la variable LTW_AGENT_TOKEN de la instalación: para cambiarlo, cámbiala ahí.') \
                .classes('text-xs text-gray-500').mark('agent-token-fixed')
        ui.code(f'curl -s -X POST {base}/agent/v1/run \\\n  -H "Authorization: Bearer <token>" -H "Content-Type: '
                f'application/json" \\\n  --data @spec.json\n\npython run.py --run spec.json --report report.json '
                f'--md fallos.md', language='bash').classes('w-full')
        ui.label('Detalle del formato en AGENTS.md. Esquema: GET /agent/v1/schema').classes('text-xs text-gray-500')


# --------------------------------------------------------------------------- the AI model on the tab's request

def _render_ai(context: WorkbenchContext) -> None:
    """Optional model assistant: explain the last failure, generate cases. Off until a connection works; nothing
    it answers is saved unless a person imports it."""
    state = {'answer': None, 'generated': None, 'busy': False}
    out = {}

    def ref():
        execution = context.run()
        return {'record_id': execution['id']} if context.counted() else {'unsaved': execution}

    @ui.refreshable
    def view():
        model = session.invoke('governance.models.status')
        failing_now = failing(context.run())
        with ui.row().classes('items-center gap-2 mt-2'):
            ui.icon('psychology', color='primary' if model['ready'] else 'grey')
            ui.label('Asistente con modelo de lenguaje').classes('font-medium')
            ui.badge(model['summary'], color='positive' if model['ready'] and model['local']
                     else ('warning' if model['ready'] else 'grey')).props('outline')
        registered = session.invoke('governance.models.list')['models']
        if registered:
            def pick(event):
                try:
                    session.invoke('governance.models.activate', {'model_id': event.value})
                except ValueError as exc:
                    ui.notify(str(exc), type='negative', multi_line=True)
                view.refresh()
            ui.select({m['id']: m['name'] for m in registered}, value=next((m['id'] for m in registered if m['active']), None),
                      label='Modelo activo').props('outlined dense').classes('w-full').on_value_change(pick)
        if not model['ready']:
            ui.label(model['problem'] + ' Sin un modelo que conteste, el asistente no hace nada.') \
                .classes('text-xs text-amber-700')
            ui.button('Ir a Modelos de IA', icon='smart_toy', on_click=lambda: ui.navigate.to('/models', new_tab=True)) \
                .props('outline dense size=sm no-caps')
            return
        with ui.expansion('Explicar el último fallo', icon='bug_report', value=failing_now).classes('w-full border rounded'):
            if not failing_now:
                ui.label('Cuando una petición con pruebas falle, aquí podrás pedirle una explicación al modelo.') \
                    .classes('text-xs text-gray-500')
            elif not (context.project_id or session.active_project_id()):
                ui.label('Elige el proyecto activo para pedir la explicación de este fallo.').classes('text-xs text-amber-700')
            else:
                preview = session.invoke('execution.failure.explain', {**ref(), 'send': False},
                                         project_id=context.project_id or session.active_project_id())
                with ui.expansion('Ver exactamente lo que se enviará', icon='visibility') \
                        .classes('w-full border rounded').props('dense'):
                    source_text(preview['user'], '200px')
                ui.button('Explicar con el modelo', icon='auto_awesome', on_click=guard(explain)) \
                    .props('dense size=sm no-caps').set_enabled(not state['busy'])
                if state['answer']:
                    ui.markdown(state['answer']).classes('w-full text-sm')
                    ui.label('Sugerencia del modelo: contrástala con la evidencia antes de actuar.') \
                        .classes('text-xs text-gray-500')
        with ui.expansion('Generar casos con el modelo', icon='playlist_add_check', value=state['generated'] is not None) \
                .classes('w-full border rounded'):
            description = ui.textarea('Qué quieres probar').props('outlined dense autogrow').classes('w-full')
            components = session.invoke('test_items.items.list', {'kind': 'COMPONENT'},
                                        project_id=context.project_id)['items'] if context.project_id else []
            component = ui.select({None: '(sin contrato)', **{c['id']: c['name'] for c in components}}, value=None,
                                  label='Contrato OpenAPI como contexto').props('outlined dense').classes('w-full')
            ui.button('Generar especificación', icon='auto_awesome',
                      on_click=guard(lambda: generate(description.value, component.value))) \
                .props('dense size=sm no-caps').set_enabled(not state['busy'])
            result = state['generated']
            if result:
                for e in result['errors']:
                    ui.label(f'✗ {e["path"]}: {e["message"]}').classes('text-sm text-red-700')
                if result['valid']:
                    ui.label(f'✓ Especificación válida (intentos: {result["attempts"]}). Revísala: no se guarda nada '
                             'hasta que la importes.').classes('text-sm text-green-800')
                    text = json.dumps(result['spec'], indent=2, ensure_ascii=False)
                    out['col'] = ui.column().classes('w-full gap-0')
                    with ui.row().classes('gap-1'):
                        ui.button('Cargar el primer caso', icon='input',
                                  on_click=guard(lambda: import_spec(context, text, False, out['col']))) \
                            .props('dense size=sm no-caps')
                        ui.button('Importar todo al proyecto', icon='playlist_add',
                                  on_click=guard(lambda: import_spec(context, text, True, out['col']))) \
                            .props('outline dense size=sm no-caps')
                    ui.code(text, language='json').classes('w-full').style('max-height:260px;overflow:auto')
                else:
                    ui.label('El modelo no logró una especificación válida; esto es lo que devolvió:') \
                        .classes('text-xs text-gray-500')
                    ui.code(result['raw'][:3000], language='json').classes('w-full').style('max-height:200px;overflow:auto')

    async def explain():
        state['busy'] = True
        ui.notify('Consultando al modelo…')
        try:
            asked = await run.io_bound(session.in_background(
                'execution.failure.explain', {**ref(), 'send': True},
                project_id=context.project_id or session.active_project_id()))
            state['answer'] = asked['answer']
        except ValueError as exc:
            state['answer'] = None
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state['busy'] = False
            view.refresh()

    async def generate(text, component_id):
        if not context.project_id:
            raise ValueError('Elige un proyecto activo para generar casos')
        state['busy'] = True
        ui.notify('Generando con el modelo… los modelos locales pueden tardar')
        try:
            state['generated'] = await run.io_bound(session.in_background(
                'agents.specs.generate', {'description': text or '', 'component_id': component_id},
                project_id=context.project_id))
        except ValueError as exc:
            state['generated'] = None
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state['busy'] = False
            view.refresh()
    view()


EXTENSIONS = [
    Extension('capture', 'Capturas', 'photo_camera', _render_capture, placement='toolbar', kinds=('api', 'ui')),
    Extension('defect', 'Reportar defecto', 'bug_report', _render_report_defect, placement='toolbar',
              kinds=('api', 'ui')),
    Extension('batch', 'Lote', 'table_rows', _render_batch, kinds=('api',)),
    Extension('agent', 'Agente', 'smart_toy', _render_agent, kinds=('api',)),
    Extension('ai', 'Asistente IA', 'psychology', _render_ai, kinds=('api',)),
]
