"""Level 2: a document being written. Its fields are panels of the rail (any of them can be taken to the center), the document
as it reads is in the center, and the assistant is where the person wants it: in the center, below the fields or at the bottom.
Where things are is remembered per person."""
from __future__ import annotations

import dataclasses
from typing import Callable

from nicegui import ui

from ..components.documents import typography_button
from ..components.preferences import remembered
from ._types import Panel, RailAction
from .workspace import WorkspaceHandle, workspace_layout

BOTTOM, RIGHT, CENTER = 'bottom', 'right', 'center'
PLACES = {BOTTOM: ('Abajo, a todo el ancho', 'border_bottom'), RIGHT: ('A la derecha, bajo los campos', 'border_right'),
          CENTER: ('En el centro, junto al documento', 'tab')}
HEIGHTS = {BOTTOM: '30vh', RIGHT: '45vh', CENTER: 'calc(100vh - 340px)'}      # of the conversation, in each of them
PAUSE_S = 0.6      # the document is drawn again once the person stops typing


class DocumentWorkspace:
    """`panels()`: those of the rail, asked again by `rebuild`. `document()` and `assistant(height)` draw each of them
    (`height`: the most its conversation takes)."""

    def __init__(self, prefix: str, *, panels: Callable[[], list[Panel]], document: Callable[[], None],
                 assistant: Callable[[str], None], rail_actions: list[RailAction], side_title: str = 'Campos') -> None:
        self._prefix, self._panels, self._rail_actions, self._side_title = prefix, panels, rail_actions, side_title
        self._assistant = assistant
        self._document = ui.refreshable(document)
        self._compact, self._set_compact = remembered(f'{prefix}_compact', default=True)
        self._place, self._set_place = remembered(f'{prefix}_assistant_place', default=BOTTOM)
        self._mounts = [ui.refreshable(self._mounted) for _ in range(2)]
        self._place_button, self._mode_button = ui.refreshable(self._draw_place_button), ui.refreshable(self._draw_mode_button)
        self._area = ui.refreshable(self._draw_area)
        self._views: list = []
        self._handle: WorkspaceHandle | None = None
        self._stale = False

    # ---- what the page asks for

    def document_changed(self) -> None:
        """What is written changed: the document is drawn again when the person pauses."""
        self._stale = True

    def refresh_fields(self) -> None:
        """The fields read again what they show (a draft was applied); the rest stays as it is."""
        for view in self._views:
            view.refresh()
        self._document.refresh()

    def rebuild(self) -> None:
        """The panels themselves changed."""
        self._area.refresh()

    # ---- drawing

    def toolbar(self) -> None:
        with ui.row().classes('gap-1 items-center no-wrap shrink-0'):
            ui.button(icon='fullscreen_exit' if self._compact else 'fullscreen', on_click=self._toggle_compact) \
                .props('flat round dense').mark(f'{self._prefix}-toggle-compact') \
                .tooltip('Ver la página completa' if self._compact else 'Ajustar a la ventana')
            self._place_button()
            self._mode_button()
            typography_button(self._document.refresh)

    def draw(self) -> None:
        self._area()
        if not self._compact:
            self._mounts[1](BOTTOM)
        ui.timer(PAUSE_S, self._tick)

    def _tick(self) -> None:
        if self._stale:
            self._stale = False
            self._document.refresh()

    def _draw_area(self) -> None:
        self._views, self._handle = [], None
        with ui.element('div').classes('w-full').style('height:calc(100vh - 150px)' if self._compact else ''):
            self._handle = workspace_layout(
                side_panels=[self._live(panel) for panel in self._panels()],
                center_anchors=[Panel('document', 'Documento', 'description', self._document),
                                Panel('assistant', 'Asistente de IA', 'smart_toy', lambda: self._assistant(HEIGHTS[CENTER]),
                                      on_remove=self._closed)],
                prefix=self._prefix, side_title=self._side_title, side_icon='edit_note', rail_actions=self._rail_actions,
                side_footer=lambda: self._mounts[0](RIGHT),
                center_footer=(lambda: self._mounts[1](BOTTOM)) if self._compact else None, fill_height=self._compact,
                center_share=60, single_mount=True)
        if self._place == CENTER:
            self._handle.add_to_center('assistant')

    def _live(self, panel: Panel) -> Panel:
        view = ui.refreshable(lambda: panel.render())      # it may be a refreshable itself
        self._views.append(view)

        def render() -> None:
            if not (self._handle and self._handle.in_center(panel.key)):
                with ui.row().classes('items-center justify-between w-full no-wrap'):
                    ui.label(panel.label).classes('font-semibold')
                    if panel.draggable:
                        ui.button(icon='keyboard_double_arrow_left', on_click=lambda: self._handle.add_to_center(panel.key)) \
                            .props('flat round dense size=sm').mark(f'{self._prefix}-to-center-{panel.key}') \
                            .tooltip('Llevarlo al centro, junto al documento')
            view()
        return dataclasses.replace(panel, render=render)

    # ---- where the assistant is

    def _mounted(self, place: str) -> None:
        if self._place != place:
            return
        with ui.card().classes('w-full shrink-0').mark(f'{self._prefix}-assistant-{place}'):
            self._assistant(HEIGHTS[place])

    def _draw_place_button(self) -> None:
        with ui.button(icon=PLACES[self._place][1]).props('flat round dense').mark(f'{self._prefix}-assistant-place') \
                .tooltip('Dónde está el asistente de IA'):
            with ui.menu():
                for place, (label, _) in PLACES.items():
                    ui.menu_item(label, on_click=lambda p=place: self._move_assistant(p)) \
                        .mark(f'{self._prefix}-assistant-place-{place}')

    def _move_assistant(self, place: str) -> None:
        before = self._place
        if before == place or (place == CENTER and not self._handle.add_to_center('assistant')):
            return
        self._place = place
        self._set_place(place)
        if before == CENTER:
            self._handle.remove_from_center('assistant')
        for mount in self._mounts:
            mount.refresh()
        self._place_button.refresh()

    def _closed(self) -> None:
        """With its own «x» in the center: it goes back to the bottom."""
        if self._place == CENTER:
            self._move_assistant(BOTTOM)

    # ---- how the center is seen

    def _draw_mode_button(self) -> None:
        beside = remembered(f'{self._prefix}_center_mode', 'tabs')[0] == 'split'
        ui.button(icon='view_column' if beside else 'vertical_split', on_click=self._toggle_mode).props('flat round dense') \
            .mark(f'{self._prefix}-toggle-mode') \
            .tooltip('Ver los paneles del centro en pestañas' if beside else 'Ver los paneles del centro lado a lado')

    def _toggle_mode(self) -> None:
        self._handle.toggle_center_mode()
        self._mode_button.refresh()

    def _toggle_compact(self) -> None:
        self._set_compact(not self._compact)
        ui.navigate.reload()
