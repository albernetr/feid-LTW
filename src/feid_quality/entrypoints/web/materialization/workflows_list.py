"""Moved from the v1 `app/pages/suites.py` as it was (no redesign). Every name it takes from the v1 goes through the
host (`workflows_list_host.py`), whose Protocol is the exact inventory of what still lives there.
"""
import asyncio
import json
from nicegui import ui, run
from feid_quality.entrypoints.web.design_system.components import confirm, dict_editor as kv_editor, empty_state, guard

from .workflows_list_host import host


async def run_suite(suite):
    token = host().new_cancel_token()
    progress = []
    with ui.dialog().props('persistent') as dialog, ui.card().classes('w-96'):
        ui.label(f'Ejecutando «{suite["name"]}»').classes('text-lg font-semibold')
        ui.linear_progress(show_value=False).props('indeterminate')
        status = ui.label('Iniciando…').classes('text-gray-600 text-sm')

        def cancel():
            token.set()
            status.set_text('Cancelando tras el caso en curso…')
        ui.button('Cancelar ejecución', icon='stop', on_click=cancel).props('outline color=negative')
    dialog.open()
    timer = ui.timer(0.5, lambda: status.set_text(f'{len(progress)} de {len(suite["case_ids"])} casos terminados'))
    try:
        result = await run.io_bound(host().execute_suite, suite, token, progress.append, executed_by=host().current_user_id())
    finally:
        timer.cancel()
        dialog.close()
    host().show_run(result)
    return result


def _ask_count(title, hint, run_label):
    """Diálogo chico: pide una cantidad N y devuelve una promesa que resuelve con ese N (o None si cancelan)."""
    result = asyncio.get_running_loop().create_future()
    with ui.dialog() as dialog, ui.card().classes('w-80'):
        ui.label(title).classes('text-lg font-semibold')
        if hint:
            ui.label(hint).classes('text-sm text-gray-500')
        count = ui.number('Cantidad', value=10, min=1, max=500, precision=0).props('outlined dense autofocus').classes('w-full')
        with ui.row().classes('w-full justify-end gap-2'):
            def cancel():
                dialog.close()
                if not result.done():
                    result.set_result(None)
            def confirm_count():
                dialog.close()
                if not result.done():
                    result.set_result(int(count.value or 0))
            ui.button('Cancelar', on_click=cancel).props('flat')
            ui.button(run_label, icon='play_arrow', on_click=confirm_count).props('color=primary')
    dialog.open()
    return result


def _show_batch_result(summary, label):
    """`label(index, run_doc)` arma el texto de cada fila. Mismo diálogo de resumen para «ejecutar N veces» y
    para «ejecutar todos/seleccionados» — ambos devuelven el mismo `{total, completed, passed, failed, runs}`."""
    with ui.dialog() as result_dialog, ui.card().classes('w-[520px] max-w-full'):
        ok = summary['passed'] == summary['completed'] and summary['completed'] == summary['total']
        ui.label(f'{summary["passed"]} de {summary["completed"]} pasaron' + (f' (se canceló tras {summary["completed"]} de {summary["total"]})' if summary['completed'] < summary['total'] else '')) \
            .classes('text-lg font-semibold ' + ('text-positive' if ok else 'text-negative'))
        with ui.column().classes('w-full gap-1').style('max-height:300px;overflow:auto'):
            for index, run_doc in enumerate(summary['runs'], 1):
                with ui.row().classes('items-center gap-2'):
                    host().status_badge(run_doc['status'])
                    ui.label(label(index, run_doc)).classes('text-sm')
                    ui.button('Ver', on_click=lambda _, r=run_doc: host().show_run(r)).props('flat dense size=sm')
        ui.button('Cerrar', on_click=result_dialog.close).props('color=primary')
    result_dialog.open()


async def run_many_suites(ids, title):
    if not ids:
        raise ValueError('No hay flujos para ejecutar')
    token = host().new_cancel_token()
    progress = {'done': 0, 'passed': 0}
    with ui.dialog().props('persistent') as dialog, ui.card().classes('w-96'):
        ui.label(title).classes('text-lg font-semibold')
        ui.linear_progress(show_value=False).props('indeterminate')
        status = ui.label('Iniciando…').classes('text-gray-600 text-sm')

        def cancel():
            token.set()
            status.set_text('Cancelando tras el flujo en curso…')
        ui.button('Cancelar', icon='stop', on_click=cancel).props('outline color=negative')
    dialog.open()

    def on_run(index, result):
        progress['done'] = index
        if result['status'] == 'passed':
            progress['passed'] += 1
    timer = ui.timer(0.5, lambda: status.set_text(f'{progress["done"]} de {len(ids)} flujo(s) terminados · {progress["passed"]} pasaron'))
    try:
        summary = await run.io_bound(host().execute_suites, ids, token, on_run, executed_by=host().current_user_id())
    finally:
        timer.cancel()
        dialog.close()
    _show_batch_result(summary, lambda index, r: r.get('suite_name') or f'#{index}')


def _ask_steps(suite):
    """Diálogo: elegí qué pasos correr (todos marcados por defecto — dejarlos todos reproduce una corrida normal).
    Los que queden destildados no se ejecutan, pero su última respuesta registrada sigue disponible para encadenar
    los pasos que sí corren (retest parcial). Devuelve el set de alias elegidos, o None si cancelan."""
    result = asyncio.get_running_loop().create_future()
    steps = host().suite_steps(suite)
    checks = {}
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label(f'Pasos a correr de «{suite["name"]}»').classes('text-lg font-semibold')
        ui.label('Destildá los que no querés repetir.').classes('text-xs text-gray-500')
        for step in steps:
            checks[step['alias']] = ui.checkbox(step['alias'], value=True)

        def cancel():
            dialog.close()
            if not result.done():
                result.set_result(None)

        def confirm_pick():
            dialog.close()
            if not result.done():
                result.set_result({alias for alias, cb in checks.items() if cb.value})
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=cancel).props('flat')
            ui.button('Ejecutar', icon='play_arrow', on_click=confirm_pick).props('color=primary')
    dialog.open()
    return result


async def run_suite_partial(suite):
    only = await _ask_steps(suite)
    if only is None:
        return
    if not only:
        raise ValueError('Elegí al menos un paso')
    token = host().new_cancel_token()
    progress = []
    with ui.dialog().props('persistent') as dialog, ui.card().classes('w-96'):
        ui.label(f'Ejecutando «{suite["name"]}» ({len(only)} paso(s) seleccionados)').classes('text-lg font-semibold')
        ui.linear_progress(show_value=False).props('indeterminate')
        status = ui.label('Iniciando…').classes('text-gray-600 text-sm')

        def cancel():
            token.set()
            status.set_text('Cancelando tras el caso en curso…')
        ui.button('Cancelar ejecución', icon='stop', on_click=cancel).props('outline color=negative')
    dialog.open()
    timer = ui.timer(0.5, lambda: status.set_text(f'{len(progress)} de {len(host().suite_steps(suite))} paso(s) terminados'))
    try:
        result = await run.io_bound(host().execute_suite, suite, token, progress.append, only, executed_by=host().current_user_id())
    finally:
        timer.cancel()
        dialog.close()
    host().show_run(result)
    return result


async def run_suite_many(suite):
    count = await _ask_count(f'Ejecutar «{suite["name"]}» varias veces', 'Cada corrida vuelve a sortear sus Sorteos y sus {{random:…}} de forma independiente. Queda registrada en el Historial, no se guarda nada nuevo.', 'Ejecutar')
    if not count:
        return
    token = host().new_cancel_token()
    progress = {'done': 0, 'passed': 0}
    with ui.dialog().props('persistent') as dialog, ui.card().classes('w-96'):
        ui.label(f'Ejecutando «{suite["name"]}» × {count}').classes('text-lg font-semibold')
        ui.linear_progress(show_value=False).props('indeterminate')
        status = ui.label('Iniciando…').classes('text-gray-600 text-sm')

        def cancel():
            token.set()
            status.set_text('Cancelando tras la corrida en curso…')
        ui.button('Cancelar', icon='stop', on_click=cancel).props('outline color=negative')
    dialog.open()

    def on_run(index, result):
        progress['done'] = index
        if result['status'] == 'passed':
            progress['passed'] += 1
    timer = ui.timer(0.5, lambda: status.set_text(f'{progress["done"]} de {count} corridas · {progress["passed"]} pasaron'))
    try:
        summary = await run.io_bound(host().execute_suite_many, suite, count, token, on_run, executed_by=host().current_user_id())
    finally:
        timer.cancel()
        dialog.close()
    _show_batch_result(summary, lambda index, r: f'Corrida {index}')


async def generate_suite_variants(suite):
    count = await _ask_count(f'Generar copias de «{suite["name"]}»', 'Crea N flujos nuevos, cada uno con sus Sorteos ya resueltos a valores fijos — quedan como flujos propios, editables y re-ejecutables.', 'Generar')
    if not count:
        return
    created = await run.io_bound(host().materialize_suite_variants, suite, count)
    ui.notify(f'{len(created)} flujo(s) generado(s)', type='positive')
    ui.navigate.reload()


def feature_name(suite):
    feature = host().get('features', suite.get('feature_id')) if suite.get('feature_id') else None
    return feature['name'] if feature else None


def flow_summary(suite):
    """'Identidad → Pedidos' when the suite crosses environments (modules)."""
    names = []
    default = host().get('environments', suite.get('environment_id'))
    for step in host().suite_steps(suite):
        env = host().get('environments', step['environment_id']) if step.get('environment_id') else default
        name = env['name'] if env else 'ambiente eliminado'
        if not names or names[-1] != name:
            names.append(name)
    enriched = sum(1 for s in suite.get('steps') or [] if s.get('enrich'))
    return ' → '.join(names), enriched


def suites_list():
    with host().frame('Flujos', '/suites'):
        if not host().require_project():
            return
        pid = host().get_active_project_id()
        with ui.row().classes('items-center gap-2'):
            ui.button('Nuevo flujo', icon='add', on_click=lambda: ui.navigate.to('/suites/edit')).props('color=primary')
            items = host().list_project_items('suites', pid)
            selected = {}

            async def run_all():
                await run_many_suites([s['id'] for s in items], f'Ejecutando los {len(items)} flujo(s)')

            async def run_selected():
                ids = [sid for sid, picked in selected.items() if picked]
                if not ids:
                    raise ValueError('Marca al menos un flujo')
                await run_many_suites(ids, f'Ejecutando {len(ids)} flujo(s) seleccionados')

            def remove_selected():
                ids = [sid for sid, picked in selected.items() if picked]
                if not ids:
                    raise ValueError('Marca al menos un flujo')
                blocked = [s for s in items if s['id'] in ids and [x for x in host().list_items('schedules') if x.get('suite_id') == s['id']]]
                if blocked:
                    raise ValueError('No se puede eliminar: ' + ', '.join(f'«{s["name"]}»' for s in blocked) + ' tiene(n) programación(es)')
                def do_delete():
                    for sid in ids:
                        host().delete('suites', sid)
                    ui.navigate.reload()
                confirm(f'¿Eliminar {len(ids)} flujo(s) seleccionados?', do_delete)
            if items:
                ui.button('Ejecutar todos los Flujos', icon='playlist_play', on_click=guard(run_all)).props('outline color=positive no-caps')
                ui.button('Ejecutar seleccionados', icon='play_arrow', on_click=guard(run_selected)).props('outline color=positive no-caps')
                ui.button('Eliminar seleccionados', icon='delete', on_click=guard(remove_selected)).props('outline color=negative no-caps')
        if not items:
            empty_state('No hay flujos. Agrupa casos en el orden en que deben ejecutarse; cada paso puede apuntar a otro ambiente/componente.')
        for suite in items:
            route, enriched = flow_summary(suite)
            with ui.card().classes('w-full'):
                with ui.row().classes('items-center gap-3 w-full no-wrap'):
                    ui.checkbox(value=False, on_change=lambda e, sid=suite['id']: selected.__setitem__(sid, e.value)) \
                        .props('dense').tooltip('Marcar para «Ejecutar seleccionados»')
                    with ui.column().classes('gap-0 grow'):
                        with ui.row().classes('items-center gap-2'):
                            ui.label(suite['name']).classes('font-semibold')
                            last = host().last_run_for_suite(suite['id'])
                            if last:
                                host().status_badge(last['status'])
                            fname = feature_name(suite)
                            if fname:
                                ui.badge(fname, color='pink')
                        policy = 'se detiene al primer fallo' if suite.get('on_failure') == 'stop' else 'continúa tras fallos'
                        ui.label(f'{len(suite["case_ids"])} casos · {route} · {policy} · {suite.get("retries", 0)} reintento(s)'
                                 + (f' · {enriched} paso(s) enriquecido(s)' if enriched else '')
                                 + (f' · creado por {host().user_display_name(suite["created_by"])}' if suite.get('created_by') else '')).classes('text-sm text-gray-500')
                    ui.button(icon='play_arrow', on_click=guard(lambda s=suite: run_suite(s))).props('flat round color=positive').tooltip('Ejecutar')
                    ui.button(icon='checklist', on_click=guard(lambda s=suite: run_suite_partial(s))).props('flat round color=positive').tooltip('Ejecutar solo algunos pasos (retest parcial)')
                    ui.button(icon='repeat', on_click=guard(lambda s=suite: run_suite_many(s))).props('flat round color=positive').tooltip('Ejecutar N veces (datos aleatorios distintos en cada una)')
                    ui.button(icon='dynamic_feed', on_click=guard(lambda s=suite: generate_suite_variants(s))).props('flat round').tooltip('Generar N copias con sus Sorteos ya resueltos')
                    ui.button(icon='edit', on_click=lambda _, i=suite['id']: ui.navigate.to(f'/suites/edit?id={i}')).props('flat round').tooltip('Editar')

                    def duplicate(s=suite):
                        copy_item = {k: v for k, v in s.items() if k not in ('id', 'updated_at')}
                        copy_item['name'] = s['name'] + ' (copia)'
                        host().save('suites', copy_item)
                        ui.navigate.reload()
                    ui.button(icon='content_copy', on_click=guard(duplicate)).props('flat round').tooltip('Duplicar')

                    def remove(s=suite):
                        used = [x for x in host().list_items('schedules') if x.get('suite_id') == s['id']]
                        if used:
                            raise ValueError(f'No se puede eliminar: tiene {len(used)} programación(es)')
                        host().delete('suites', s['id'])
                        ui.navigate.reload()
                    ui.button(icon='delete', on_click=lambda _, s=suite, r=remove: confirm(f'¿Eliminar el flujo «{s["name"]}»?', r)).props('flat round color=negative')


TARGET_HINT = {'body': 'Ruta JSON ($.cliente.id)', 'headers': 'Nombre del header', 'query': 'Nombre del parámetro'}


def enrichment_dialog(steps, index, on_close):
    """Technical users add or modify fields of THIS step's request using data from earlier steps."""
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
                        ui.select(host().ENRICH_ACTIONS, value=op['action'], on_change=lambda e, o=op: (o.__setitem__('action', e.value), rows.refresh())).props('outlined dense').classes('w-48')
                        ui.select(host().ENRICH_TARGETS, value=op['target'], on_change=lambda e, o=op: (o.__setitem__('target', e.value), rows.refresh())).props('outlined dense').classes('w-32')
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
                            ui.select(host().SOURCE_TYPES, value=source.get('type', 'literal'), on_change=change_type).props('outlined dense').classes('w-64')
                            kind = source.get('type', 'literal')
                            if kind == 'literal':
                                ui.input('Valor (número, true/false, JSON o texto)', value=host().show_value(source.get('value', ''))).props('outlined dense').classes('grow') \
                                    .on_value_change(lambda e, s=source: s.__setitem__('value', host().parse_value(e.value)))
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
            problems = host().validate_enrichment(ops, previous)
            with output:
                if problems:
                    for problem in problems:
                        ui.label(problem).classes('text-red-700 text-sm')
                    return
                result = host().preview_step(steps, index)
                ui.label(f'{result["method"]} {result["request"]["path"]}').classes('font-mono')
                if result['request']['headers']:
                    ui.code(json.dumps(result['request']['headers'], indent=2, ensure_ascii=False), language='json').classes('w-full')
                if result['request']['query']:
                    ui.code(json.dumps(result['request']['query'], indent=2, ensure_ascii=False), language='json').classes('w-full')
                ui.code(json.dumps(result['request']['body'], indent=2, ensure_ascii=False) if result['request']['body'] is not None else '(sin body)', language='json').classes('w-full')
                for line in result['applied']:
                    ui.label('✓ ' + line).classes('text-sm text-green-800')
                for line in result['problems']:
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


# The flow editor is a tab of the workbench since E6.2b-2e (app/pages/workbench_host.py redirects
# /suites/edit there); enrichment_dialog above is what that tab uses for the rules of a step.
