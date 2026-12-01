"""How values read on screen."""
from __future__ import annotations

import datetime as dt
import json

from nicegui import ui


def local_time(value: str | dt.datetime | None) -> str:
    """A moment in the viewer's local time, to the second; '—' when there is none. Text that is not a date stays."""
    if not value:
        return '—'
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value)
        except ValueError:
            return value
    return value.astimezone().strftime('%Y-%m-%d %H:%M:%S')


def parse_value(text):
    """What a person typed in a value field: '5' -> 5, 'true' -> True, '"x"' -> 'x'; anything else stays text."""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def show_value(value) -> str:
    """A value in a field: text as it is, anything else as JSON."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def source_text(text: str, max_height: str) -> ui.label:
    """A text as it was written (Markdown, for instance). `ui.code` draws its content inside a Markdown block of its own,
    which the code blocks of that text would close."""
    return ui.label(text).classes('w-full text-xs font-mono bg-gray-100 rounded p-3') \
        .style(f'white-space:pre-wrap;overflow:auto;overflow-wrap:anywhere;max-height:{max_height}')
