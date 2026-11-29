"""Moved from the v1 `app/pages/suites.py` as it was (no redesign). Every name it takes from the v1 goes through the
host (`workflows_list_host.py`), whose Protocol is the exact inventory of what still lives there.
"""
import asyncio
from nicegui import ui, run
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard
from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.shared import execution_detail, run_follow

from .workflows_list_host import host


async def run_suite(suite):
    run = await run_follow.run_and_follow('WORKFLOW', suite['id'], suite['name'], project_id=suite['project_id'])
    execution_detail.show(suite['project_id'], run['id'])
    return run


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


async def run_many_suites(ids, title):
    if not ids:
        raise ValueError('No hay flujos para ejecutar')
    project_id = session.active_project_id()
    names = {s['id']: s['name'] for s in host().list_project_items('suites', project_id)}
    summary = await run_follow.run_batch([('WORKFLOW', i, names.get(i) or f'#{n}') for n, i in enumerate(ids, 1)],
                                         title, project_id=project_id)
    run_follow.show_batch(summary, project_id)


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
    run = await run_follow.run_and_follow('WORKFLOW', suite['id'], f'{suite["name"]} ({len(only)} paso(s) seleccionados)',
                                          project_id=suite['project_id'], only_aliases=sorted(only))
    execution_detail.show(suite['project_id'], run['id'])
    return run


async def run_suite_many(suite):
    count = await _ask_count(f'Ejecutar «{suite["name"]}» varias veces', 'Cada corrida vuelve a sortear sus Sorteos y sus {{random:…}} de forma independiente. Queda registrada en el Historial, no se guarda nada nuevo.', 'Ejecutar')
    if not count:
        return
    summary = await run_follow.run_batch([('WORKFLOW', suite['id'], f'Corrida {n}') for n in range(1, count + 1)],
                                         f'Ejecutando «{suite["name"]}» × {count}', project_id=suite['project_id'])
    run_follow.show_batch(summary, suite['project_id'])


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
