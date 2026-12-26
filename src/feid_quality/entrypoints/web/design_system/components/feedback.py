"""User feedback: error toasts for handlers, confirmation dialogs and empty states."""
from typing import Callable, Optional

from nicegui import ui


def notify_on(client, message, **options) -> None:
    """`ui.notify` on a page resolved beforehand: after a refresh in the same handler, resolving the «current»
    client can fail silently. Without `client`, a plain notify."""
    if client is None:
        ui.notify(message, **options)
        return
    names = {'close_button': 'closeBtn', 'multi_line': 'multiLine'}
    payload = {names.get(k, k): v for k, v in options.items() if v is not None}
    payload['message'] = str(message)
    client.outbox.enqueue_message('notify', payload, client.id)


def guard(func):
    """Wraps a click handler so exceptions become a toast instead of a silent failure.

    The wrapper takes (*args, **kwargs), so NiceGUI cannot tell whether the handler expects the event and never
    passes it: a guarded handler must take no required parameters."""
    async def wrapper(*args, **kwargs):
        try:
            result = func(*args, **kwargs)
            if hasattr(result, '__await__'):
                result = await result
            return result
        except Exception as exc:
            ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
    return wrapper


def confirm(message: str, on_yes: Callable, confirm_label: str = 'Eliminar', *, phrase: Optional[str] = None) -> None:
    """One confirmation dialog for every case. With `phrase`, a higher-impact action: the user must type the
    phrase exactly before the action runs."""
    with ui.dialog() as dialog, ui.card():
        if phrase is None:
            ui.label(message)
            typed = None
        else:
            ui.label(message).classes('font-semibold text-red-700')
            ui.label(f'Escribe {phrase} para confirmar.').classes('text-sm text-gray-600')
            typed = ui.input(label='Confirmación').props('outlined dense').mark('confirm-phrase-input')
        with ui.row().classes('justify-end w-full' + ('' if phrase is None else ' gap-2')):
            ui.button('Cancelar', on_click=dialog.close).props('flat')

            async def accept():
                if typed is not None and typed.value != phrase:
                    ui.notify(f'Escribe exactamente {phrase} para confirmar.', type='warning')
                    return
                dialog.close()
                await guard(on_yes)()
            ui.button(confirm_label, on_click=accept, color='negative') \
                .mark('confirm-dialog-accept' if phrase is None else 'confirm-phrase-accept')
    dialog.open()


def empty_state(message: str, button: Optional[Callable[[], None]] = None) -> None:
    with ui.card().classes('w-full items-center py-8 bg-gray-50'):
        ui.icon('inbox', size='lg').classes('text-gray-400')
        ui.label(message).classes('text-gray-600')
        if button:
            button()
