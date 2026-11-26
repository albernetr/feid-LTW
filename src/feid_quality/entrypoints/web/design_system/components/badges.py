"""One badge for every state shown as a chip (run status, HTTP code, method...). The caller decides the text
and the tone; the mapping from a business state to a tone belongs to the caller, not here."""
from nicegui import ui

from ..tokens import tone_color


def badge(text: str, tone: str = 'neutral', *, classes: str = ''):
    element = ui.badge(text, color=tone_color(tone))
    if classes:
        element.classes(classes)
    return element
