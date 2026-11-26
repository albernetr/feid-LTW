"""Assistant UI: history + input + optional extra content, and the memory menu items to insert into a
`ui.menu()` the host page already opened."""
from nicegui import ui

from ._types import MemoryAdapter, AssistantProfile


def assistant_header(title: str, tooltip: str = '') -> None:
    with ui.row().classes('items-center gap-2'):
        ui.icon('smart_toy', color='primary')
        ui.label(title).classes('font-semibold')
        if tooltip:
            ui.icon('info', size='xs', color='grey').classes('cursor-help').tooltip(tooltip)


def assistant_panel(profile: AssistantProfile, *, thread: list, memory: MemoryAdapter, thread_key: str,
                     candidates=None) -> None:
    """Callable more than once on the same page (one per physical mount: side/center/bottom) as long as
    `thread`/`memory`/`thread_key` are the same objects on every mount, so they never diverge.

    - `candidates`: optional callable rendering page content between the history and the input."""

    @ui.refreshable
    def history_view():
        if not thread:
            ui.label(profile.empty_hint).classes('text-sm text-gray-400')
        for turn in thread:
            with ui.chat_message(name='Vos' if turn['who'] == 'user' else 'Asistente', sent=turn['who'] == 'user').classes('w-full'):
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
        if memory.is_enabled(thread_key):
            memory.append(thread_key, thread[-1])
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
        if memory.is_enabled(thread_key):
            memory.append(thread_key, thread[-1])
        history_view.refresh()

    with ui.row().classes('w-full items-center gap-2'):
        box = ui.input(placeholder=profile.placeholder).props('outlined dense').classes('grow').mark(f'{profile.name}-assistant-input')
        box.on('keydown.enter', lambda: send(box))
        ui.button(icon='send', on_click=lambda: send(box)).props('round dense color=primary').mark(f'{profile.name}-assistant-send')


def assistant_memory_menu_items(memory: MemoryAdapter, thread_key: str, on_change, *, default_enabled: bool = True) -> None:
    """To insert INSIDE a `with ui.menu():` the page already opened: a "remember" switch plus Compact/Clear,
    all on THIS thread. `on_change` belongs to the host page: it must resync its local `thread` (e.g.
    `thread[:] = memory.load(thread_key)`) and refresh whatever it needs."""
    with ui.row().classes('items-center gap-2 w-full no-wrap px-4 py-2'):
        ui.label('Recordar esta conversación').classes('text-sm grow')

        def on_toggle(e):
            # No on_change(): toggling does not change the thread content, and an unneeded refresh here leaves
            # stale input/button elements if the user was already typing.
            memory.set_enabled(thread_key, e.value)
        ui.switch(value=memory.is_enabled(thread_key, default_enabled), on_change=on_toggle).props('dense color=primary').mark('assistant-memory-toggle')

    with ui.row().classes('gap-1 px-4 pb-2'):
        def do_compact():
            memory.compact(thread_key)
            on_change()

        def do_clear():
            memory.clear(thread_key)
            on_change()
        ui.button('Compactar', icon='compress', on_click=do_compact).props('flat dense size=sm no-caps').mark('assistant-memory-compact') \
            .tooltip('Recorta este hilo a los últimos turnos')
        ui.button('Limpiar', icon='delete_sweep', on_click=do_clear).props('flat dense size=sm no-caps color=negative').mark('assistant-memory-clear') \
            .tooltip('Borra todo el historial de este hilo')
