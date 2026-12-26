"""Several pages to read at once: as tabs, or side by side with an adjustable divider."""
from __future__ import annotations

from nicegui import ui

from ._types import Panel


def pages_view(pages: list[Panel], *, side_by_side: bool = False, fill_height: bool = False) -> None:
    """Each page in a card of its own; a single one needs neither tabs nor divider."""
    full = 'height:100%' if fill_height else ''

    def card(page: Panel) -> None:
        with ui.card().classes('w-full').style('height:100%;overflow:auto' if fill_height else ''):
            with ui.row().classes('items-center gap-1'):
                ui.icon(page.icon, size='xs', color='grey')
                ui.label(page.label).classes('text-xs text-gray-500')
            page.render()

    def beside(rest: list[Panel]) -> None:
        if len(rest) == 1:
            card(rest[0])
            return
        with ui.splitter(value=round(100 / len(rest))).classes('w-full').style(full) as splitter:
            with splitter.before:
                card(rest[0])
            with splitter.after:
                beside(rest[1:])

    if not pages:
        ui.label('Nada para mostrar todavía.').classes('text-sm text-gray-400')
    elif side_by_side or len(pages) == 1:
        beside(pages)
    else:
        with ui.tabs().props('dense no-caps').classes('w-full') as tabs:
            for page in pages:
                ui.tab(page.key, label=page.label, icon=page.icon)
        with ui.tab_panels(tabs, value=pages[0].key).classes('w-full').style(full):
            for page in pages:
                with ui.tab_panel(page.key).classes('p-0').style(full):
                    card(page)
