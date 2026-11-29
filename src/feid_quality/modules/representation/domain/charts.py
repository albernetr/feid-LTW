"""Small SVG charts shared by the screens and the exported documents (moved from the v1 `reporting.py`, CR-2): daily
bars of passed/failed executions, and a strip of the latest outcomes. Pure functions that return markup."""
from __future__ import annotations

import html

STATUS_LABEL = {'passed': 'Pasó', 'failed': 'Falló', 'error': 'Error', 'cancelled': 'Cancelada', 'skipped': 'Omitido'}
STATUS_COLOR = {'passed': '#16a34a', 'failed': '#dc2626', 'error': '#d97706', 'cancelled': '#9ca3af', 'skipped': '#9ca3af'}


def trend_svg(trend: list[dict], width: int = 720, height: int = 150) -> str:
    """Daily bars: height = executions, green part = passed, red part = failed. `trend` rows: day, runs, passed, failed."""
    biggest = max([d['runs'] for d in trend] + [1])
    gap = 3
    bar = max(2, (width - gap * len(trend)) / max(len(trend), 1))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height + 22}" width="100%" role="img" '
             f'aria-label="Ejecuciones por día">']
    for i, day in enumerate(trend):
        x = i * (bar + gap)
        h_ok, h_bad = height * day['passed'] / biggest, height * day['failed'] / biggest
        label = f'{day["day"]}: {day["runs"]} ejecuciones, {day["passed"]} pasaron, {day["failed"]} fallaron'
        parts.append(f'<g><title>{html.escape(label)}</title><rect x="{x:.1f}" y="{height - h_ok - h_bad:.1f}" '
                     f'width="{bar:.1f}" height="{h_bad:.1f}" fill="#dc2626"/>'
                     f'<rect x="{x:.1f}" y="{height - h_ok:.1f}" width="{bar:.1f}" height="{h_ok:.1f}" fill="#16a34a"/>'
                     + ('<rect x="{:.1f}" y="{}" width="{:.1f}" height="2" fill="#d1d5db"/>'.format(x, height - 2, bar)
                        if not day['runs'] else '') + '</g>')
    step = max(1, len(trend) // 7)
    for i in range(0, len(trend), step):
        parts.append(f'<text x="{i * (bar + gap):.1f}" y="{height + 15}" font-size="10" fill="#6b7280">'
                     f'{html.escape(trend[i]["day"][5:])}</text>')
    parts.append('</svg>')
    return ''.join(parts)


def spark_svg(statuses: list[str], size: int = 10) -> str:
    """One cell per outcome (passed, failed, error…), oldest first."""
    if not statuses:
        return '<span style="color:#9ca3af">—</span>'
    cells = ''.join(f'<rect x="{i * (size + 2)}" y="0" width="{size}" height="{size + 4}" rx="2" '
                    f'fill="{STATUS_COLOR.get(s, "#9ca3af")}"><title>{STATUS_LABEL.get(s, s)}</title></rect>'
                    for i, s in enumerate(statuses))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{len(statuses) * (size + 2)}" height="{size + 4}" '
            f'role="img" aria-label="Últimas ejecuciones">{cells}</svg>')
