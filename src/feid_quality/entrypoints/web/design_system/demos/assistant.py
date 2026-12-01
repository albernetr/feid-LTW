"""Live demo of the AI assistant chrome: a fixed route with a memory that lasts as long as the server. The application does not register it."""
from nicegui import ui

from feid_quality.entrypoints.web.design_system.components.assistant import (
    AssistantIntent, AssistantProfile, PageMemory, assistant_header, assistant_memory_button, assistant_panel)

_MEMORY = PageMemory()


async def _echo(text):
    return f'Dijiste: {text}'


async def _fallback(text, history):
    return f'No reconocí ninguna intención ahí: prueba «eco: algo». ({len(history)} turno(s) antes de este)'


_PROFILE = AssistantProfile(
    name='demo',
    placeholder='Escribe «eco algo» para probar una intención; cualquier otra cosa va a la respuesta libre',
    empty_hint='Escribe algo para empezar.',
    tooltip='Demostración del asistente: lo que recuerda se pierde al reiniciar.',
    intents=[AssistantIntent(keywords=('eco',), handler=_echo)],
    fallback=_fallback,
)


@ui.page('/assistant/demo')
def assistant_demo():
    thread = _MEMORY.load()

    @ui.refreshable
    def panel():
        assistant_header('Asistente de IA', _PROFILE.tooltip)
        assistant_panel(_PROFILE, thread=thread, memory=_MEMORY)

    with ui.column().classes('w-full p-4 gap-4').style('max-width:640px'):
        with ui.row().classes('items-center justify-between w-full'):
            ui.label('Demo de Asistente').classes('text-2xl font-semibold')
            assistant_memory_button(_MEMORY, thread, panel.refresh, mark='demo-assistant-menu')
        with ui.card().classes('w-full'):
            panel()


@ui.page('/assistant/demo-reset')
def assistant_demo_reset():
    """So a test can leave the demo as it was."""
    _MEMORY.trim(0)
    _MEMORY.remember(True, [])
    ui.label('Memoria de la demo reiniciada').mark('demo-assistant-reset-done')
