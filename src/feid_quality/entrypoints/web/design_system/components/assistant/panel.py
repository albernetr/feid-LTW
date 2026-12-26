"""Assistant UI: history + input + optional extra content, and the menu of what the conversation remembers."""
from typing import Callable

from nicegui import context, ui

from ..feedback import confirm, guard
from ._types import AssistantMemory, AssistantProfile


def assistant_header(title: str, tooltip: str = '') -> None:
    with ui.row().classes('items-center gap-2'):
        ui.icon('smart_toy', color='primary')
        ui.label(title).classes('font-semibold')
        if tooltip:
            ui.icon('info', size='xs', color='grey').classes('cursor-help').tooltip(tooltip)


class AssistantChat:
    """What is talked about with the assistant of a page. It may be drawn again somewhere else on the page (even while an
    answer is on its way): all of it is the same chat. `candidates`: page content between the history and the input."""

    def __init__(self, profile: AssistantProfile, *, thread: list, memory: AssistantMemory,
                 candidates: Callable[[], None] | None = None) -> None:
        self.profile, self.thread, self.memory = profile, thread, memory
        self._history = ui.refreshable(self._draw_history)
        self._candidates = ui.refreshable(candidates) if candidates else None

    def refresh(self) -> None:
        self._history.refresh()

    def refresh_candidates(self) -> None:
        if self._candidates:
            self._candidates.refresh()

    def draw(self, height: str = '') -> None:
        """`height`: the most the conversation takes (CSS); beyond it, it scrolls and its end stays in sight."""
        mark = f'{self.profile.name}-assistant'
        with ui.row().classes('w-full items-center justify-between no-wrap'):
            assistant_header('Asistente de IA', self.profile.tooltip)
            assistant_memory_button(self.memory, self.thread, self.refresh, mark=f'{mark}-menu')
        # column-reverse: a browser keeps that scroll at the end while it grows
        with ui.element('div').classes('w-full').style(
                f'max-height:{height};overflow:hidden auto;display:flex;flex-direction:column-reverse' if height else ''):
            with ui.column().classes('w-full gap-2'):
                self._history()
                if self._candidates:
                    self._candidates()
        with ui.row().classes('w-full items-center gap-2 no-wrap'):
            box = ui.input(placeholder=self.profile.placeholder).props('outlined dense').classes('grow').mark(f'{mark}-input')
            box.on('keydown.enter', lambda: self._send(box))
            ui.button(icon='send', on_click=lambda: self._send(box)).props('round dense color=primary').mark(f'{mark}-send')

    def _draw_history(self) -> None:
        if not self.thread:
            ui.label(self.profile.empty_hint).classes('text-sm text-gray-400')
        for turn in self.thread:
            with ui.chat_message(name='Tú' if turn['who'] == 'user' else 'Asistente', sent=turn['who'] == 'user').classes('w-full'):
                ui.label(turn['text']).style('white-space:pre-wrap')

    def _say(self, who: str, text: str) -> None:
        self.thread.append({'who': who, 'text': text})
        self.memory.append(self.thread[-1])
        self.refresh()

    async def _send(self, box) -> None:
        text = (box.value or '').strip()
        if not text:
            return
        box.value = ''
        with context.client:      # the panel may be drawn elsewhere while it answers
            self._say('user', text)
            self._say('assistant', await self._answer(text))

    async def _answer(self, text: str) -> str:
        profile, lowered = self.profile, text.lower()
        intent = next((i for i in profile.intents
                       if any(k in lowered for k in i.keywords) or (i.also_match and i.also_match(text))), None)
        try:
            if intent:
                return await intent.handler(text)
            if profile.fallback:
                return await profile.fallback(text, self.thread[:-1])
        except profile.catch as exc:
            return f'No pude: {exc}'
        return 'No tengo nada configurado para responder a esto todavía.'


KEEP_LAST = 20


def assistant_memory_button(memory: AssistantMemory, thread: list, on_change: Callable[[], None], *, mark: str) -> None:
    """The menu of what this conversation remembers. `thread` is what the page shows: compacting or clearing changes it
    too, and `on_change` draws it again."""
    stage = ui.element('div')       # what is asked lives out of the menu

    def keep(how_many: int) -> None:
        memory.trim(how_many)
        thread[:] = thread[-how_many:] if how_many else []
        on_change()

    def ask() -> None:
        with stage:
            confirm('¿Borrar todo lo hablado en esta conversación con el asistente? No se puede deshacer.', lambda: keep(0), 'Borrar')

    with ui.button(icon='more_vert').props('flat round dense').mark(mark):
        with ui.menu().classes('p-3'):
            with ui.row().classes('items-center gap-2 w-full no-wrap'):
                ui.label('Recordar esta conversación').classes('text-sm grow')
                switch = ui.switch(value=memory.remembers()).props('dense color=primary').mark('assistant-memory-toggle')
                switch.on_value_change(guard(lambda: memory.remember(bool(switch.value), thread)))
            with ui.row().classes('gap-1'):
                ui.button('Compactar', icon='compress', on_click=guard(lambda: keep(KEEP_LAST))) \
                    .props('flat dense size=sm no-caps').mark('assistant-memory-compact') \
                    .tooltip(f'Deja solo los últimos {KEEP_LAST} turnos')
                ui.button('Borrar', icon='delete_sweep', on_click=guard(ask)).props('flat dense size=sm no-caps color=negative') \
                    .mark('assistant-memory-clear').tooltip('Borra todo lo hablado en esta conversación')
