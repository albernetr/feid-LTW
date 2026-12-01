"""Assistant UI: history + input + optional extra content, and the menu of what the conversation remembers."""
from typing import Callable

from nicegui import ui

from ..feedback import confirm, guard
from ._types import AssistantMemory, AssistantProfile


def assistant_header(title: str, tooltip: str = '') -> None:
    with ui.row().classes('items-center gap-2'):
        ui.icon('smart_toy', color='primary')
        ui.label(title).classes('font-semibold')
        if tooltip:
            ui.icon('info', size='xs', color='grey').classes('cursor-help').tooltip(tooltip)


def assistant_panel(profile: AssistantProfile, *, thread: list, memory: AssistantMemory, candidates=None) -> None:
    """Callable more than once on the same page (one per physical mount: side/center/bottom) as long as `thread` and
    `memory` are the same objects on every mount, so they never diverge.

    - `candidates`: optional callable rendering page content between the history and the input."""

    @ui.refreshable
    def history_view():
        if not thread:
            ui.label(profile.empty_hint).classes('text-sm text-gray-400')
        for turn in thread:
            with ui.chat_message(name='Tú' if turn['who'] == 'user' else 'Asistente', sent=turn['who'] == 'user').classes('w-full'):
                ui.label(turn['text']).style('white-space:pre-wrap')
    history_view()
    if candidates:
        candidates()

    async def send(box):
        text = (box.value or '').strip()
        if not text:
            return
        box.value = ''
        thread.append({'who': 'user', 'text': text})
        memory.append(thread[-1])
        history_view.refresh()
        lowered = text.lower()
        try:
            intent = next((i for i in profile.intents
                           if any(k in lowered for k in i.keywords) or (i.also_match and i.also_match(text))), None)
            if intent:
                reply = await intent.handler(text)
            elif profile.fallback:
                reply = await profile.fallback(text, thread[:-1])
            else:
                reply = 'No tengo nada configurado para responder a esto todavía.'
        except profile.catch as exc:
            reply = f'No pude: {exc}'
        thread.append({'who': 'assistant', 'text': reply})
        memory.append(thread[-1])
        history_view.refresh()

    with ui.row().classes('w-full items-center gap-2'):
        box = ui.input(placeholder=profile.placeholder).props('outlined dense').classes('grow').mark(f'{profile.name}-assistant-input')
        box.on('keydown.enter', lambda: send(box))
        ui.button(icon='send', on_click=lambda: send(box)).props('round dense color=primary').mark(f'{profile.name}-assistant-send')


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
