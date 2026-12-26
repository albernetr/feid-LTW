"""Variables y secuencias (CR-18): what the variables nobody declares would be right now, and the counters requests take
their numbers from — the {{seq}} of the installation and the {{seq:name}} of the project. It talks only to
capabilities, through the web session."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, guard
from feid_quality.entrypoints.web.shared.variable_hints import builtin_variables, copy_text
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

ROUTE = '/sequences'


def _invoke(name: str, payload: dict | None = None, project_id: str | None = None) -> dict:
    return session.invoke(f'projects.sequences.{name}', payload, project_id=project_id)


def _whole(field: ui.number, what: str) -> int:
    if field.value is None:
        raise ValueError(f'Escribe {what}')
    return int(field.value)


class _Sequences:
    def __init__(self, project_id: str | None) -> None:
        self.project_id = project_id
        self._builtin()
        self._global()
        with ui.card().classes('w-full mt-3'):
            ui.label('Consecutivos con nombre {{seq:nombre}}').classes('text-lg font-semibold')
            ui.label('Del proyecto activo: cada nombre retoma donde quedó, sea en una prueba suelta, dentro de un flujo o en '
                     'una conversación. Aparece aquí la primera vez que se usa; créalo antes para elegir dónde empieza, de a '
                     'cuánto avanza y cómo se escribe.').classes('text-sm text-gray-500')
            if not project_id:
                ui.label('Elige el proyecto activo para ver sus consecutivos.').classes('text-amber-700 text-sm mt-1')
                return
            self._new()
            self.stage = ui.element('div')   # what opens before the list is redrawn lives here
            self.rows = ui.refreshable(self._rows)
            self.rows()

    # ------------------------------------------------------------------ values nobody writes by hand

    def _builtin(self) -> None:
        with ui.card().classes('w-full'):
            ui.label('Variables integradas').classes('text-lg font-semibold')
            ui.label('Se calculan solas en cada envío de una petición o de un turno de conversación; no hace falta '
                     'declararlas. Esto es lo que serían ahora mismo.').classes('text-sm text-gray-500')
            self.preview = ui.refreshable(self._preview)
            self.preview()

    def _preview(self) -> None:
        with ui.row().classes('w-full gap-2 flex-wrap mt-2'):
            for variable in builtin_variables():
                with ui.row().classes('items-center gap-1 border rounded px-2 py-1 max-w-full'):
                    ui.label(variable['token']).classes('font-mono text-sm')
                    ui.label('· ' + variable['value']).classes('text-xs text-gray-500 break-all')
                    ui.button(icon='content_copy', on_click=lambda _, token=variable['token']: copy_text(token)) \
                        .props('flat round dense size=sm').tooltip(f'Copiar ({variable["purpose"]})')

    def _global(self) -> None:
        with ui.card().classes('w-full mt-3'):
            ui.label('Consecutivo global {{seq}}').classes('text-lg font-semibold')
            ui.label('Compartido por todos los proyectos; nunca se reinicia solo. Cada envío que lo usa lo avanza en uno '
                     '(salvo en un flujo con su propio consecutivo).').classes('text-sm text-gray-500')
            with ui.row().classes('items-center gap-3 mt-1'):
                value = ui.number('Próximo valor', value=_invoke('global')['sequence']['next_value'], precision=0, min=0) \
                    .props('outlined dense').classes('w-48').mark('sequence-global')
                value.tooltip('El siguiente envío que use {{seq}} va a recibir este número')

                def save():
                    _invoke('set_global', {'next_value': _whole(value, 'el próximo valor')})
                    ui.notify('Consecutivo global actualizado', type='positive')
                    self.preview.refresh()
                ui.button('Guardar', icon='save', on_click=guard(save)).props('outline').mark('sequence-global-save')

    # ------------------------------------------------------------------ the project's

    def _new(self) -> None:
        with ui.row().classes('items-center gap-2 w-full flex-wrap mt-1'):
            name = ui.input('Nombre', placeholder='folio').props('outlined dense maxlength=100').classes('w-48') \
                .mark('sequence-name')
            first = ui.number('Empieza en', value=1, precision=0, min=0).props('outlined dense').classes('w-32')
            step = ui.number('Avanza de a', value=1, precision=0, min=1).props('outlined dense').classes('w-32')
            written = ui.input('Formato (opcional)', placeholder='FAC-{n:04}').props('outlined dense maxlength=100') \
                .classes('w-48')
            written.tooltip('{n} es el número; {n:04} lo completa con ceros: FAC-{n:04} da FAC-0001')

            def create():
                _invoke('create', {'name': name.value or '', 'next_value': _whole(first, 'dónde empieza'),
                                   'step': _whole(step, 'de a cuánto avanza'), 'format': written.value or ''},
                        self.project_id)
                for field, value in ((name, ''), (first, 1), (step, 1), (written, '')):
                    field.set_value(value)
                ui.notify('Consecutivo creado', type='positive')
                self.rows.refresh()
            ui.button('Crear', icon='add', on_click=guard(create)).props('color=primary').mark('sequence-create')

    def _rows(self) -> None:
        found = _invoke('list', None, self.project_id)['sequences']
        if not found:
            ui.label('Este proyecto no tiene ninguno todavía.').classes('text-gray-500 text-sm mt-1')
        for sequence in found:
            self._row(sequence)

    def _row(self, sequence: dict) -> None:
        with ui.row().classes('items-center gap-3 w-full flex-wrap mt-1'):
            with ui.row().classes('items-center gap-1 grow min-w-0'):
                ui.label(sequence['token']).classes('font-mono break-all')
                ui.button(icon='content_copy', on_click=lambda: copy_text(sequence['token'])) \
                    .props('flat round dense size=sm').tooltip('Copiar')
                ui.label(f'próximo: {sequence["next_text"]}').classes('text-xs text-gray-500 break-all')
            value = ui.number('Próximo valor', value=sequence['next_value'], precision=0, min=0) \
                .props('outlined dense').classes('w-32')
            step = ui.number('Avanza de a', value=sequence['step'], precision=0, min=1).props('outlined dense').classes('w-28')
            written = ui.input('Formato', value=sequence['format'], placeholder='{n}').props('outlined dense maxlength=100') \
                .classes('w-40')

            def save():
                wanted = {'next_value': _whole(value, 'el próximo valor'), 'step': _whole(step, 'de a cuánto avanza'),
                          'format': (written.value or '').strip()}
                changed = {k: v for k, v in wanted.items() if v != sequence[k]}   # it may have advanced meanwhile
                _invoke('update', {'sequence_id': sequence['id'], **changed}, self.project_id)
                ui.notify(f'«{sequence["name"]}» actualizado', type='positive')
                self.rows.refresh()
            ui.button(icon='save', on_click=guard(save)).props('flat round dense').tooltip('Guardar')
            ui.button(icon='delete', on_click=lambda: self._delete(sequence)).props('flat round dense color=negative') \
                .tooltip('Eliminar')

    def _delete(self, sequence: dict) -> None:
        def accept():
            _invoke('delete', {'sequence_id': sequence['id']}, self.project_id)
            ui.notify(f'«{sequence["name"]}» eliminado', type='positive')
            self.rows.refresh()
        with self.stage:
            confirm(f'¿Eliminar el consecutivo «{sequence["name"]}»? Si algún caso lo vuelve a usar, arranca de nuevo en 1.',
                    accept)


def sequences() -> None:
    with frame('Variables y secuencias', ROUTE):
        _Sequences(session.active_project_id())


def register() -> None:
    protected_page(ROUTE)(sequences)
