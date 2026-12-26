"""Active-project selector of the product shell. It reads the projects through the `projects.list` capability,
like any other entry point (R4); the caller supplies how to invoke capabilities, which project is active and what
switching means, because the active project is a preference of the person, not project data."""
from __future__ import annotations

from typing import Callable

from nicegui import ui

Invoke = Callable[..., dict]


def project_selector(invoke: Invoke, *, active_id: str | None, on_switch: Callable[[str], None],
                     on_manage: Callable[[], None]) -> None:
    projects = invoke('projects.list', {'include_archived': True})['projects']
    if not projects:
        ui.button('Crear primer proyecto', icon='add', on_click=on_manage).props('color=primary dense')
        return
    selectable = {p['id']: p['name'] for p in projects if p['lifecycle_status'] == 'ACTIVE'}
    if not selectable:
        ui.button('Todos los proyectos están deshabilitados', icon='warning', on_click=on_manage) \
            .props('flat dense color=warning no-caps').tooltip('Habilita alguno en Proyectos para poder seleccionarlo')
        return

    def switch(event) -> None:
        try:
            on_switch(event.value)
        except Exception as exc:
            ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)

    ui.select(selectable, value=active_id if active_id in selectable else None, label='Proyecto activo',
              on_change=switch).props('outlined dense options-dense').classes('w-60') \
        .tooltip('Todo lo que ves y creas pertenece a este proyecto')
