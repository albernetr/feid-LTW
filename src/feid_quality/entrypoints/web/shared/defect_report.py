"""«Reportar defecto» (E6.4a), opened from an execution's detail, the bench and the defects screen: what is wrong, how
bad, and the evidence (an ltw.failure/1) that goes with it. If the same test already has open defects they are shown
first — it may be one of them."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, guard

ROUTE = '/defects'
STATUS_LABELS = {'DETECTED': 'Detectado', 'CONFIRMED': 'Confirmado', 'DISPATCHED': 'Entregado', 'RESOLVED': 'Corregido',
                 'CLOSED': 'Cerrado', 'REJECTED': 'Rechazado', 'DUPLICATE': 'Duplicado'}
STATUS_TONES = {'DETECTED': 'warning', 'CONFIRMED': 'negative', 'DISPATCHED': 'primary', 'RESOLVED': 'accent',
                'CLOSED': 'positive', 'REJECTED': 'neutral', 'DUPLICATE': 'neutral'}
SEVERITY_LABELS = {'CRITICAL': 'Crítica', 'HIGH': 'Alta', 'MEDIUM': 'Media', 'LOW': 'Baja'}
PRIORITY_LABELS = {'CRITICAL': 'Crítica', 'HIGH': 'Alta', 'MEDIUM': 'Media', 'LOW': 'Baja'}


def status_badge(status):
    return badge(STATUS_LABELS.get(status, status), STATUS_TONES.get(status, 'neutral'), classes='text-xs')


def _invoke(capability, payload=None, project_id=None):
    return session.invoke(capability, payload, project_id=project_id)


def report_dialog(*, project_id: str, title: str = '', failure_brief: dict | None = None,
                  detection: dict | None = None, on_reported=None) -> None:
    detection = dict(detection or {})
    open_same = []
    if detection.get('implementation_id'):
        open_same = _invoke('defects.list', {'open_only': True, 'implementation_id': detection['implementation_id']},
                            project_id)['defects']
    with ui.dialog() as dialog, ui.card().classes('w-[560px] max-w-full'):
        ui.label('Reportar defecto').classes('text-lg font-semibold')
        if failure_brief:
            ui.label(f'Con la evidencia del fallo: {failure_brief.get("title") or ""}').classes('text-xs text-gray-500')
        if open_same:
            with ui.card().props('flat bordered').classes('w-full bg-amber-50'):
                ui.label('Esta prueba ya tiene defectos abiertos: ¿es uno de estos?').classes('text-sm font-medium')
                for d in open_same[:5]:
                    with ui.row().classes('items-center gap-2 no-wrap'):
                        status_badge(d['status'])
                        ui.link(f'{d["code"] or ""} {d["title"]}'.strip(), f'{ROUTE}/view?id={d["id"]}') \
                            .classes('text-sm').mark('defect-similar')
        name = ui.input('Qué está mal', value=title).props('outlined dense autofocus').classes('w-full') \
            .mark('defect-report-title')
        with ui.row().classes('w-full gap-2 no-wrap'):
            severity = ui.select(SEVERITY_LABELS, value='MEDIUM', label='Severidad').props('outlined dense') \
                .classes('grow').mark('defect-report-severity')
            priority = ui.select(PRIORITY_LABELS, value='MEDIUM', label='Prioridad').props('outlined dense').classes('grow')
        description = ui.textarea('Descripción (opcional)').props('outlined dense autogrow').classes('w-full')

        def report():
            created = _invoke('defects.report', {
                'title': (name.value or '').strip(), 'severity': severity.value, 'priority': priority.value,
                'description': description.value or '', 'failure_brief': failure_brief or {},
                'detection': {k: v for k, v in detection.items() if v}}, project_id)['defect']
            dialog.close()
            if on_reported:
                on_reported(created)
            else:
                ui.notify(f'Defecto {created["code"]} reportado', type='positive')
                ui.navigate.to(f'{ROUTE}/view?id={created["id"]}')
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Reportar', icon='bug_report', on_click=guard(report)).props('color=negative') \
                .mark('defect-report-confirm')
    dialog.open()
