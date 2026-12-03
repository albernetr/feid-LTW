"""Proyectos (CR-4): the list of projects with what each one holds, and the page of one project (its data, its
identifiers, enabling, deleting and what it contains). It talks only to capabilities, through the web session."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard, local_time
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

LIST_ROUTE, EDIT_ROUTE = '/projects', '/projects/edit'

# The identifiers a project numbers, and the capability that sets each prefix (it also numbers what exists).
IDENTIFIERS = (
    ('REQUIREMENT', 'Historias de usuario', 'project-id-prefix-user-story', 'requirements.codes.configure'),
    ('ACCEPTANCE_CRITERION', 'Criterios de aceptación', 'project-id-prefix-criterion', 'requirements.codes.configure'),
    ('TEST_SPECIFICATION', 'Casos de prueba', 'project-id-prefix-test-case', 'test_design.codes.configure'),
    ('DEFECT', 'Defectos', 'project-id-prefix-defect', 'projects.codes.configure'),
)

# What the page of a project shows of its contents, and where each kind is managed.
CONTENT_CARDS = (
    ('modules', 'Módulos', 'account_tree', 'brown', '/module-groups'),
    ('components', 'Componentes', 'widgets', 'blue', '/modules'),
    ('environments', 'Ambientes', 'dns', 'teal', '/environments'),
    ('cases', 'Casos', 'http', 'indigo', '/cases'),
    ('features', 'Funcionalidades', 'flag', 'pink', '/features'),
    ('workflows', 'Flujos', 'playlist_play', 'deep-orange', '/suites'),
    ('schedules', 'Programaciones', 'schedule', 'purple', '/schedules'),
)


def _is_enabled(project: dict) -> bool:
    return project['lifecycle_status'] == 'ACTIVE'


def _request_delete(project: dict, on_done) -> None:
    """An empty project is deleted after a plain confirmation; one with contents only by typing its name, and
    then everything it holds goes with it."""
    contents = session.invoke('projects.contents', project_id=project['id'])

    def delete(cascade: bool) -> None:
        session.invoke('projects.delete', {'cascade': cascade}, project_id=project['id'])
        ui.notify('Proyecto y todo su contenido eliminados' if cascade else 'Proyecto eliminado', type='positive')
        on_done()

    if contents['empty']:
        confirm(f'¿Eliminar el proyecto «{project["name"]}»?', lambda: delete(False))
        return
    held = ', '.join(f'{k["count"]} {k["label"]}' for k in contents['kinds'] if k['count'])
    confirm(f'El proyecto «{project["name"]}» tiene {held}. Eliminarlo borra todo eso y su historial de '
            f'ejecuciones, y no se puede deshacer.', lambda: delete(True), 'Borrar todo y eliminar',
            phrase=project['name'])


def _set_enabled(project: dict, enabled: bool) -> None:
    session.invoke('projects.restore' if enabled else 'projects.archive', project_id=project['id'])
    ui.notify('Proyecto habilitado' if enabled else 'Proyecto deshabilitado', type='positive')


# --------------------------------------------------------------------------- the list

def _rows(projects: list[dict], active_id: str | None) -> list[dict]:
    names = [p['name'].strip().lower() for p in projects]
    rows = []
    for project in projects:
        held = [{'label': k['label'], 'count': k['count']} for k in project['contents'] if k['count']]
        duplicated = names.count(project['name'].strip().lower()) > 1
        enabled, active = _is_enabled(project), project['id'] == active_id
        rows.append({'id': project['id'], 'base_name': project['name'],
                     'dup': f'#{project["id"][:8]}' if duplicated else '',
                     'name': project['name'], 'description': project['description'] or '—',
                     'resources': ' · '.join(f'{r["count"]} {r["label"]}' for r in held) or 'sin recursos',
                     'resource_list': held or [{'label': 'sin recursos', 'count': None}],
                     'active': active, 'disabled': not enabled,
                     'status': 'disabled' if not enabled else ('active' if active else '')})
    return rows


def projects_list() -> None:
    with frame('Proyectos', LIST_ROUTE):
        active_id = session.active_project_id()
        projects = session.invoke('projects.list', {'include_contents': True})['projects']

        with ui.row().classes('items-center gap-3 w-full'):
            ui.button('Nuevo proyecto', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary')
            search = ui.input('Buscar por nombre').props('outlined dense clearable').classes('w-72').mark('project-search')

        if not projects:
            empty_state('Aún no hay proyectos. Crea el primero para empezar.')
            return

        columns = [
            {'name': 'name', 'label': 'Nombre', 'field': 'name', 'align': 'left', 'sortable': True, 'style': 'max-width:220px'},
            {'name': 'description', 'label': 'Descripción', 'field': 'description', 'align': 'left', 'style': 'max-width:260px;white-space:normal'},
            {'name': 'resources', 'label': 'Recursos', 'field': 'resources', 'align': 'left', 'style': 'max-width:220px;white-space:normal'},
            {'name': 'status', 'label': 'Estado', 'field': 'status', 'align': 'center', 'sortable': True},
            {'name': 'actions', 'label': '', 'field': 'id', 'align': 'right'},
        ]
        all_rows = _rows(projects, active_id)
        table = ui.table(columns=columns, rows=all_rows, row_key='id', pagination=15).classes('w-full').mark('projects-table')
        table.props('flat bordered')
        table.add_slot('body-cell-name', r'''
            <q-td :props="props">
                <span :class="props.row.active ? 'text-weight-bold text-primary' : (props.row.disabled ? 'text-grey-6' : '')">{{ props.row.base_name }}</span>
                <span v-if="props.row.dup" class="text-grey-6 text-caption q-ml-xs">{{ props.row.dup }}</span>
            </q-td>
        ''')
        table.add_slot('body-cell-resources', r'''
            <q-td :props="props">
                <q-chip v-for="r in props.row.resource_list" :key="r.label" dense size="sm"
                        :color="r.count ? 'blue-1' : 'grey-3'" text-color="dark" class="q-mr-xs">
                    {{ r.count ? r.count + ' ' + r.label : r.label }}
                </q-chip>
            </q-td>
        ''')
        table.add_slot('body-cell-status', r'''
            <q-td :props="props">
                <q-badge v-if="props.value === 'active'" color="primary">Activo</q-badge>
                <q-badge v-else-if="props.value === 'disabled'" color="grey-6">Deshabilitado</q-badge>
            </q-td>
        ''')
        table.add_slot('body-cell-actions', r'''
            <q-td :props="props" class="text-right" @click.stop>
                <q-btn v-if="!props.row.active && !props.row.disabled" flat dense round icon="check" color="primary"
                       @click="$parent.$emit('selectProject', props.row)">
                    <q-tooltip>Seleccionar</q-tooltip>
                </q-btn>
                <q-btn flat dense round :icon="props.row.disabled ? 'unarchive' : 'archive'" color="grey-8"
                       @click="$parent.$emit('toggleProject', props.row)">
                    <q-tooltip>{{ props.row.disabled ? 'Habilitar' : 'Deshabilitar' }}</q-tooltip>
                </q-btn>
                <q-btn flat dense round icon="edit" color="grey-8" @click="$parent.$emit('editProject', props.row)">
                    <q-tooltip>Editar</q-tooltip>
                </q-btn>
                <q-btn flat dense round icon="delete" color="negative" @click="$parent.$emit('deleteProject', props.row)">
                    <q-tooltip>Eliminar</q-tooltip>
                </q-btn>
            </q-td>
        ''')

        def by_id(row: dict) -> dict:
            return next(p for p in projects if p['id'] == row['id'])

        # Row events carry the row: they are not wrapped with guard(), whose (*args, **kwargs) would make NiceGUI
        # call them without it; errors are shown here instead.
        def handled(action):
            def handler(event):
                try:
                    action(event.args)
                except Exception as exc:
                    ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
            return handler

        def select(row):
            session.set_active_project(row['id'])
            ui.navigate.reload()

        def toggle(row):
            _set_enabled(by_id(row), enabled=row['disabled'])
            ui.navigate.reload()

        table.on('rowClick', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args[1]["id"]}'))
        table.on('selectProject', handled(select))
        table.on('editProject', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args["id"]}'))
        table.on('toggleProject', handled(toggle))
        table.on('deleteProject', handled(lambda row: _request_delete(by_id(row), ui.navigate.reload)))

        ui.label('Haz clic en una fila (o en editar) para ver el detalle; selecciona, deshabilita o elimina '
                 'directamente con los iconos.').classes('text-sm text-gray-500')

        def filter_rows(_=None):
            query = (search.value or '').strip().lower()
            table.rows = [r for r in all_rows if not query or query in r['name'].lower()]
            table.update()
        search.on_value_change(filter_rows)


# --------------------------------------------------------------------------- one project

def _identifiers(project: dict) -> None:
    ui.label('Identificadores').classes('text-xs font-semibold text-gray-500 uppercase tracking-wide')
    ui.label('Prefijo para numerar Historias de usuario, Criterios de aceptación, Casos de prueba y Defectos de este '
             'proyecto (ej. «HU-014», «CA-003», «TC-003», «BUG-007»). Lo existente se numera retroactivo por orden '
             'de creación al definirlo. No se puede cambiar una vez que ya se generó algún identificador con ese prefijo; '
             'los defectos usan «DEF» si no defines otro antes del primero.') \
        .classes('text-sm text-gray-500 mb-1')
    counters = {c['artifact_type']: c for c in project['codes']}
    with ui.row().classes('gap-4 items-center flex-wrap mt-1'):
        for artifact_type, label, marker, capability in IDENTIFIERS:
            counter = counters.get(artifact_type)
            locked = bool(counter and counter['next_value'] > 1)
            field = ui.input(label, value=counter['prefix'] if counter else '') \
                .props('outlined dense' + (' disable' if locked else '')).classes('w-48').mark(marker)
            if locked:
                field.tooltip('Ya hay registros con este prefijo — no se puede cambiar')
                continue

            def save_prefix(artifact_type=artifact_type, capability=capability, field=field):
                payload = {'prefix': field.value or ''}
                if not capability.startswith('test_design.'):
                    payload['artifact_type'] = artifact_type
                session.invoke(capability, payload, project_id=project['id'])
                session.notify_next('Prefijo guardado', type='positive')
                ui.navigate.to(f'{EDIT_ROUTE}?id={project["id"]}')
            ui.button('Guardar', icon='save', on_click=guard(save_prefix)).props('flat dense').mark(f'{marker}-save')


def _content_card(project: dict, kind: dict, title: str, icon: str, color: str, route: str) -> None:
    with ui.card().classes('flex-1 min-w-[280px]'):
        with ui.row().classes('items-center justify-between w-full no-wrap'):
            with ui.row().classes('items-center gap-2'):
                ui.avatar(icon, color=color, text_color='white', size='32px')
                with ui.column().classes('gap-0'):
                    ui.label(title).classes('font-semibold leading-tight')
                    ui.label(str(kind['count'])).classes('text-xs text-gray-500 leading-tight')

            def go():
                session.set_active_project(project['id'])
                ui.navigate.to(route)
            ui.button('Ver todos', icon='open_in_new', on_click=guard(go)) \
                .props('flat dense size=sm no-caps').mark(f'project-goto-{kind["kind"]}')
        ui.separator().classes('my-1')
        if not kind['count']:
            ui.label('Ninguno todavía.').classes('text-sm text-gray-400')
        for entry in kind['recent']:
            text = entry['name'] + (f' · {entry["detail"]}' if entry['detail'] else '')
            ui.label(text).classes('text-sm text-gray-700 truncate w-full')
        if kind['count'] > len(kind['recent']):
            ui.label(f'y {kind["count"] - len(kind["recent"])} más…').classes('text-xs text-gray-400')


def project_edit(id: str = '') -> None:
    with frame('Proyecto' if id else 'Nuevo proyecto', LIST_ROUTE):
        ui.link('← Volver a Proyectos', LIST_ROUTE).classes('text-sm')
        current = None
        if id:
            try:
                current = session.invoke('projects.get', project_id=id)
            except ValueError:
                ui.label('Este proyecto ya no existe.').classes('text-amber-700')
                return
        is_active = bool(current) and current['id'] == session.active_project_id()
        is_disabled = bool(current) and not _is_enabled(current)

        with ui.card().classes('w-full'):
            with ui.row().classes('items-center gap-2'):
                ui.icon('folder', color='primary').classes('text-2xl')
                ui.label(current['name'] if current else 'Nuevo proyecto').classes('text-xl font-semibold')
                if is_active:
                    ui.badge('Activo', color='primary')
                if is_disabled:
                    ui.badge('Deshabilitado', color='grey-6')
            if current:
                ui.label(f'Última actualización: {local_time(current["updated_at"])}').classes('text-xs text-gray-400')

            ui.separator().classes('my-2')
            name = ui.input('Nombre', value=(current or {}).get('name', '')).props('outlined dense').classes('w-full').mark('project-name')
            description = ui.textarea('Descripción (opcional)', value=(current or {}).get('description', '')) \
                .props('outlined dense autogrow').classes('w-full')
            if is_disabled:
                with ui.row().classes('items-center gap-2 bg-amber-50 rounded px-3 py-2 w-full'):
                    ui.icon('info', color='warning')
                    ui.label('Este proyecto está deshabilitado: no se puede seleccionar como activo hasta que lo '
                             'habilites.').classes('text-sm text-amber-800')

            def save():
                values = {'name': name.value or '', 'description': description.value or ''}
                if current:
                    session.invoke('projects.update', values, project_id=current['id'])
                    session.notify_next('Proyecto actualizado', type='positive')
                    ui.navigate.to(f'{EDIT_ROUTE}?id={current["id"]}')
                    return
                created = session.invoke('projects.create', values)
                session.set_active_project(created['id'])
                session.notify_next('Proyecto creado y seleccionado', type='positive')
                ui.navigate.to(f'{EDIT_ROUTE}?id={created["id"]}')

            def select():
                session.set_active_project(current['id'])
                ui.navigate.reload()

            def toggle_enabled():
                _set_enabled(current, enabled=is_disabled)
                ui.navigate.to(f'{EDIT_ROUTE}?id={current["id"]}')

            with ui.row().classes('gap-2 items-center mt-2'):
                ui.button('Guardar cambios' if current else 'Crear proyecto', icon='save', on_click=guard(save)) \
                    .props('color=primary').mark('project-save')
                if current and not is_active and not is_disabled:
                    ui.button('Seleccionar', icon='check', on_click=guard(select)).props('outline').mark('project-select')

            if not current:
                return
            ui.separator().classes('my-3')
            _identifiers(current)

            ui.separator().classes('my-3')
            ui.label('Administración').classes('text-xs font-semibold text-gray-500 uppercase tracking-wide')
            with ui.row().classes('gap-2 items-center mt-1'):
                ui.button('Habilitar' if is_disabled else 'Deshabilitar', icon='unarchive' if is_disabled else 'archive',
                          on_click=guard(toggle_enabled)).props('outline').mark('project-toggle-enabled')
                ui.button('Eliminar', icon='delete',
                          on_click=guard(lambda: _request_delete(current, lambda: ui.navigate.to(LIST_ROUTE)))) \
                    .props('outline color=negative').mark('project-delete')

        contents = {k['kind']: k for k in session.invoke('projects.contents', project_id=current['id'])['kinds']}
        ui.label('Contenido del proyecto').classes('text-lg font-semibold mt-2')
        with ui.row().classes('w-full gap-4 flex-wrap'):
            for kind, title, icon, color, route in CONTENT_CARDS:
                _content_card(current, contents[kind], title, icon, color, route)


def register() -> None:
    protected_page(LIST_ROUTE)(projects_list)
    protected_page(EDIT_ROUTE)(project_edit)
