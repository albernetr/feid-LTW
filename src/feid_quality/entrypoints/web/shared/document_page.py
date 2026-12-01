"""What the page of a requirement and the one of a test case show the same way: the states they go through, their record,
their versions and the document being written."""
from __future__ import annotations

import html

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, local_time
from feid_quality.entrypoints.web.design_system.components.documents import doc_typography, live_doc_html
from feid_quality.entrypoints.web.design_system.components.schema_form import placed_keys

from . import people

STATUS_LABELS = {'DRAFT': 'Borrador', 'IN_REVIEW': 'En revisión', 'APPROVED': 'Aprobado', 'ACTIVE': 'Activo',
                 'DEPRECATED': 'Obsoleto', 'ARCHIVED': 'Archivado'}
STATUS_TONES = {'DRAFT': 'neutral', 'IN_REVIEW': 'warning', 'APPROVED': 'positive', 'ACTIVE': 'primary',
                'DEPRECATED': 'attention', 'ARCHIVED': 'neutral'}
FREE_STATUSES = ('DRAFT', 'IN_REVIEW', 'ACTIVE', 'DEPRECATED')
PRIORITY_LABELS = {'CRITICAL': 'Crítica', 'HIGH': 'Alta', 'MEDIUM': 'Media', 'LOW': 'Baja'}
ORIGIN_LABELS = {'USER': 'persona', 'AGENT': 'agente', 'MIGRATION': 'migración'}
SHOWN_VERSIONS = 12
_STATUS_PREFIX = 'Estado: '


def status_badge(status: str):
    return badge(STATUS_LABELS.get(status, status), STATUS_TONES.get(status, 'neutral'))


def with_essentials(layout: dict | None, keys) -> dict:
    """A capture layout, or one with those fields when the schema has none: the essentials are always captured."""
    if (layout or {}).get('body'):
        return layout
    return {**(layout or {}), 'body': [{'id': 'essentials', 'kind': 'CONTAINER', 'attributes': {'label': 'General', 'icon': 'edit_note'},
                                        'children': [{'id': f'essential-{k}', 'kind': 'FIELD', 'children': [],
                                                      'attributes': {'field_key': k}} for k in keys]}]}


def places(layout: dict | None, key: str) -> bool:
    return key in placed_keys((layout or {}).get('body'))


def schema_lines(schema: dict, stored: dict | None, latest: int, kept: str) -> None:
    """`kept`: what keeps the version of the schema it was captured with."""
    ui.label(f'Esquema: {schema["name"]} · v{schema["version"]}').classes('text-xs text-gray-500')
    if stored and latest > stored['schema_version']:
        ui.label(f'El esquema ya va en la versión {latest}: {kept} conserva la versión con la que se capturó.') \
            .classes('text-xs text-amber-700')


def created_line(stored: dict) -> None:
    ui.label(f'Creado por {people.actor_name(stored["created_by"])} · {local_time(stored["created_at"])}') \
        .classes('text-xs text-gray-500')


def lifecycle_line(status: str) -> None:
    with ui.row().classes('items-center gap-1 flex-wrap'):
        for i, step in enumerate(('DRAFT', 'IN_REVIEW', 'APPROVED', 'ACTIVE', 'DEPRECATED')):
            if i:
                ui.icon('chevron_right').classes('text-gray-300')
            if step == status:
                status_badge(step)
            else:
                ui.label(STATUS_LABELS[step]).classes('text-xs text-gray-400')
    if status == 'ARCHIVED':
        ui.label('Archivado: ya no está vigente.').classes('text-xs text-gray-500')


def versions(history: list[dict]) -> None:
    if not history:
        ui.label('Sin versiones registradas.').classes('text-xs text-gray-400')
    for v in history[:SHOWN_VERSIONS]:
        with ui.row().classes('items-baseline gap-2 w-full no-wrap'):
            ui.label(f'v{v["version"]}').classes('text-xs font-mono w-8')
            with ui.column().classes('gap-0 grow min-w-0'):
                ui.label(_summary(v.get('change_summary'))).classes('text-xs')
                ui.label(f'{people.actor_name(v["created_by"])} · {ORIGIN_LABELS.get(v["origin"], v["origin"])} · '
                         f'{local_time(v["created_at"])}').classes('text-xs text-gray-400')
    if len(history) > SHOWN_VERSIONS:
        ui.label(f'… y {len(history) - SHOWN_VERSIONS} más').classes('text-xs text-gray-400')


def document(project_id: str, title: str, draft: dict, mark: str) -> None:
    """What is being written, as it reads. `draft`: the input of `representation.specification_reports.draft`."""
    written = session.invoke('representation.specification_reports.draft', draft, project_id=project_id)['html']
    heading = f'<h1>{html.escape(title)}</h1>' if title.strip() else ''
    with ui.column().classes('w-full gap-2').mark(mark):
        if heading or written:
            ui.html(live_doc_html(heading + written, doc_typography()[0]), sanitize=False).classes('w-full')
        if not written:
            ui.label('Escribe en los campos y aquí verás cómo queda el documento.').classes('text-sm text-gray-400')


def _summary(text: str | None) -> str:
    """A version's change summary in words (a transition records the status code)."""
    if text and text.startswith(_STATUS_PREFIX):
        code = text[len(_STATUS_PREFIX):]
        return f'{_STATUS_PREFIX}{STATUS_LABELS.get(code, code)}'
    return text or 'Cambio'
