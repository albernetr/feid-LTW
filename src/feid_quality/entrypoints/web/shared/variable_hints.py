"""The {{variables}} a request may use without declaring them (computed on every send), to copy them: shared by the
screens that edit a request and by «Variables y secuencias»."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session


def builtin_variables() -> list[dict]:
    return session.invoke('execution.variables.builtin')['variables']


def copy_text(text: str) -> None:
    ui.clipboard.write(text)
    ui.notify(f'Copiado {text}', type='positive')


def dynamic_variable_chips() -> None:
    """One button per variable; the sequences with a name live in «Variables y secuencias»."""
    with ui.row().classes('items-center gap-1 flex-wrap'):
        ui.label('Ya calculadas, toca para copiar:').classes('text-xs text-gray-500')
        for variable in builtin_variables():
            ui.button(variable['token'], on_click=lambda _, token=variable['token']: copy_text(token)) \
                .props('flat dense size=sm no-caps color=grey-8').tooltip(variable['purpose'])
        ui.link('Ver / ajustar consecutivos →', '/sequences').classes('text-xs')
