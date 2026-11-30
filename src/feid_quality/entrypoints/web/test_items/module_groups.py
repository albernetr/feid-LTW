"""Módulos (CR-5): the business domains of a project that group its components — the list, and the page of one
module with its components. It talks only to capabilities, through the web session."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

LIST_ROUTE, EDIT_ROUTE = '/module-groups', '/module-groups/edit'
COMPONENT_ROUTE = '/modules/edit'
STATUS_LABELS = {'development': 'Desarrollo', 'qa': 'En pruebas (QA)', 'ready': 'Listo para producción',
                 'production': 'En producción'}


def _items(project_id: str, kind: str) -> list[dict]:
    return session.invoke('test_items.items.list', {'kind': kind}, project_id=project_id)['items']


def _delete(project_id: str, module: dict, on_done) -> None:
    def remove():
        session.invoke('test_items.items.delete', {'test_item_id': module['id']}, project_id=project_id)
        session.notify_next('Módulo eliminado', type='positive')
        on_done()
    confirm(f'¿Eliminar el módulo «{module["name"]}»?', remove)


def _exposes(component: dict) -> tuple[str, str]:
    """(label, badge color) of what a component exposes."""
    backend, frontend = component['exposes_backend'], component['exposes_frontend']
    if backend and frontend:
        return 'Backend + Frontend', 'teal'
    return ('Frontend', 'purple') if frontend else ('Backend', 'blue-grey')


def module_groups_list() -> None:
    with frame('Módulos', LIST_ROUTE):
        project_id = require_project()
        if not project_id:
            return
        ui.label('Agrupan los componentes por dominio o propiedad técnica: quién es dueño y dónde vive cada pieza '
                 'de la solución.').classes('text-sm text-gray-500')
        ui.button('Nuevo módulo', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary')

        modules = _items(project_id, 'SYSTEM')
        if not modules:
            empty_state('Este proyecto no tiene módulos. Un módulo agrupa componentes relacionados (p. ej. «Pagos», '
                        '«Identidad»).')
            return
        components = _items(project_id, 'COMPONENT')
        columns = [
            {'name': 'name', 'label': 'Nombre', 'field': 'name', 'align': 'left', 'sortable': True},
            {'name': 'description', 'label': 'Descripción', 'field': 'description', 'align': 'left'},
            {'name': 'components', 'label': 'Componentes', 'field': 'components', 'align': 'center', 'sortable': True},
            {'name': 'actions', 'label': '', 'field': 'id', 'align': 'right'},
        ]
        rows = [{'id': m['id'], 'name': m['name'], 'description': m['description'] or '—',
                 'components': sum(1 for c in components if m['id'] in c['module_ids'])} for m in modules]
        table = ui.table(columns=columns, rows=rows, row_key='id', pagination=15).classes('w-full').mark('module-groups-table')
        table.props('flat bordered')
        table.add_slot('body-cell-components', r'''
            <q-td :props="props">
                <q-chip v-if="props.value" dense size="sm" color="blue-1" text-color="dark">{{ props.value }}</q-chip>
                <span v-else class="text-grey-5">—</span>
            </q-td>
        ''')
        table.add_slot('body-cell-actions', r'''
            <q-td :props="props" class="text-right" @click.stop>
                <q-btn flat dense round icon="chevron_right" color="grey-8" @click="$parent.$emit('viewGroup', props.row)">
                    <q-tooltip>Ver detalle</q-tooltip>
                </q-btn>
                <q-btn flat dense round icon="delete" color="negative" @click="$parent.$emit('deleteGroup', props.row)">
                    <q-tooltip>Eliminar</q-tooltip>
                </q-btn>
            </q-td>
        ''')
        table.on('rowClick', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args[1]["id"]}'))
        table.on('viewGroup', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args["id"]}'))
        table.on('deleteGroup', lambda e: _delete(project_id, e.args, ui.navigate.reload))
        ui.label('Haz clic en una fila para ver sus componentes; elimina directamente con el icono (solo si no tiene '
                 'componentes ligados).').classes('text-sm text-gray-500')


def module_group_detail(id: str = '') -> None:
    with frame('Módulo' if id else 'Nuevo módulo', LIST_ROUTE):
        project_id = require_project()
        if not project_id:
            return
        ui.link('← Volver a Módulos', LIST_ROUTE).classes('text-sm')

        current = None
        if id:
            try:
                current = session.invoke('test_items.items.get', {'test_item_id': id}, project_id=project_id)['item']
            except ValueError:
                current = None
            if current is None or current['kind'] != 'SYSTEM':
                ui.label('Este módulo ya no existe en el proyecto activo.').classes('text-amber-700')
                return

        with ui.card().classes('w-full'):
            with ui.row().classes('items-center gap-2'):
                ui.icon('account_tree', color='primary').classes('text-2xl')
                ui.label(current['name'] if current else 'Nuevo módulo').classes('text-xl font-semibold')

            name = ui.input('Nombre', value=(current or {}).get('name', '')).props('outlined dense').classes('w-full').mark('module-group-name')
            description = ui.textarea('Descripción (opcional)', value=(current or {}).get('description', '')) \
                .props('outlined dense autogrow').classes('w-full')

            def save():
                values = {'name': name.value or '', 'description': (description.value or '').strip()}
                if current:
                    session.invoke('test_items.items.update', {'test_item_id': current['id'], **values},
                                   project_id=project_id)
                    session.notify_next('Módulo actualizado', type='positive')
                    ui.navigate.to(f'{EDIT_ROUTE}?id={current["id"]}')
                    return
                created = session.invoke('test_items.items.create', {'kind': 'SYSTEM', **values},
                                         project_id=project_id)['item']
                session.notify_next('Módulo creado', type='positive')
                ui.navigate.to(f'{EDIT_ROUTE}?id={created["id"]}')
            ui.button('Guardar cambios' if current else 'Crear módulo', icon='save', on_click=guard(save)) \
                .props('color=primary mt-2').mark('module-group-save')

            if current:
                ui.button('Eliminar módulo', icon='delete',
                          on_click=lambda: _delete(project_id, current, lambda: ui.navigate.to(LIST_ROUTE))) \
                    .props('flat dense color=negative mt-2').mark('module-group-delete')

        if not current:
            return
        members = [c for c in _items(project_id, 'COMPONENT') if current['id'] in c['module_ids']]
        with ui.card().classes('w-full'):
            with ui.row().classes('items-center gap-2'):
                ui.icon('widgets', color='primary')
                ui.label(f'Componentes de este módulo ({len(members)})').classes('font-semibold')
            if not members:
                ui.label('Ninguno todavía. Liga un componente desde su propio detalle.').classes('text-sm text-gray-400')
            for component in members:
                label, color = _exposes(component)
                with ui.row().classes('items-center gap-2 w-full cursor-pointer hover:bg-gray-50') \
                        .on('click', lambda _, cid=component['id']: ui.navigate.to(f'{COMPONENT_ROUTE}?id={cid}')):
                    ui.badge(label, color=color)
                    ui.label(component['name']).classes('text-sm text-gray-700 grow truncate')
                    status = component['definition'].get('status', 'development')
                    ui.label(STATUS_LABELS.get(status, '')).classes('text-xs text-gray-500')


def register() -> None:
    protected_page(LIST_ROUTE)(module_groups_list)
    protected_page(EDIT_ROUTE)(module_group_detail)
