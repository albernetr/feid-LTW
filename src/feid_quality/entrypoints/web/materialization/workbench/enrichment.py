"""The rules that feed a step of a flow with data from earlier steps' responses (moved from the list of flows: the
flow editor is a tab of the workbench). The preview uses the latest recorded answer of each earlier step and sends
nothing."""
import json

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard, parse_value, show_value

_VOCABULARY: dict = {}


def _vocabulary() -> dict:
    """{actions, targets, source_types} of an enrichment rule (fixed: asked once)."""
    if not _VOCABULARY:
        _VOCABULARY.update(session.invoke('materialization.workflows.enrichment_vocabulary'))
    return _VOCABULARY


TARGET_HINT = {'body': 'Ruta JSON ($.cliente.id)', 'headers': 'Nombre del header', 'query': 'Nombre del parámetro'}


def enrichment_dialog(project_id, steps, index, on_close):
    """Technical users add or modify fields of THIS step's request using data from earlier steps."""
    words = _vocabulary()
    step = steps[index]
    ops = step.setdefault('enrich', [])
    previous = [s['alias'] for s in steps[:index]]
    with ui.dialog() as dialog, ui.card().classes('w-[1000px] max-w-full'):
        ui.label(f'Enriquecer el request del paso «{step["alias"]}»').classes('text-lg font-semibold')
        ui.label('Agrega o modifica campos de lo que se enviará en este paso, con datos de la respuesta de pasos anteriores (incluso de otros componentes). '
                 'No cambia el caso: solo aplica dentro de este flujo.').classes('text-sm text-gray-600')

        @ui.refreshable
        def rows():
            if not ops:
                ui.label('Sin reglas: este paso se envía tal como lo define su caso.').classes('text-gray-500')
            for op in ops:
                with ui.card().classes('w-full').props('flat bordered'):
                    with ui.row().classes('w-full items-center gap-2 no-wrap'):
                        ui.select(words['actions'], value=op['action'], on_change=lambda e, o=op: (o.__setitem__('action', e.value), rows.refresh())).props('outlined dense').classes('w-48')
                        ui.select(words['targets'], value=op['target'], on_change=lambda e, o=op: (o.__setitem__('target', e.value), rows.refresh())).props('outlined dense').classes('w-32')
                        if op['target'] != 'path':
                            ui.input(TARGET_HINT[op['target']] + (' (opcional si combinas)' if op['action'] == 'merge' else ''), value=op.get('path', '')) \
                                .props('outlined dense').classes('grow').on_value_change(lambda e, o=op: o.__setitem__('path', e.value))
                        else:
                            ui.label('Reemplaza la ruta de la petición').classes('grow text-sm text-gray-500')
                        ui.button(icon='delete', on_click=lambda _, o=op: (ops.remove(o), rows.refresh())).props('flat round dense color=negative').tooltip('Quitar regla')
                    if op['action'] != 'remove':
                        source = op.setdefault('source', {'type': 'literal', 'value': ''})

                        def change_type(e, s=source):
                            keep = {'type': e.value}
                            if e.value == 'literal':
                                keep['value'] = ''
                            s.clear(); s.update(keep)
                            rows.refresh()
                        with ui.row().classes('w-full items-center gap-2 no-wrap'):
                            ui.label('←').classes('text-gray-500')
                            ui.select(words['source_types'], value=source.get('type', 'literal'), on_change=change_type).props('outlined dense').classes('w-64')
                            kind = source.get('type', 'literal')
                            if kind == 'literal':
                                ui.input('Valor (número, true/false, JSON o texto)', value=show_value(source.get('value', ''))).props('outlined dense').classes('grow') \
                                    .on_value_change(lambda e, s=source: s.__setitem__('value', parse_value(e.value)))
                            elif kind == 'step':
                                if previous:
                                    ui.select(previous, value=source.get('step'), label='Paso').props('outlined dense').classes('w-48') \
                                        .on_value_change(lambda e, s=source: s.__setitem__('step', e.value))
                                    ui.input('Ruta en su respuesta (vacío = toda)', value=source.get('path', ''), placeholder='$.data.id').props('outlined dense').classes('grow') \
                                        .on_value_change(lambda e, s=source: s.__setitem__('path', e.value))
                                else:
                                    ui.label('No hay pasos anteriores a este.').classes('text-amber-700')
                            elif kind == 'var':
                                ui.input('Nombre de la variable', value=source.get('name', '')).props('outlined dense').classes('grow') \
                                    .on_value_change(lambda e, s=source: s.__setitem__('name', e.value))
                            else:
                                ui.input('Texto (usa {{@paso:$.ruta}} y {{variable}})', value=source.get('value', ''), placeholder='Bearer {{@login:$.token}}') \
                                    .props('outlined dense').classes('grow').on_value_change(lambda e, s=source: s.__setitem__('value', e.value))
        rows()
        ui.button('Agregar regla', icon='add', on_click=lambda: (ops.append({'action': 'set', 'target': 'body', 'path': '$.', 'source': {'type': 'literal', 'value': ''}}), rows.refresh())).props('outline color=primary')

        ui.separator()
        ui.label('Vista previa de lo que se enviará').classes('font-semibold')
        ui.label('Usa la última respuesta registrada de cada paso anterior (si aún no hay, ejecuta el flujo una vez). No envía nada.').classes('text-sm text-gray-500')
        output = ui.column().classes('w-full gap-1')

        def preview():
            output.clear()
            result = session.invoke('materialization.workflows.preview_step', {
                'steps': [{'implementation_id': s['implementation_id'], 'alias': s['alias'], 'enrich': s.get('enrich') or []}
                          for s in steps], 'index': index}, project_id=project_id)
            with output:
                if result['problems']:
                    for problem in result['problems']:
                        ui.label(problem).classes('text-red-700 text-sm')
                    return
                request = result['request']
                ui.label(f'{result["method"]} {request["path"]}').classes('font-mono')
                if request['headers']:
                    ui.code(json.dumps(request['headers'], indent=2, ensure_ascii=False), language='json').classes('w-full')
                if request['query']:
                    ui.code(json.dumps(request['query'], indent=2, ensure_ascii=False), language='json').classes('w-full')
                ui.code(json.dumps(request['body'], indent=2, ensure_ascii=False) if request['body'] is not None else '(sin body)', language='json').classes('w-full')
                for line in result['applied']:
                    ui.label('✓ ' + line).classes('text-sm text-green-800')
                for line in result['failed']:
                    ui.label('✗ ' + line).classes('text-sm text-red-700')
                if result['without_history']:
                    ui.label('Sin datos registrados de: ' + ', '.join(result['without_history']) + '. Ejecuta el flujo una vez para ver valores reales.').classes('text-sm text-amber-700')
        with ui.row().classes('w-full justify-between'):
            ui.button('Vista previa', icon='visibility', on_click=guard(preview)).props('outline')

            def close():
                dialog.close()
                on_close()
            ui.button('Listo', icon='check', on_click=close).props('color=primary')
    dialog.open()
