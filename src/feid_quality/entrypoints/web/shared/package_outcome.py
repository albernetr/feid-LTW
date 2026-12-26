"""What bringing a package in does or did: how many of each kind, and what to know about it."""
from __future__ import annotations

from nicegui import ui

DONE = {'new': 'nuevo(s)', 'replaced': 'reemplazado(s)', 'kept': 'sin cambios', 'skipped': 'omitido(s)'}


def counts(kind: dict) -> str:
    return ', '.join(f'{kind[k]} {label}' for k, label in DONE.items() if kind[k])


def totals(found: dict) -> str:
    return counts({k: sum(kind[k] for kind in found['kinds']) for k in DONE})


def changes(found: dict) -> bool:
    return any(k['new'] or k['replaced'] for k in found['kinds'])


def show(found: dict) -> None:
    if found['projects']:
        ui.label('Proyectos: ' + ', '.join(found['projects'])).classes('text-sm')
    with ui.element('div').classes('grid gap-x-6 gap-y-1 text-sm').style('grid-template-columns: auto auto 1fr'):
        for kind in found['kinds']:
            ui.label(kind['label'])
            ui.label(str(kind['total'])).classes('text-right')
            ui.label(counts(kind)).classes('text-gray-600')
    for warning in found['warnings']:
        with ui.row().classes('items-center gap-2 no-wrap'):
            ui.icon('warning', color='warning')
            ui.label(warning[:1].upper() + warning[1:]).classes('text-sm')
