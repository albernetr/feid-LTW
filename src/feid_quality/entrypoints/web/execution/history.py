"""Historial de ejecuciones (CR-21): what was executed —of the active project, or of every project without one—, the
detail of each entry and its retention. It talks only to capabilities, through the web session."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard, local_time
from feid_quality.entrypoints.web.shared import execution_detail
from feid_quality.entrypoints.web.shared.execution_detail import STATUS_LABEL, STATUS_TONE
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

ROUTE = '/runs'
PAGE = 15
KINDS = {'api': 'API', 'ui': 'UI', 'suite': 'Flujo', 'suite_group': 'Suite', 'capture': 'Captura'}
KIND_LABEL = {**KINDS, 'screenshot': 'Captura', 'video': 'Video'}
PARTS = {'suite': 'paso(s)', 'suite_group': 'miembro(s)'}
TONE_COLORS = {'positive': 'positive', 'negative': 'negative', 'warning': 'warning', 'neutral': 'grey'}
ERROR_SHOWN = 80


def _detail(entry: dict) -> str:
    if entry['http_status']:
        found = f'HTTP {entry["http_status"]}' + (f' · {entry["duration_ms"]} ms' if entry['duration_ms'] is not None else '')
    elif entry['parts'] is not None:
        found = f'{entry["parts"]} {PARTS[entry["kind"]]}'
    else:
        found = entry['error'][:ERROR_SHOWN]
    return ' · '.join(x for x in (found, f'en «{entry["workflow"]}»' if entry['workflow'] else '') if x)


class _History:
    def __init__(self, project_id: str | None) -> None:
        self.project_id = project_id
        self.stage = ui.element('div')
        with ui.row().classes('items-center gap-3'):
            self.status = ui.select({'': 'Todos los estados', **STATUS_LABEL}, value='', label='Estado') \
                .props('outlined dense').classes('w-48').mark('history-status')
            self.kind = ui.select({'': 'Todos los tipos', **KINDS}, value='', label='Tipo').props('outlined dense') \
                .classes('w-44').mark('history-kind')
            self.text = ui.input('Buscar por nombre').props('outlined dense clearable debounce=300 maxlength=255') \
                .classes('w-60 max-w-full').mark('history-text')
        self.pages = {'page': 1, 'rowsPerPage': PAGE, 'sortBy': 'started', 'descending': True, 'rowsNumber': 0}
        rows, total = self._rows()
        if not total:
            empty_state('Todavía no hay ejecuciones.')
            for control in (self.status, self.kind, self.text):
                control.set_visibility(False)
        else:
            self._table(rows)
            self._retention()

    # ------------------------------------------------------------------ the entries

    def _rows(self) -> tuple[list[dict], int]:
        """That page of the entries that match, and how many the history has."""
        size = self.pages['rowsPerPage'] or 500   # 0: Quasar's «All»
        found = session.invoke('execution.history.list', {
            'status': self.status.value or None, 'kind': self.kind.value or None, 'text': self.text.value or '',
            'oldest_first': not self.pages['descending'], 'offset': (self.pages['page'] - 1) * size, 'limit': size},
            project_id=self.project_id)
        self.pages['rowsNumber'] = found['matching']
        return [{'id': e['id'], 'project_id': e['project_id'], 'project': e['project'],
                 'started': local_time(e['started_at']), 'kind': KIND_LABEL.get(e['kind'], e['kind'].upper()),
                 'name': e['name'], 'status': STATUS_LABEL.get(e['status'], e['status'] or '—'),
                 'color': TONE_COLORS[STATUS_TONE.get(e['status'], 'neutral')], 'detail': _detail(e),
                 'executed_by': e['executed_by_name'] or '—'} for e in found['entries']], found['total']

    def _table(self, rows: list[dict]) -> None:
        def column(name, label, **more):
            return {'name': name, 'label': label, 'field': name, 'align': 'left', **more}
        columns = [column('started', 'Inicio', sortable=True, style='white-space: nowrap'), column('kind', 'Tipo'), column('name', 'Nombre'),
                   column('status', 'Estado'), column('detail', 'Detalle'), column('executed_by', 'Ejecutado por')]
        if not self.project_id:
            columns.insert(1, column('project', 'Proyecto'))
        self.table = ui.table(columns=columns, rows=rows, row_key='id', pagination=dict(self.pages)) \
            .classes('w-full').mark('history-table')
        self.table.props('flat bordered wrap-cells binary-state-sort :rows-per-page-options="[15,50,100]" '
                         'rows-per-page-label="Filas por página" no-data-label="Ninguna ejecución cumple el filtro"')
        self.table.add_slot('body-cell-status', '<q-td :props="props"><q-badge :color="props.row.color">{{ props.value }}'
                                                '</q-badge></q-td>')
        self.table.on('request', lambda e: self._go(e.args['pagination']))
        self.table.on('rowClick', guard_event(self._open))
        for control in (self.status, self.kind, self.text):
            control.on_value_change(lambda: self._go({**self.pages, 'page': 1}))
        ui.label('Haz clic en una fila para ver el detalle, capturas y trazas.').classes('text-sm text-gray-500')

    def _go(self, pages: dict) -> None:
        self.pages.update({k: pages[k] for k in ('page', 'rowsPerPage', 'descending') if pages.get(k) is not None})
        self.pages['sortBy'] = 'started'
        self.table.rows, _ = self._rows()
        self.table.pagination = dict(self.pages)
        self.table.update()

    def _open(self, e) -> None:
        row = e.args[1]
        with self.stage:
            execution_detail.show(row['project_id'], row['id'])

    # ------------------------------------------------------------------ retention

    def _retention(self) -> None:
        with ui.card().classes('w-full'):
            ui.label('Retención de evidencias').classes('font-semibold')
            ui.label('Elimina ejecuciones y sus archivos (capturas, trazas, videos) '
                     + ('de este proyecto' if self.project_id else 'de todos los proyectos')
                     + ': las anteriores a N días y las que pasen del máximo. Las que un defecto abierto necesita se '
                       'conservan.').classes('text-sm text-gray-500')
            with ui.row().classes('items-center gap-3'):
                days = ui.number('Conservar (días)', value=30, min=0, max=3650, precision=0).props('outlined dense') \
                    .classes('w-44').mark('history-days')
                most = ui.number('Conservar como máximo', value=1000, min=0, precision=0).props('outlined dense') \
                    .classes('w-52').mark('history-most')

                async def ask():
                    if days.value is None or most.value is None:
                        raise ValueError('Indica los días y el máximo a conservar')
                    await self._purge({'older_than_days': int(days.value), 'keep_at_most': int(most.value)})
                ui.button('Purgar ahora', icon='cleaning_services', on_click=guard(ask)) \
                    .props('outline color=negative').mark('history-purge')

    async def _purge(self, retention: dict) -> None:
        def outside(name):   # a long history takes its time
            return run.io_bound(session.in_background(f'execution.history.{name}', retention, project_id=self.project_id))
        planned = await outside('purge_preview')
        spared = f' Se conservan {planned["kept_for_defects"]} por defectos abiertos.' if planned['kept_for_defects'] else ''
        if not planned['entries']:
            ui.notify('No hay nada que purgar.' + spared, type='info')
            return

        async def accept():
            done = await outside('purge')
            session.notify_next(f'Eliminadas {done["executions"]} ejecuciones y {done["files"]} archivos', type='positive')
            ui.navigate.reload()
        with self.stage:
            confirm(f'Se eliminarán {planned["entries"]} entrada(s) con {planned["executions"]} ejecución(es) y '
                    f'{planned["files"]} archivo(s) de evidencia '
                    + ('de este proyecto' if self.project_id else 'de TODOS los proyectos')
                    + f'.{spared} No se puede deshacer. ¿Continuar?', accept, 'Purgar')


def guard_event(handler):
    """`guard` for an event that brings its arguments (a row)."""
    def wrapped(event):
        try:
            handler(event)
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)
    return wrapped


def history() -> None:
    with frame('Historial de ejecuciones', ROUTE):
        _History(session.active_project_id())


def register() -> None:
    protected_page(ROUTE)(history)
