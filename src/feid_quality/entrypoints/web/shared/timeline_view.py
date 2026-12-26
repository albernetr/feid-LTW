"""Where the time of a request went (WB-13), as a waterfall: one row per request sent (a followed redirect is
another), each phase a stretch of its bar — connecting (DNS + TCP), TLS, sending, waiting for the first byte and
downloading — with its milliseconds."""
from __future__ import annotations

from nicegui import ui

PHASES = (('connect', 'Conexión (DNS + TCP)', '#60a5fa'), ('tls', 'TLS', '#a78bfa'), ('send', 'Envío', '#34d399'),
          ('wait', 'Espera (primer byte)', '#fbbf24'), ('download', 'Descarga', '#f87171'))


def _ms(value: float) -> str:
    return f'{value:.1f} ms' if value < 1000 else f'{value / 1000:.2f} s'


def draw_timeline(rows: list[dict]) -> None:
    if not rows:
        ui.label('Sin tiempos: esta respuesta no los registró (llegó antes de que se midieran, o no hubo respuesta).') \
            .classes('text-sm text-gray-500')
        return
    longest = max((r.get('total_ms') or 0) for r in rows) or 1
    with ui.row().classes('items-center gap-3 flex-wrap text-xs text-gray-600').mark('timeline-legend'):
        for _, label, color in PHASES:
            with ui.row().classes('items-center gap-1 no-wrap'):
                ui.element('div').style(f'width:10px;height:10px;border-radius:2px;background:{color}')
                ui.label(label)
    for index, row in enumerate(rows):
        phases = row.get('phases') or {}
        with ui.column().classes('w-full gap-1 mt-2').mark('timeline-row'):
            with ui.row().classes('w-full items-center gap-2 no-wrap text-xs'):
                if len(rows) > 1:
                    ui.label(f'{index + 1}.').classes('text-gray-500')
                ui.label(f'{row.get("method", "")} {row.get("url", "")}').classes('font-mono truncate grow')
                if row.get('status'):
                    ui.label(str(row['status'])).classes('font-mono text-gray-600')
                ui.label(_ms(row.get('total_ms') or 0)).classes('font-medium')
            with ui.element('div').classes('w-full').style('display:flex;height:12px;background:var(--ltw-surface-soft);'
                                                            'border-radius:3px;overflow:hidden'):
                for key, label, color in PHASES:
                    if key in phases:
                        width = max(phases[key] / longest * 100, 0.5)
                        ui.element('div').style(f'flex:none;width:{width:.2f}%;height:100%;background:{color}') \
                            .tooltip(f'{label}: {_ms(phases[key])}')
            ui.label(' · '.join(f'{label} {_ms(phases[key])}' for key, label, _ in PHASES if key in phases)
                     + ('  (conexión reusada: sin conexión ni TLS propios)' if row.get('reused') else '')) \
                .classes('text-xs text-gray-500')
