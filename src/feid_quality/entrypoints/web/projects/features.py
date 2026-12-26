"""Funcionalidades (CR-12): the business capabilities of a project, whether the flows that validate each one pass, and
what develops it. It talks only to capabilities, through the web session."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard, local_time
from feid_quality.entrypoints.web.shared.execution_detail import status_badge
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

LIST_ROUTE, EDIT_ROUTE = '/features', '/features/edit'
FLOW_ROUTE, REQUIREMENT_ROUTE, SPECIFICATION_ROUTE = '/suites/edit', '/stories/edit', '/test-specs/edit'


def _delete(project_id: str, feature: dict, on_done) -> None:
    def remove():
        session.invoke('projects.features.delete', {'feature_id': feature['id']}, project_id=project_id)
        session.notify_next('Funcionalidad eliminada', type='positive')
        on_done()
    confirm(f'¿Eliminar la funcionalidad «{feature["name"]}»?', remove)


def features_list() -> None:
    with frame('Funcionalidades', LIST_ROUTE):
        project_id = require_project()
        if not project_id:
            return
        ui.label('Capacidades de negocio que puede cruzar varios componentes/módulos. Cada una se valida con uno o más '
                 'Flujos.').classes('text-sm text-gray-500')
        ui.button('Nueva funcionalidad', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary')

        features = session.invoke('projects.features.list', project_id=project_id)['features']
        if not features:
            empty_state('Este proyecto no tiene funcionalidades. Crea una (p. ej. «Checkout») y liga los Flujos que la validan.')
            return
        health = {h['feature_id']: h for h in session.invoke('projects.features.health', project_id=project_id)['features']}
        columns = [
            {'name': 'name', 'label': 'Nombre', 'field': 'name', 'align': 'left', 'sortable': True},
            {'name': 'external_ref', 'label': 'Referencia externa', 'field': 'external_ref', 'align': 'left'},
            {'name': 'health', 'label': 'Salud', 'field': 'health', 'align': 'center'},
            {'name': 'actions', 'label': '', 'field': 'id', 'align': 'right'},
        ]
        rows = []
        for feature in features:
            passing, total = health[feature['id']]['passing'], health[feature['id']]['total']
            rows.append({'id': feature['id'], 'name': feature['name'], 'external_ref': feature['external_ref'] or '—',
                         'health': f'{passing}/{total}' if total else 'sin flujos', 'has_data': total > 0,
                         'all_pass': total > 0 and passing == total})
        table = ui.table(columns=columns, rows=rows, row_key='id', pagination=15).classes('w-full').mark('features-table')
        table.props('flat bordered')
        table.add_slot('body-cell-health', r'''
            <q-td :props="props">
                <q-badge v-if="!props.row.has_data" color="grey-5">{{ props.value }}</q-badge>
                <q-badge v-else :color="props.row.all_pass ? 'positive' : 'negative'">{{ props.value }}</q-badge>
            </q-td>
        ''')
        table.add_slot('body-cell-actions', r'''
            <q-td :props="props" class="text-right" @click.stop>
                <q-btn flat dense round icon="chevron_right" color="grey-8" @click="$parent.$emit('viewFeature', props.row)">
                    <q-tooltip>Ver detalle</q-tooltip>
                </q-btn>
                <q-btn flat dense round icon="delete" color="negative" @click="$parent.$emit('deleteFeature', props.row)">
                    <q-tooltip>Eliminar</q-tooltip>
                </q-btn>
            </q-td>
        ''')
        table.on('rowClick', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args[1]["id"]}'))
        table.on('viewFeature', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args["id"]}'))
        table.on('deleteFeature', lambda e: _delete(project_id, e.args, ui.navigate.reload))
        ui.label('Haz clic en una fila para ver sus flujos y su salud; elimina directamente con el icono (solo si nada '
                 'la usa).').classes('text-sm text-gray-500')


def _flows_card(project_id: str, feature_id: str) -> None:
    health = session.invoke('projects.features.health', {'feature_id': feature_id}, project_id=project_id)['features'][0]
    with ui.card().classes('w-full'):
        with ui.row().classes('items-center gap-2'):
            ui.icon('playlist_play', color='primary')
            ui.label(f'Flujos que la validan ({health["total"]})').classes('font-semibold')
            if health['total']:
                ui.badge(f'{health["passing"]}/{health["total"]} pasan',
                         color='positive' if health['passing'] == health['total'] else 'negative')
        if not health['flows']:
            ui.label('Ninguno todavía. Liga un Flujo desde su propio editor.').classes('text-sm text-gray-400')
        for flow in health['flows']:
            with ui.row().classes('items-center gap-2 w-full cursor-pointer hover:bg-gray-50') \
                    .on('click', lambda _, flow_id=flow['id']: ui.navigate.to(f'{FLOW_ROUTE}?id={flow_id}')):
                if flow['last_run']:
                    status_badge(flow['last_run']['status'])
                    ui.label(local_time(flow['last_run']['started_at'])).classes('text-xs text-gray-400')
                else:
                    ui.badge('Sin ejecutar', color='grey-5')
                ui.label(flow['name']).classes('text-sm text-gray-700 grow truncate')


def _specified_card(project_id: str, feature_id: str) -> None:
    """The requirements and the test cases that name this feature: what keeps it from being deleted, too."""
    requirements = session.invoke('requirements.list', project_id=project_id)['requirements']
    specifications = session.invoke('test_design.specifications.list', project_id=project_id)['specifications']
    groups = (('Requisito', 'primary', REQUIREMENT_ROUTE, [r for r in requirements if r['feature_id'] == feature_id]),
              ('Caso de prueba', 'teal', SPECIFICATION_ROUTE, [s for s in specifications if s['feature_id'] == feature_id]))
    with ui.card().classes('w-full'):
        with ui.row().classes('items-center gap-2'):
            ui.icon('menu_book', color='primary')
            ui.label(f'Especificación ({sum(len(found) for *_, found in groups)})').classes('font-semibold')
        if not any(found for *_, found in groups):
            ui.label('Ningún requisito ni caso de prueba la nombra todavía.').classes('text-sm text-gray-400')
        for label, color, route, found in groups:
            for item in found:
                with ui.row().classes('items-center gap-2 w-full cursor-pointer hover:bg-gray-50') \
                        .on('click', lambda _, route=route, item_id=item['id']: ui.navigate.to(f'{route}?id={item_id}')):
                    ui.badge(label, color=color)
                    ui.label(f'{item.get("code") or ""} {item["title"]}'.strip()).classes('text-sm text-gray-700 grow truncate')


def feature_detail(id: str = '') -> None:
    with frame('Funcionalidad' if id else 'Nueva funcionalidad', LIST_ROUTE):
        project_id = require_project()
        if not project_id:
            return
        ui.link('← Volver a Funcionalidades', LIST_ROUTE).classes('text-sm')

        current = None
        if id:
            try:
                current = session.invoke('projects.features.get', {'feature_id': id}, project_id=project_id)['feature']
            except ValueError:
                ui.label('Esta funcionalidad ya no existe en el proyecto activo.').classes('text-amber-700')
                return

        with ui.card().classes('w-full'):
            with ui.row().classes('items-center gap-2'):
                ui.icon('flag', color='primary').classes('text-2xl')
                ui.label(current['name'] if current else 'Nueva funcionalidad').classes('text-xl font-semibold')

            name = ui.input('Nombre', value=(current or {}).get('name', '')).props('outlined dense maxlength=255') \
                .classes('w-full').mark('feature-name')
            description = ui.textarea('Descripción (opcional)', value=(current or {}).get('description', '')) \
                .props('outlined dense autogrow').classes('w-full').mark('feature-description')
            external_ref = ui.input('Referencia externa (opcional)', value=(current or {}).get('external_ref', ''),
                                    placeholder='p. ej. ID de Feature en Azure DevOps o Jira') \
                .props('outlined dense maxlength=255').classes('w-full').mark('feature-external-ref')

            def save():
                values = {'name': name.value or '', 'description': description.value or '',
                          'external_ref': external_ref.value or ''}
                if current:
                    session.invoke('projects.features.update', {'feature_id': current['id'], **values}, project_id=project_id)
                    session.notify_next('Funcionalidad actualizada', type='positive')
                    ui.navigate.to(f'{EDIT_ROUTE}?id={current["id"]}')
                    return
                created = session.invoke('projects.features.create', values, project_id=project_id)['feature']
                session.notify_next('Funcionalidad creada', type='positive')
                ui.navigate.to(f'{EDIT_ROUTE}?id={created["id"]}')
            ui.button('Guardar cambios' if current else 'Crear funcionalidad', icon='save', on_click=guard(save)) \
                .props('color=primary mt-2').mark('feature-save')

            if current:
                ui.button('Eliminar funcionalidad', icon='delete',
                          on_click=lambda: _delete(project_id, current, lambda: ui.navigate.to(LIST_ROUTE))) \
                    .props('flat dense color=negative mt-2').mark('feature-delete')

        if current:
            _flows_card(project_id, current['id'])
            _specified_card(project_id, current['id'])


def register() -> None:
    protected_page(LIST_ROUTE)(features_list)
    protected_page(EDIT_ROUTE)(feature_detail)
