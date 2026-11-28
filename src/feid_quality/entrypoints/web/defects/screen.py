"""The defects screen (E6.4a): the project's defects and one defect's page — its content (the core fields and those of
its schema, drawn with `schema_form`), the evidence frozen when it was reported, its lifecycle, the verifications
(running the detecting test again) and its versions. `report_dialog` is what the workbench and an execution's detail
open to report one. Since E6.4b a defect is dispatched to the project's tracker (Azure DevOps, Jira): a preview of
what leaves, the evidence only if the policy allows it, its external state read back (when the page opens and on
demand) and, after verifying, closing or reactivating it there. Talks only to capabilities (R4); the v1 engines come
from the host."""
from __future__ import annotations

import base64
import copy
import datetime as dt
import json

from nicegui import run, ui

from feid_quality.entrypoints.web.design_system.components import badge, confirm, empty_state, guard
from feid_quality.entrypoints.web.design_system.components.schema_form import declared_values, schema_form

from .host import host

ROUTE = '/defects'
STATUS_LABELS = {'DETECTED': 'Detectado', 'CONFIRMED': 'Confirmado', 'DISPATCHED': 'Entregado', 'RESOLVED': 'Corregido',
                 'CLOSED': 'Cerrado', 'REJECTED': 'Rechazado', 'DUPLICATE': 'Duplicado'}
STATUS_TONES = {'DETECTED': 'warning', 'CONFIRMED': 'negative', 'DISPATCHED': 'primary', 'RESOLVED': 'accent',
                'CLOSED': 'positive', 'REJECTED': 'neutral', 'DUPLICATE': 'neutral'}
SEVERITY_LABELS = {'CRITICAL': 'Crítica', 'HIGH': 'Alta', 'MEDIUM': 'Media', 'LOW': 'Baja'}
SEVERITY_TONES = {'CRITICAL': 'negative', 'HIGH': 'attention', 'MEDIUM': 'warning', 'LOW': 'neutral'}
PRIORITY_LABELS = {'CRITICAL': 'Crítica', 'HIGH': 'Alta', 'MEDIUM': 'Media', 'LOW': 'Baja'}
DETECTION_LABELS = {'EXECUTION': 'En una ejecución (contó)', 'EXPLORATION': 'Explorando en el banco (no contó)',
                    'MANUAL': 'A mano'}
FILTERS = {'open': 'Abiertos', 'all': 'Todos', **STATUS_LABELS}
EXPORTS = (('json', 'ltw.failure/1 (JSON)', 'data_object'), ('md', 'Markdown', 'code'), ('html', 'HTML', 'language'),
           ('pdf', 'PDF', 'picture_as_pdf'), ('docx', 'Word', 'description'))


def _invoke(capability, payload=None, project_id=None):
    return host().invoke(capability, payload, project_id=project_id)


def _when(value):
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    return value.astimezone().strftime('%d/%m/%Y %H:%M') if value else '—'


def status_badge(status):
    return badge(STATUS_LABELS.get(status, status), STATUS_TONES.get(status, 'neutral'), classes='text-xs')


def severity_badge(severity):
    return badge(SEVERITY_LABELS.get(severity, severity), SEVERITY_TONES.get(severity, 'neutral'), classes='text-xs')


# --------------------------------------------------------------------------- report

def report_dialog(*, project_id: str, title: str = '', failure_brief: dict | None = None,
                  detection: dict | None = None, on_reported=None) -> None:
    """«Reportar defecto»: what is wrong, how bad, and the evidence that goes with it. If the same test already has
    open defects they are shown first — it may be one of them."""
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


# --------------------------------------------------------------------------- list

def defects_list(status: str = 'open'):
    with host().frame('Defectos', ROUTE, doc_style=True):
        if not host().require_project():
            return
        pid = host().active_project_id()
        state = {'filter': status if status in FILTERS else 'open', 'severity': None, 'query': ''}
        ui.label('Lo que falló y hay que corregir: con su evidencia, su ciclo y su verificación re-ejecutando la '
                 'prueba que lo detectó.').classes('text-sm text-gray-500')
        with ui.row().classes('w-full items-center gap-2'):
            ui.select(FILTERS, value=state['filter'], label='Estado').props('outlined dense').classes('w-44') \
                .on_value_change(lambda e: (state.__setitem__('filter', e.value), table.refresh())).mark('defects-filter')
            ui.select({None: 'Todas', **SEVERITY_LABELS}, value=None, label='Severidad').props('outlined dense') \
                .classes('w-36').on_value_change(lambda e: (state.__setitem__('severity', e.value), table.refresh()))
            ui.input(placeholder='Buscar por código o título').props('outlined dense clearable').classes('grow') \
                .on_value_change(lambda e: (state.__setitem__('query', (e.value or '').lower()), table.refresh()))
            ui.button('Reportar a mano', icon='add', on_click=lambda: report_dialog(project_id=pid)) \
                .props('outline no-caps color=negative').mark('defects-new')

        @ui.refreshable
        def table():
            payload = {'open_only': True} if state['filter'] == 'open' else \
                ({} if state['filter'] == 'all' else {'statuses': [state['filter']]})
            found = [d for d in _invoke('defects.list', payload, pid)['defects']
                     if (not state['severity'] or d['severity'] == state['severity'])
                     and (not state['query'] or state['query'] in f'{d["code"] or ""} {d["title"]}'.lower())]
            if not found:
                empty_state('No hay defectos con ese filtro. Se reportan desde una ejecución que falló, desde el banco '
                            'de trabajo o a mano.')
                return
            tests = {i['id']: i['title'] for i in _invoke('materialization.implementations.list', {}, pid)['implementations']}
            for d in found:
                row = ui.row().classes('w-full items-center gap-3 no-wrap px-2 py-2 rounded cursor-pointer '
                                       'hover:bg-gray-50 border-b').mark('defects-row')
                row.on('click', lambda _, i=d['id']: ui.navigate.to(f'{ROUTE}/view?id={i}'))
                with row:
                    ui.label(d['code'] or '—').classes('font-mono text-sm w-20 shrink-0')
                    with ui.column().classes('gap-0 grow').style('min-width:0'):
                        ui.label(d['title']).classes('text-sm font-medium truncate')
                        test = tests.get((d['detection'] or {}).get('implementation_id'))
                        ui.label(f'{DETECTION_LABELS.get(d["detection"].get("kind"), "")}'
                                 + (f' · {test}' if test else '') + f' · {_when(d["created_at"])}') \
                            .classes('text-xs text-gray-500 truncate')
                    severity_badge(d['severity'])
                    status_badge(d['status'])
        table()


# --------------------------------------------------------------------------- one defect

def defect_view(defect_id: str = ''):
    with host().frame('Defecto', ROUTE, doc_style=True):
        if not host().require_project():
            return
        pid = host().active_project_id()
        try:
            _invoke('defects.get', {'defect_id': defect_id}, pid)
        except ValueError:
            empty_state('Ese defecto no existe en el proyecto activo.')
            ui.link('← Volver a los defectos', ROUTE)
            return

        @ui.refreshable
        def page():
            _page(pid, _invoke('defects.get', {'defect_id': defect_id}, pid)['defect'], page.refresh)
        page()


def _page(pid, d, reload):
    ui.link('← Defectos', ROUTE).classes('text-sm')
    with ui.row().classes('w-full items-center gap-2 no-wrap'):
        ui.label(d['code'] or '').classes('font-mono text-lg text-gray-500')
        ui.label(d['title']).classes('text-xl font-semibold grow').mark('defect-title')
        severity_badge(d['severity'])
        status_badge(d['status']).mark('defect-status')
    if d['status_note']:
        ui.label(d['status_note']).classes('text-sm text-gray-600').mark('defect-status-note')
    dispatch = _current_dispatch(pid, d)
    if dispatch:
        _dispatch_line(pid, d, dispatch, reload)
    if d['duplicate_of_id']:
        original = _invoke('defects.get', {'defect_id': d['duplicate_of_id']}, pid)['defect']
        ui.link(f'Duplicado de {original["code"]} {original["title"]}', f'{ROUTE}/view?id={original["id"]}') \
            .classes('text-sm')
    _actions(pid, d, reload)
    with ui.tabs().props('dense no-caps align=left').classes('w-full mt-2') as tabs:
        for key, label in (('detail', 'Detalle'), ('evidence', 'Evidencia'), ('verifications', 'Verificaciones'),
                           ('history', 'Historial')):
            ui.tab(key, label).mark(f'defect-tab-{key}')
    with ui.tab_panels(tabs, value='detail').classes('w-full'):
        with ui.tab_panel('detail'):
            _detail(pid, d, reload)
        with ui.tab_panel('evidence'):
            _evidence(pid, d)
        with ui.tab_panel('verifications'):
            _verifications(pid, d)
        with ui.tab_panel('history'):
            _history(pid, d)


def _note_dialog(title, label, action, *, required=False):
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label(title).classes('text-lg font-semibold')
        note = ui.textarea(label).props('outlined dense autogrow autofocus').classes('w-full').mark('defect-note')

        def go():
            if required and not (note.value or '').strip():
                raise ValueError('Escribe el motivo')
            action(note.value or '')
            dialog.close()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Aceptar', on_click=guard(go)).props('color=primary').mark('defect-note-ok')
    dialog.open()


def _actions(pid, d, reload):
    status = d['status']

    def move(capability, note=''):
        moved = _invoke(capability, {'defect_id': d['id'], 'note': note}, pid)['defect']
        ui.notify(f'{moved["code"]}: {STATUS_LABELS[moved["status"]].lower()}', type='positive')
        reload()

    def duplicate_dialog():
        others = [x for x in _invoke('defects.list', {}, pid)['defects']
                  if x['id'] != d['id'] and x['status'] != 'DUPLICATE']
        with ui.dialog() as dialog, ui.card().classes('w-[480px] max-w-full'):
            ui.label('¿Duplicado de cuál?').classes('text-lg font-semibold')
            original = ui.select({x['id']: f'{x["code"] or ""} {x["title"]}'.strip() for x in others}, label='Defecto original',
                                 with_input=True).props('outlined dense').classes('w-full').mark('defect-original')

            def mark():
                if not original.value:
                    raise ValueError('Elige el defecto original')
                _invoke('defects.mark_duplicate', {'defect_id': d['id'], 'original_id': original.value}, pid)
                dialog.close()
                ui.notify('Marcado como duplicado', type='positive')
                reload()
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                ui.button('Marcar', on_click=guard(mark)).props('color=primary')
        dialog.open()

    with ui.row().classes('gap-2 mt-2'):
        if status == 'DETECTED':
            ui.button('Confirmar', icon='check', on_click=guard(lambda: move('defects.confirm'))) \
                .props('color=negative no-caps').mark('defect-confirm')
        if status in ('DETECTED', 'CONFIRMED', 'DISPATCHED'):
            ui.button('Marcar corregido', icon='build', on_click=lambda: _note_dialog(
                'Marcar corregido', 'Qué se corrigió o dónde (versión, PR…)', lambda n: move('defects.resolve', n))) \
                .props('outline no-caps').mark('defect-resolve')
        if status in ('DETECTED', 'CONFIRMED'):
            ui.button('Rechazar', icon='block', on_click=lambda: _note_dialog(
                'Rechazar el defecto', 'Por qué no es un defecto', lambda n: move('defects.reject', n), required=True)) \
                .props('flat no-caps').mark('defect-reject')
            ui.button('Duplicado de…', icon='content_copy', on_click=duplicate_dialog).props('flat no-caps') \
                .mark('defect-duplicate')
        if status in ('DETECTED', 'CONFIRMED'):
            ui.button('Entregar', icon='send', on_click=guard(lambda: _dispatch_dialog(pid, d, reload))) \
                .props('outline no-caps color=primary').mark('defect-dispatch') \
                .tooltip('Crear el work item o el issue en el gestor del proyecto (o vincularlo a uno existente)')
        if d['open'] and d['detection'].get('implementation_id'):
            ui.button('Verificar', icon='replay', on_click=guard(lambda: _verify(pid, d, reload))) \
                .props('color=positive no-caps' if status == 'RESOLVED' else 'outline color=positive no-caps') \
                .tooltip('Ejecuta otra vez la prueba que lo detectó: si pasa, el defecto se cierra').mark('defect-verify')
        if status in ('RESOLVED', 'CLOSED', 'REJECTED', 'DUPLICATE'):
            ui.button('Reabrir', icon='restart_alt', on_click=lambda: _note_dialog(
                'Reabrir el defecto', 'Por qué se reabre', lambda n: move('defects.reopen', n))) \
                .props('flat no-caps').mark('defect-reopen')
        ui.space()
        with ui.button('Exportar', icon='download').props('flat no-caps').mark('defect-export'):
            with ui.menu():
                for fmt, label, icon in EXPORTS:
                    ui.menu_item(label, on_click=lambda _, f=fmt: guard(lambda: _export(pid, d, f))()) \
                        .mark(f'defect-export-{fmt}')


async def _verify(pid, d, reload):
    detection = d['detection']
    with ui.dialog().props('persistent') as busy, ui.card():
        ui.spinner(size='lg')
        ui.label('Ejecutando otra vez la prueba que lo detectó…')
    busy.open()
    try:
        ran = await run.io_bound(host().rerun, detection['implementation_id'], detection.get('environment_id'),
                                 host().actor_id())
    finally:
        busy.close()
    verified = _invoke('defects.record_verification', {'defect_id': d['id'], 'execution_id': ran['execution_id']},
                       pid)['defect']
    passed = verified['status'] == 'CLOSED'
    ui.notify('La prueba pasó: el defecto queda cerrado' if passed else
              'La prueba sigue fallando: el defecto sigue abierto', type='positive' if passed else 'warning')
    dispatch = _current_dispatch(pid, verified)
    if dispatch:
        _notify_dialog(pid, verified, dispatch, passed, reload)
    else:
        reload()


def _download(content: bytes, filename: str):
    ui.download(content, filename)
    ui.notify(f'Exportado: {filename}', type='positive')


async def _export(pid, d, fmt):
    if fmt in ('json', 'md'):
        out = _invoke('defects.export', {'defect_id': d['id'], 'format': fmt}, pid)
        _download(out['content'].encode('utf-8'), out['filename'])
        return
    out = await run.io_bound(host().export_document, d, fmt)
    _download(base64.b64decode(out['content_base64']), out['filename'])


def _detail(pid, d, reload):
    loaded = _invoke('representation.schemas.get', {'key': d['schema_ref'], 'version': d['schema_version']}, pid)
    schema = loaded['field_schema']
    state = {'title': d['title'], 'severity': d['severity'], 'priority': d['priority'], 'description': d['description'],
             'attributes': copy.deepcopy(d['attributes'])}

    def slot_title(attributes):
        ui.input(attributes.get('label') or 'Título', value=state['title']).props('outlined dense').classes('w-full') \
            .mark('defect-edit-title').on_value_change(lambda e: state.__setitem__('title', e.value))

    def slot_severity(attributes):
        ui.select(SEVERITY_LABELS, value=state['severity'], label=attributes.get('label') or 'Severidad') \
            .props('outlined dense').classes('w-full').mark('defect-edit-severity') \
            .on_value_change(lambda e: state.__setitem__('severity', e.value))

    def slot_priority(attributes):
        ui.select(PRIORITY_LABELS, value=state['priority'], label=attributes.get('label') or 'Prioridad') \
            .props('outlined dense').classes('w-full').on_value_change(lambda e: state.__setitem__('priority', e.value))

    def slot_description(attributes):
        ui.textarea(attributes.get('label') or 'Descripción', value=state['description']) \
            .props('outlined dense autogrow').classes('w-full') \
            .on_value_change(lambda e: state.__setitem__('description', e.value))

    schema_form(schema.get('capture_layout') or {}, schema.get('fields') or [], state['attributes'],
                slots={'title': slot_title, 'severity': slot_severity, 'priority': slot_priority,
                       'description': slot_description})

    def save():
        _invoke('defects.update', {'defect_id': d['id'], 'title': state['title'], 'severity': state['severity'],
                                   'priority': state['priority'], 'description': state['description'] or '',
                                   'attributes': declared_values(schema.get('fields') or [], state['attributes'])}, pid)
        ui.notify('Defecto guardado', type='positive')
        reload()
    ui.button('Guardar', icon='save', on_click=guard(save)).props('color=primary no-caps').classes('mt-2') \
        .mark('defect-save')


def _evidence(pid, d):
    detection, brief = d['detection'], d['failure_brief'] or {}
    rows = [('Dónde', DETECTION_LABELS.get(detection.get('kind'), '—')), ('Cuándo', _when(detection.get('at')))]
    if detection.get('environment_id'):
        rows.append(('Ambiente', host().environments(pid).get(detection['environment_id'], detection['environment_id'])))
    for label, value in rows:
        with ui.row().classes('gap-2'):
            ui.label(label).classes('text-sm text-gray-500 w-24')
            ui.label(value).classes('text-sm')
    with ui.row().classes('gap-2 mt-1'):
        if detection.get('implementation_id'):
            ui.button('Abrir la prueba en el banco', icon='open_in_new',
                      on_click=lambda: ui.navigate.to(f'/workbench?item={detection["implementation_id"]}')) \
                .props('flat dense no-caps').mark('defect-open-test')
        if detection.get('execution_id'):
            ui.button('Ver la ejecución', icon='fact_check',
                      on_click=guard(lambda: host().show_execution(detection['execution_id']))) \
                .props('flat dense no-caps').mark('defect-open-execution')
    if not brief:
        ui.label('Reportado a mano, sin evidencia de una ejecución.').classes('text-sm text-gray-500 mt-2')
        return
    ui.separator().classes('my-2')
    ui.label(brief.get('title') or '').classes('font-medium')
    diagnosis = brief.get('diagnosis') or {}
    if diagnosis.get('category'):
        ui.label(f'Diagnóstico: {diagnosis["category"]}').classes('text-sm text-gray-600')
        for hint in diagnosis.get('hints') or []:
            ui.label(f'• {hint}').classes('text-sm text-gray-600')
    for failed in (brief.get('expected') or {}).get('failed') or []:
        ui.label(f'✗ {failed.get("assertion")} → {json.dumps(failed.get("actual"), ensure_ascii=False)[:200]}') \
            .classes('text-sm text-red-700')
    request, response = brief.get('request') or {}, brief.get('response') or {}
    if request:
        ui.label('Petición').classes('text-sm font-medium mt-2')
        ui.code(f'{request.get("method")} {request.get("url")}\n'
                + json.dumps({k: request.get(k) for k in ('headers', 'query', 'body') if request.get(k)},
                             indent=2, ensure_ascii=False), language='json').classes('w-full')
    if response:
        ui.label(f'Respuesta · HTTP {response.get("status") or "—"} · {response.get("duration_ms") or "—"} ms') \
            .classes('text-sm font-medium mt-2')
        ui.code(str(response.get('body') or '')[:6000] or '(vacía)', language='json').classes('w-full')
    if brief.get('error'):
        ui.label(f'Error: {brief["error"]}').classes('text-sm text-red-700')
    if brief.get('brief_markdown'):
        with ui.expansion('Brief para un agente', icon='smart_toy').classes('w-full border rounded mt-2'):
            ui.button('Copiar', icon='content_copy', on_click=lambda: (
                ui.clipboard.write(brief['brief_markdown']), ui.notify('Brief copiado', type='positive'))) \
                .props('flat dense no-caps')
            ui.markdown(brief['brief_markdown']).classes('w-full text-sm')


def _verifications(pid, d):
    if not d['detection'].get('implementation_id'):
        ui.label('Este defecto no sabe qué prueba lo detectó: se cierra a mano, no re-ejecutando.') \
            .classes('text-sm text-gray-500')
    if not d['verifications']:
        ui.label('Todavía no se verificó. «Verificar» ejecuta otra vez la prueba que lo detectó; esa ejecución cuenta.') \
            .classes('text-sm text-gray-500')
    for v in reversed(d['verifications']):
        with ui.row().classes('items-center gap-2 no-wrap').mark('defect-verification'):
            ui.icon('check_circle' if v['passed'] else 'cancel', color='positive' if v['passed'] else 'negative')
            ui.label(f'{"Pasó" if v["passed"] else "Falló"} · {_when(v["at"])} · {host().actor_name(v["by"])}') \
                .classes('text-sm')
            ui.button('Ver la ejecución', on_click=lambda _, e=v['execution_id']: guard(
                lambda: host().show_execution(e))()).props('flat dense size=sm no-caps')


def _history(pid, d):
    versions = _invoke('defects.history', {'defect_id': d['id']}, pid)['versions']
    for v in versions:
        with ui.row().classes('items-center gap-2 no-wrap').mark('defect-version'):
            ui.label(f'v{v["version"]}').classes('font-mono text-sm w-10')
            if v.get('status'):
                status_badge(v['status'])
            ui.label(v.get('change_summary') or 'Cambio').classes('text-sm grow')
            ui.label(f'{host().actor_name(v["created_by"])} · {_when(v["created_at"])}').classes('text-xs text-gray-500')


# --------------------------------------------------------------------------- dispatch (E6.4b)

_SYNCED = {}   # defect id -> when its external state was last read automatically (once per page view is enough)


def _current_dispatch(pid, d):
    found = [x for x in _invoke('defects.dispatches', {'defect_id': d['id']}, pid)['dispatches']
             if x['status'] in ('SENT', 'SYNCED')]
    return found[-1] if found else None


def _dispatch_line(pid, d, dispatch, reload):
    with ui.row().classes('items-center gap-2 mt-1').mark('defect-external'):
        ui.icon('hub', color='primary', size='sm')
        ui.link(f'{dispatch["connector_name"]} · {dispatch["external_id"]}', dispatch['external_url'] or '#',
                new_tab=True).classes('text-sm').mark('defect-external-link')
        if dispatch['external_status']:
            badge(dispatch['external_status'], 'positive' if dispatch['fixed_outside'] else 'neutral', classes='text-xs') \
                .mark('defect-external-status')
        if dispatch['last_synced_at']:
            ui.label(f'leído {_when(dispatch["last_synced_at"])}').classes('text-xs text-gray-500')

        async def sync(quiet=False):
            out = await run.io_bound(host().run_blocking('defects.sync', {'defect_id': d['id']}, project_id=pid))
            _SYNCED[d['id']] = dt.datetime.now()
            if not out['ok']:
                if not quiet:
                    ui.notify(out['message'], type='warning', multi_line=True)
                return
            if out['changed']:
                ui.notify('El gestor lo da por corregido: verifícalo en LTW', type='positive')
            elif not quiet:
                ui.notify(out['message'], type='info')
            if out['changed'] or not quiet:
                reload()
        ui.button('Actualizar estado', icon='sync', on_click=guard(sync)).props('flat dense no-caps') \
            .mark('defect-sync')
    last = _SYNCED.get(d['id'])
    if d['open'] and (last is None or (dt.datetime.now() - last).total_seconds() > 60):
        _SYNCED[d['id']] = dt.datetime.now()
        ui.timer(0.2, lambda: guard(lambda: sync(quiet=True))(), once=True)


def _dispatch_dialog(pid, d, reload):
    try:
        preview = _invoke('defects.dispatch_preview', {'defect_id': d['id']}, pid)
    except ValueError as exc:
        with ui.dialog() as dialog, ui.card().classes('w-96'):
            ui.label('No hay a dónde entregarlo').classes('text-lg font-semibold')
            ui.label(str(exc)).classes('text-sm')
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('Cerrar', on_click=dialog.close).props('flat')
                ui.button('Ir a Integraciones', on_click=lambda: ui.navigate.to('/integrations')).props('color=primary')
        dialog.open()
        return
    with ui.dialog() as dialog, ui.card().classes('w-[640px] max-w-full'):
        ui.label(f'Entregar a {preview["connector_name"]}').classes('text-lg font-semibold')
        ui.label(f'{preview["target"]} · {preview["work_item_type"]}').classes('text-sm text-gray-500')
        mode = ui.radio({'create': 'Crear un work item nuevo', 'link': 'Vincular a uno que ya existe'}, value='create') \
            .props('inline dense').mark('dispatch-mode')
        existing = ui.input('Número del work item o clave del issue').props('outlined dense').classes('w-full') \
            .mark('dispatch-existing')
        existing.bind_visibility_from(mode, 'value', backward=lambda v: v == 'link')
        ui.label('Lo que sale').classes('text-sm font-medium mt-2')
        ui.label(preview['title']).classes('text-sm font-medium')
        ui.code(preview['text'], language='markdown').classes('w-full').style('max-height:240px;overflow:auto') \
            .mark('dispatch-preview')
        evidence = ui.checkbox('Adjuntar la evidencia (PDF y ltw.failure/1)', value=preview['evidence_allowed']) \
            .mark('dispatch-evidence')
        if not preview['evidence_allowed']:
            evidence.set_enabled(False)
            ui.label('La política no deja salir la evidencia hacia este gestor (se configura en Integraciones).') \
                .classes('text-xs text-amber-700')

        async def send():
            if mode.value == 'link' and not (existing.value or '').strip():
                raise ValueError('Indica el work item o el issue al que se vincula')
            attachments = []
            if evidence.value and preview['evidence_allowed'] and d['failure_brief']:
                pdf = await run.io_bound(host().export_document, d, 'pdf')
                attachments.append({'filename': pdf['filename'], 'media_type': 'application/pdf',
                                    'content_base64': pdf['content_base64']})
            payload = {'defect_id': d['id'], 'include_evidence': bool(evidence.value), 'attachments': attachments}
            if mode.value == 'link':
                payload['existing_id'] = existing.value.strip()
            out = await run.io_bound(host().run_blocking('defects.dispatch', payload, project_id=pid))
            dialog.close()
            ui.notify(out['message'], type='positive' if out['ok'] else 'negative', multi_line=True)
            reload()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Entregar', icon='send', on_click=guard(send)).props('color=primary').mark('dispatch-send')
    dialog.open()


def _notify_dialog(pid, d, dispatch, passed, reload):
    """After verifying a dispatched defect: close the item there (it passed) or reactivate it (it still fails)."""
    where = f'{dispatch["external_id"]} en {dispatch["connector_name"]}'
    with ui.dialog() as dialog, ui.card().classes('w-[440px] max-w-full'):
        ui.label('¿Actualizar también el gestor?').classes('text-lg font-semibold')
        ui.label(f'La verificación pasó: ¿cerrar {where} con un comentario?' if passed else
                 f'La verificación falló: ¿reactivar {where} con un comentario y la nueva ejecución?') \
            .classes('text-sm')

        async def go():
            out = await run.io_bound(host().run_blocking('defects.notify_tracker', {
                'defect_id': d['id'], 'action': 'close' if passed else 'reactivate'}, project_id=pid))
            dialog.close()
            ui.notify(out['message'], type='positive' if out['ok'] else 'negative', multi_line=True)
            reload()

        def skip():
            dialog.close()
            reload()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('No, solo en LTW', on_click=skip).props('flat').mark('notify-skip')
            ui.button('Cerrar allá' if passed else 'Reactivar allá', on_click=guard(go)).props('color=primary') \
                .mark('notify-go')
    dialog.open()
