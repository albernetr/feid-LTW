"""Moved from the v1 `app/pages/suite_groups.py` as it was (no redesign). Every name it takes from the v1 goes through the
host (`suites_list_host.py`), whose Protocol is the exact inventory of what still lives there.

Suites: un grupo que junta varios Flujos (/suites) y/o Casos sueltos para correrlos todos de una vez y sacar un
solo reporte combinado — a diferencia de un Flujo, que es UNA secuencia ordenada de pasos encadenados entre sí
(Sorteos, variables compartidas, enriquecimiento). Una Suite no encadena nada entre sus miembros: cada uno corre
con lo suyo propio; lo único que comparten es el ambiente (para los Casos sueltos) y quedar en un solo reporte.
"""
from nicegui import ui, run
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard

from .suites_list_host import host


async def run_group(group):
    token = host().new_cancel_token()
    progress = []
    with ui.dialog().props('persistent') as dialog, ui.card().classes('w-96'):
        ui.label(f'Ejecutando «{group["name"]}»').classes('text-lg font-semibold')
        ui.linear_progress(show_value=False).props('indeterminate')
        status = ui.label('Iniciando…').classes('text-gray-600 text-sm')

        def cancel():
            token.set()
            status.set_text('Cancelando tras el miembro en curso…')
        ui.button('Cancelar ejecución', icon='stop', on_click=cancel).props('outline color=negative')
    dialog.open()
    timer = ui.timer(0.5, lambda: status.set_text(f'{len(progress)} de {len(group["members"])} miembros terminados'))
    try:
        result = await run.io_bound(host().execute_suite_group, group, token, progress.append, executed_by=host().current_user_id())
    finally:
        timer.cancel()
        dialog.close()
    host().show_run(result)
    return result


def _show_batch_result(summary, label):
    """Mismo diálogo de resumen que usa /suites para «ejecutar todas/seleccionadas»."""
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


async def run_many_groups(ids, title):
    if not ids:
        raise ValueError('No hay suites para ejecutar')
    token = host().new_cancel_token()
    progress = {'done': 0, 'passed': 0}
    with ui.dialog().props('persistent') as dialog, ui.card().classes('w-96'):
        ui.label(title).classes('text-lg font-semibold')
        ui.linear_progress(show_value=False).props('indeterminate')
        status = ui.label('Iniciando…').classes('text-gray-600 text-sm')

        def cancel():
            token.set()
            status.set_text('Cancelando tras la suite en curso…')
        ui.button('Cancelar', icon='stop', on_click=cancel).props('outline color=negative')
    dialog.open()

    def on_run(index, result):
        progress['done'] = index
        if result['status'] == 'passed':
            progress['passed'] += 1
    timer = ui.timer(0.5, lambda: status.set_text(f'{progress["done"]} de {len(ids)} suite(s) terminadas · {progress["passed"]} pasaron'))
    try:
        summary = await run.io_bound(host().execute_suite_groups, ids, token, on_run, executed_by=host().current_user_id())
    finally:
        timer.cancel()
        dialog.close()
    _show_batch_result(summary, lambda index, r: r.get('group_name') or f'#{index}')


def suite_groups_list():
    with host().frame('Suites', '/suite-groups'):
        if not host().require_project():
            return
        pid = host().get_active_project_id()
        with ui.row().classes('items-center gap-2'):
            ui.button('Nueva suite', icon='add', on_click=lambda: ui.navigate.to('/suite-groups/edit')).props('color=primary')
            items = host().list_project_items('suite_groups', pid)
            selected = {}

            async def run_all():
                await run_many_groups([g['id'] for g in items], f'Ejecutando las {len(items)} suite(s)')

            async def run_selected():
                ids = [gid for gid, picked in selected.items() if picked]
                if not ids:
                    raise ValueError('Marca al menos una suite')
                await run_many_groups(ids, f'Ejecutando {len(ids)} suite(s) seleccionadas')

            def remove_selected():
                ids = [gid for gid, picked in selected.items() if picked]
                if not ids:
                    raise ValueError('Marca al menos una suite')
                def do_delete():
                    for gid in ids:
                        host().delete('suite_groups', gid)
                    ui.navigate.reload()
                confirm(f'¿Eliminar {len(ids)} suite(s) seleccionadas?', do_delete)
            if items:
                ui.button('Ejecutar todas las Suites', icon='playlist_play', on_click=guard(run_all)).props('outline color=positive no-caps')
                ui.button('Ejecutar seleccionadas', icon='play_arrow', on_click=guard(run_selected)).props('outline color=positive no-caps')
                ui.button('Eliminar seleccionadas', icon='delete', on_click=guard(remove_selected)).props('outline color=negative no-caps')
        if not items:
            empty_state('No hay suites. Una suite junta varios Flujos y/o Casos sueltos para correrlos todos de una vez.')
        for group in items:
            with ui.card().classes('w-full'):
                with ui.row().classes('items-center gap-3 w-full no-wrap'):
                    ui.checkbox(value=False, on_change=lambda e, gid=group['id']: selected.__setitem__(gid, e.value)) \
                        .props('dense').tooltip('Marcar para «Ejecutar seleccionadas»')
                    with ui.column().classes('gap-0 grow'):
                        with ui.row().classes('items-center gap-2'):
                            ui.label(group['name']).classes('font-semibold')
                            last = host().last_run_for_suite_group(group['id'])
                            if last:
                                host().status_badge(last['status'])
                        policy = 'se detiene al primer fallo' if group.get('on_failure') == 'stop' else 'continúa tras fallos'
                        flows = sum(1 for m in group['members'] if m['type'] == 'flow')
                        cases = sum(1 for m in group['members'] if m['type'] == 'case')
                        ui.label(f'{flows} flujo(s) · {cases} caso(s) suelto(s) · {policy}'
                                 + (f' · creado por {host().user_display_name(group["created_by"])}' if group.get('created_by') else '')).classes('text-sm text-gray-500')
                    ui.button(icon='play_arrow', on_click=guard(lambda g=group: run_group(g))).props('flat round color=positive').tooltip('Ejecutar')
                    with ui.button(icon='assessment').props('flat round').tooltip('Reporte'):
                        with ui.menu():
                            with ui.column().classes('p-2 gap-1'):
                                gid = group['id']
                                ui.button('Vista previa', icon='open_in_new',
                                         on_click=guard(lambda i=gid: host().view_health_report_in_tab('suite_group', host().build_suite_group_report_data(i)))) \
                                    .props('flat dense no-caps')
                                for label, fmt in (('HTML', 'html'), ('PDF', 'pdf'), ('Word', 'docx'), ('Markdown', 'md')):
                                    ui.button(label, icon='download',
                                             on_click=guard(lambda i=gid, f=fmt: host().download_health_report('suite_group', host().build_suite_group_report_data(i), f))) \
                                        .props('flat dense no-caps')
                    ui.button(icon='edit', on_click=lambda _, i=group['id']: ui.navigate.to(f'/suite-groups/edit?id={i}')).props('flat round').tooltip('Editar')

                    def remove(g=group):
                        host().delete('suite_groups', g['id'])
                        ui.navigate.reload()
                    ui.button(icon='delete', on_click=lambda _, g=group, r=remove: confirm(f'¿Eliminar la suite «{g["name"]}»?', r)).props('flat round color=negative')


# The suite editor is a tab of the workbench since E6.2b-2e (app/pages/workbench_host.py redirects
# /suite-groups/edit there).
