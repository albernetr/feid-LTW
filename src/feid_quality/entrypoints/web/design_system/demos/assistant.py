"""Live demo of the AI assistant chrome: a fixed route with a memory that lasts as long as the server. The application does not register it."""
from nicegui import ui

from feid_quality.entrypoints.web.design_system.components.assistant import (
    AssistantChat, AssistantIntent, AssistantProfile, PageMemory)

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
    with ui.column().classes('w-full p-4 gap-4').style('max-width:640px'):
        ui.label('Demo de Asistente').classes('text-2xl font-semibold')
        with ui.card().classes('w-full'):
            AssistantChat(_PROFILE, thread=_MEMORY.load(), memory=_MEMORY).draw()


@ui.page('/assistant/demo-reset')
def assistant_demo_reset():
    """So a test can leave the demo as it was."""
    _MEMORY.trim(0)
    _MEMORY.remember(True, [])
    ui.label('Memoria de la demo reiniciada').mark('demo-assistant-reset-done')
