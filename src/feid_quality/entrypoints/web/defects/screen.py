"""Defectos (CR-22): the project's defects and one defect's page — its content (the core fields and those of its schema,
drawn with `schema_form`), the evidence frozen when it was reported, its lifecycle, the verifications (running the
test that detected it again, inside its flow if it was a step of one), its deliveries to the project's tracker and its
versions. It talks only to capabilities, through the web session."""
from __future__ import annotations

import base64
import copy
import datetime as dt
import json

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, empty_state, guard, local_time
from feid_quality.entrypoints.web.design_system.components.schema_form import SchemaForm, declared_values
from feid_quality.entrypoints.web.shared import execution_detail, people, run_follow
from feid_quality.entrypoints.web.shared.defect_report import (
    PRIORITY_LABELS, SEVERITY_LABELS, STATUS_LABELS, report_dialog, status_badge)
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

LIST_ROUTE, VIEW_ROUTE = '/defects', '/defects/view'
SEVERITY_TONES = {'CRITICAL': 'negative', 'HIGH': 'attention', 'MEDIUM': 'warning', 'LOW': 'neutral'}
DETECTION_LABELS = {'EXECUTION': 'En una ejecución (contó)', 'EXPLORATION': 'Explorando en el banco (no contó)',
                    'MANUAL': 'A mano'}
DISPATCH_LABELS = {'SENT': ('Entregado', 'positive'), 'SYNCED': ('Entregado', 'positive'), 'FAILED': ('No se entregó', 'negative')}
FILTERS = {'open': 'Abiertos', 'all': 'Todos', **STATUS_LABELS}
EXPORTS = (('json', 'Defecto (JSON)', 'data_object'), ('md', 'Markdown', 'code'), ('html', 'HTML', 'language'),
           ('pdf', 'PDF', 'picture_as_pdf'), ('docx', 'Word', 'description'))
SYNC_AFTER = dt.timedelta(minutes=1)   # how old the tracker's state may be before it is read again on its own


def severity_badge(severity: str):
    return badge(SEVERITY_LABELS.get(severity, severity), SEVERITY_TONES.get(severity, 'neutral'), classes='text-xs')


async def _outside(capability: str, payload: dict, project_id: str) -> dict:
    """What runs a test, talks to a tracker or renders a file runs out of the event loop, as this person."""
    return await run.io_bound(session.in_background(capability, payload, project_id=project_id))


# --------------------------------------------------------------------------- the list

class _Defects:
    def __init__(self, project_id: str, status: str) -> None:
        self.project_id = project_id
        ui.label('Lo que falló y hay que corregir: con su evidencia, su ciclo y su verificación re-ejecutando la '
                 'prueba que lo detectó.').classes('text-sm text-gray-500')
        with ui.row().classes('w-full items-center gap-2'):
            self.filter = ui.select(FILTERS, value=status if status in FILTERS else 'open', label='Estado') \
                .props('outlined dense').classes('w-44').mark('defects-filter')
            self.severity = ui.select({None: 'Todas', **SEVERITY_LABELS}, value=None, label='Severidad') \
                .props('outlined dense').classes('w-36')
            self.text = ui.input(placeholder='Buscar por código o título') \
                .props('outlined dense clearable debounce=300 maxlength=255').classes('grow')
            ui.button('Reportar a mano', icon='add', on_click=lambda: report_dialog(project_id=project_id)) \
                .props('outline no-caps color=negative').mark('defects-new')
        self.rows = ui.refreshable(self._rows)
        self.rows()
        for control in (self.filter, self.severity, self.text):
            control.on_value_change(lambda: self.rows.refresh())

    def _rows(self) -> None:
        wanted = {'open': {'open_only': True}, 'all': {}}.get(self.filter.value, {'statuses': [self.filter.value]})
        found = session.invoke('defects.list', {**wanted, 'severity': self.severity.value, 'text': self.text.value or ''},
                               project_id=self.project_id)['defects']
        if not found:
            empty_state('No hay defectos con ese filtro. Se reportan desde una ejecución que falló, desde el banco '
                        'de trabajo o a mano.')
        for d in found:
            with ui.row().classes('w-full items-center gap-3 sm:flex-nowrap px-2 py-2 rounded cursor-pointer '
                                  'hover:bg-gray-50 border-b').mark('defects-row') \
                    .on('click', lambda _, i=d['id']: ui.navigate.to(f'{VIEW_ROUTE}?id={i}')):
                ui.label(d['code'] or '—').classes('font-mono text-sm w-20 shrink-0')
                with ui.column().classes('gap-0 grow min-w-0'):
                    ui.label(d['title']).classes('text-sm font-medium truncate w-full')
                    ui.label(' · '.join(x for x in (DETECTION_LABELS.get(d['detected'], ''), d['test'],
                                                    local_time(d['created_at'])) if x)) \
                        .classes('text-xs text-gray-500 truncate w-full')
                severity_badge(d['severity'])
                status_badge(d['status'])


# --------------------------------------------------------------------------- one defect

class _Defect:
    def __init__(self, project_id: str, defect_id: str) -> None:
        self.project_id, self.defect_id = project_id, defect_id
        self.synced = False            # its external state is read on its own once per page view
        self.stage = ui.element('div')   # what opens before the page is redrawn lives here
        self.view = ui.refreshable(self._draw)
        self.view()

    def _call(self, name: str, payload: dict | None = None) -> dict:
        return session.invoke(f'defects.{name}', {'defect_id': self.defect_id, **(payload or {})},
                              project_id=self.project_id)

    async def _outside(self, name: str, payload: dict | None = None) -> dict:
        return await _outside(f'defects.{name}', {'defect_id': self.defect_id, **(payload or {})}, self.project_id)

    def reload(self) -> None:
        self.view.refresh()

    def _draw(self) -> None:
        found = self._call('get')
        self.d, self.names = found['defect'], found
        self.dispatches = self._call('dispatches')['dispatches']
        self.dispatch = next((x for x in reversed(self.dispatches) if x['status'] in ('SENT', 'SYNCED')), None)
        d = self.d
        ui.link('← Defectos', LIST_ROUTE).classes('text-sm')
        with ui.row().classes('w-full items-center gap-2 sm:flex-nowrap'):
            ui.label(d['code'] or '').classes('font-mono text-lg text-gray-500')
            ui.label(d['title']).classes('text-xl font-semibold grow min-w-0 break-words').mark('defect-title')
            severity_badge(d['severity'])
            status_badge(d['status']).mark('defect-status')
        if d['status_note']:
            ui.label(d['status_note']).classes('text-sm text-gray-600').mark('defect-status-note')
        if self.dispatch:
            self._external()
        if found['duplicate_of']:
            original = found['duplicate_of']
            ui.link(f'Duplicado de {original["code"] or ""} {original["title"]}', f'{VIEW_ROUTE}?id={original["id"]}') \
                .classes('text-sm')
        self._actions()
        with ui.tabs().props('dense no-caps align=left').classes('w-full mt-2') as tabs:
            for key, label in (('detail', 'Detalle'), ('evidence', 'Evidencia'), ('verifications', 'Verificaciones'),
                               ('history', 'Historial')):
                ui.tab(key, label).mark(f'defect-tab-{key}')
        with ui.tab_panels(tabs, value='detail').classes('w-full'):
            for key, draw in (('detail', self._detail), ('evidence', self._evidence),
                              ('verifications', self._verifications), ('history', self._history)):
                with ui.tab_panel(key):
                    draw()

    # ------------------------------------------------------------------ its lifecycle

    def _actions(self) -> None:
        d, status = self.d, self.d['status']

        def move(name, note=''):
            moved = self._call(name, {'note': note})['defect']
            ui.notify(f'{moved["code"]}: {STATUS_LABELS[moved["status"]].lower()}', type='positive')
            self.reload()
        with ui.row().classes('gap-2 mt-2 w-full'):
            if status == 'DETECTED':
                ui.button('Confirmar', icon='check', on_click=guard(lambda: move('confirm'))) \
                    .props('color=negative no-caps').mark('defect-confirm')
            if status in ('DETECTED', 'CONFIRMED', 'DISPATCHED'):
                ui.button('Marcar corregido', icon='build', on_click=lambda: self._note_dialog(
                    'Marcar corregido', 'Qué se corrigió o dónde (versión, PR…)', lambda n: move('resolve', n))) \
                    .props('outline no-caps').mark('defect-resolve')
            if status in ('DETECTED', 'CONFIRMED'):
                ui.button('Rechazar', icon='block', on_click=lambda: self._note_dialog(
                    'Rechazar el defecto', 'Por qué no es un defecto', lambda n: move('reject', n), required=True)) \
                    .props('flat no-caps').mark('defect-reject')
                ui.button('Duplicado de…', icon='content_copy', on_click=guard(self._duplicate_dialog)) \
                    .props('flat no-caps').mark('defect-duplicate')
                ui.button('Entregar', icon='send', on_click=guard(self._dispatch_dialog)) \
                    .props('outline no-caps color=primary').mark('defect-dispatch') \
                    .tooltip('Crear el work item o el issue en el gestor del proyecto (o vincularlo a uno existente)')
            if status == 'RESOLVED' and not self.names['test']:
                ui.button('Cerrar a mano', icon='task_alt', on_click=lambda: self._note_dialog(
                    'Cerrar el defecto', 'Cómo se comprobó que está corregido', lambda n: move('close', n), required=True)) \
                    .props('color=positive no-caps').mark('defect-close')
            if d['open'] and self.names['test']:
                ui.button('Verificar', icon='replay', on_click=guard(self._verify)) \
                    .props('color=positive no-caps' if status == 'RESOLVED' else 'outline color=positive no-caps') \
                    .tooltip('Ejecuta otra vez la prueba que lo detectó: si pasa, el defecto se cierra').mark('defect-verify')
            if status in ('RESOLVED', 'CLOSED', 'REJECTED', 'DUPLICATE'):
                ui.button('Reabrir', icon='restart_alt', on_click=lambda: self._note_dialog(
                    'Reabrir el defecto', 'Por qué se reabre', lambda n: move('reopen', n))) \
                    .props('flat no-caps').mark('defect-reopen')
            ui.space()
            with ui.button('Exportar', icon='download').props('flat no-caps').mark('defect-export'):
                with ui.menu():
                    for fmt, label, icon in EXPORTS:
                        ui.menu_item(label, on_click=guard(lambda f=fmt: self._export(f))).mark(f'defect-export-{fmt}')

    def _note_dialog(self, title: str, label: str, action, *, required: bool = False) -> None:
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-96 max-w-full'):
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
        dialog.on('hide', dialog.delete)
        dialog.open()

    def _duplicate_dialog(self) -> None:
        others = [x for x in session.invoke('defects.list', project_id=self.project_id)['defects']
                  if x['id'] != self.defect_id and x['status'] != 'DUPLICATE']
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-[480px] max-w-full'):
            ui.label('¿Duplicado de cuál?').classes('text-lg font-semibold')
            original = ui.select({x['id']: f'{x["code"] or ""} {x["title"]}'.strip() for x in others},
                                 label='Defecto original', with_input=True).props('outlined dense').classes('w-full') \
                .mark('defect-original')

            def mark():
                if not original.value:
                    raise ValueError('Elige el defecto original')
                self._call('mark_duplicate', {'original_id': original.value})
                dialog.close()
                ui.notify('Marcado como duplicado', type='positive')
                self.reload()
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                ui.button('Marcar', on_click=guard(mark)).props('color=primary')
        dialog.on('hide', dialog.delete)
        dialog.open()

    # ------------------------------------------------------------------ verifying

    async def _verify(self) -> None:
        plan = self._call('verification_plan')
        with self.stage:
            if plan['target_type'] == 'WORKFLOW':   # it failed as a step: alone it lacks what the flow gives it
                finished = await run_follow.run_and_follow('WORKFLOW', plan['target_id'], plan['name'],
                                                           project_id=self.project_id)
                out = self._call('record_verification', {'run_id': finished['id']})
            else:
                with ui.dialog().props('persistent') as busy, ui.card():
                    ui.spinner(size='lg')
                    ui.label('Ejecutando otra vez la prueba que lo detectó…')
                busy.open()
                try:
                    out = await self._outside('verify')
                finally:
                    busy.close()
            if not out['verified']:
                ui.notify(out['message'], type='warning', multi_line=True)
                return
            passed = out['defect']['status'] == 'CLOSED'
            ui.notify('La prueba pasó: el defecto queda cerrado' if passed else
                      'La prueba sigue fallando: el defecto sigue abierto', type='positive' if passed else 'warning')
            if self.dispatch:
                self._notify_dialog(passed)
            self.reload()

    def _notify_dialog(self, passed: bool) -> None:
        """After verifying a delivered defect: close the item there (it passed) or reactivate it (it still fails)."""
        where = f'{self.dispatch["external_id"]} en {self.dispatch["connector_name"]}'
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-[440px] max-w-full'):
            ui.label('¿Actualizar también el gestor?').classes('text-lg font-semibold')
            ui.label(f'La verificación pasó: ¿cerrar {where} con un comentario?' if passed else
                     f'La verificación falló: ¿reactivar {where} con un comentario y la nueva ejecución?') \
                .classes('text-sm')

            async def go():
                out = await self._outside('notify_tracker', {'action': 'close' if passed else 'reactivate'})
                dialog.close()
                ui.notify(out['message'], type='positive' if out['ok'] else 'negative', multi_line=True)
                self.reload()
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('No, solo en LTW', on_click=dialog.close).props('flat').mark('notify-skip')
                ui.button('Cerrar allá' if passed else 'Reactivar allá', on_click=guard(go)).props('color=primary') \
                    .mark('notify-go')
        dialog.on('hide', dialog.delete)
        dialog.open()

    async def _export(self, fmt: str) -> None:
        out = await self._outside('export', {'format': fmt})
        ui.download(base64.b64decode(out['content_base64']), out['filename'])
        ui.notify(f'Exportado: {out["filename"]}', type='positive')

    # ------------------------------------------------------------------ its content

    def _detail(self) -> None:
        d = self.d
        schema = session.invoke('representation.schemas.get', {'key': d['schema_ref'], 'version': d['schema_version']},
                                project_id=self.project_id)['field_schema']
        fields = schema.get('fields') or []
        state = {'title': d['title'], 'severity': d['severity'], 'priority': d['priority'],
                 'description': d['description'], 'attributes': copy.deepcopy(d['attributes'])}

        def keep(key):
            return lambda e: state.__setitem__(key, e.value)

        def slot_title(attributes):
            ui.input(attributes.get('label') or 'Título', value=state['title']).props('outlined dense maxlength=250') \
                .classes('w-full').mark('defect-edit-title').on_value_change(keep('title'))

        def slot_severity(attributes):
            ui.select(SEVERITY_LABELS, value=state['severity'], label=attributes.get('label') or 'Severidad') \
                .props('outlined dense').classes('w-full').mark('defect-edit-severity').on_value_change(keep('severity'))

        def slot_priority(attributes):
            ui.select(PRIORITY_LABELS, value=state['priority'], label=attributes.get('label') or 'Prioridad') \
                .props('outlined dense').classes('w-full').on_value_change(keep('priority'))

        def slot_description(attributes):
            ui.textarea(attributes.get('label') or 'Descripción', value=state['description']) \
                .props('outlined dense autogrow').classes('w-full').on_value_change(keep('description'))
        SchemaForm(schema.get('capture_layout') or {}, fields, state['attributes'],
                   slots={'title': slot_title, 'severity': slot_severity, 'priority': slot_priority,
                          'description': slot_description}).draw()

        def save():
            self._call('update', {**state, 'description': state['description'] or '',
                                  'attributes': declared_values(fields, state['attributes'])})
            ui.notify('Defecto guardado', type='positive')
            self.reload()
        ui.button('Guardar', icon='save', on_click=guard(save)).props('color=primary no-caps').classes('mt-2') \
            .mark('defect-save')

    def _show_execution(self, execution_id: str) -> None:
        with self.stage:
            execution_detail.show(self.project_id, execution_id)

    def _evidence(self) -> None:
        detection, brief = self.d['detection'], self.d['failure_brief'] or {}
        for label, value in (('Dónde', DETECTION_LABELS.get(detection.get('kind'), '—')),
                             ('Cuándo', local_time(detection.get('at'))), ('Prueba', self.names['test']),
                             ('Flujo', self.names['workflow']), ('Ambiente', self.names['environment'])):
            if value:
                with ui.row().classes('gap-2'):
                    ui.label(label).classes('text-sm text-gray-500 w-24')
                    ui.label(value).classes('text-sm')
        with ui.row().classes('gap-2 mt-1'):
            if detection.get('implementation_id') and self.names['test']:
                ui.button('Abrir la prueba en el banco', icon='open_in_new',
                          on_click=lambda: ui.navigate.to(f'/workbench?item={detection["implementation_id"]}')) \
                    .props('flat dense no-caps').mark('defect-open-test')
            if detection.get('execution_id'):
                ui.button('Ver la ejecución', icon='fact_check',
                          on_click=guard(lambda: self._show_execution(detection['execution_id']))) \
                    .props('flat dense no-caps').mark('defect-open-execution')
        if not brief:
            ui.label('Reportado a mano, sin evidencia de una ejecución.').classes('text-sm text-gray-500 mt-2')
            return
        ui.separator().classes('my-2')
        _brief(brief)

    def _verifications(self) -> None:
        d = self.d
        if not self.names['test']:
            ui.label('No hay una prueba con que verificarlo: cuando esté corregido, se cierra a mano.') \
                .classes('text-sm text-gray-500')
        elif not d['verifications']:
            ui.label('Todavía no se verificó. «Verificar» ejecuta otra vez la prueba que lo detectó (dentro de su flujo, '
                     'si era un paso); esa ejecución cuenta.').classes('text-sm text-gray-500')
        name_of = people.namer() if d['verifications'] else None
        for v in reversed(d['verifications']):
            with ui.row().classes('items-center gap-2').mark('defect-verification'):
                ui.icon('check_circle' if v['passed'] else 'cancel', color='positive' if v['passed'] else 'negative')
                ui.label(f'{"Pasó" if v["passed"] else "Falló"} · {local_time(v["at"])} · {name_of(v["by"])}') \
                    .classes('text-sm')
                ui.button('Ver la ejecución', on_click=guard(lambda e=v['execution_id']: self._show_execution(e))) \
                    .props('flat dense size=sm no-caps')

    def _history(self) -> None:
        name_of = people.namer()
        for v in self._call('history')['versions']:
            with ui.row().classes('items-center gap-2 sm:flex-nowrap w-full').mark('defect-version'):
                ui.label(f'v{v["version"]}').classes('font-mono text-sm w-10')
                if v.get('status'):
                    status_badge(v['status'])
                ui.label(v.get('change_summary') or 'Cambio').classes('text-sm grow')
                ui.label(f'{name_of(v["created_by"])} · {local_time(v["created_at"])}').classes('text-xs text-gray-500')
        if self.dispatches:
            ui.label('Entregas').classes('text-sm font-medium mt-3')
        for x in reversed(self.dispatches):
            label, tone = DISPATCH_LABELS.get(x['status'], (x['status'], 'neutral'))
            with ui.row().classes('items-center gap-2 w-full').mark('defect-dispatch-row'):
                badge(label, tone, classes='text-xs')
                ui.label(f'{x["connector_name"]} · {x["target"]}' + (f' · {x["external_id"]}' if x['external_id'] else '')) \
                    .classes('text-sm')
                ui.label(f'{name_of(x["dispatched_by"])} · {local_time(x["dispatched_at"])}').classes('text-xs text-gray-500')
                if x['error']:
                    ui.label(x['error']).classes('text-xs text-red-700 w-full break-words')

    # ------------------------------------------------------------------ the tracker

    def _external(self) -> None:
        dispatch = self.dispatch
        with ui.row().classes('items-center gap-2 mt-1').mark('defect-external'):
            ui.icon('hub', color='primary', size='sm')
            ui.link(f'{dispatch["connector_name"]} · {dispatch["external_id"]}', dispatch['external_url'] or '#',
                    new_tab=True).classes('text-sm').mark('defect-external-link')
            if dispatch['external_status']:
                badge(dispatch['external_status'], 'positive' if dispatch['fixed_outside'] else 'neutral',
                      classes='text-xs').mark('defect-external-status')
            if dispatch['last_synced_at']:
                ui.label(f'leído {local_time(dispatch["last_synced_at"])}').classes('text-xs text-gray-500')
            ui.button('Actualizar estado', icon='sync', on_click=guard(self._sync)).props('flat dense no-caps') \
                .mark('defect-sync')
        if dispatch['error']:
            ui.label(dispatch['error']).classes('text-xs text-red-700 break-words')
        read = dispatch['last_synced_at']
        stale = read is None or dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(read.replace('Z', '+00:00')) > SYNC_AFTER
        if self.d['open'] and stale and not self.synced:
            self.synced = True
            with self.stage:
                ui.timer(0.2, guard(lambda: self._sync(quiet=True)), once=True)

    async def _sync(self, quiet: bool = False) -> None:
        out = await self._outside('sync')
        if not out['ok']:
            if not quiet:
                ui.notify(out['message'], type='warning', multi_line=True)
            return
        with self.stage:
            if out['changed']:
                ui.notify('El gestor lo da por corregido: verifícalo en LTW', type='positive')
            elif not quiet:
                ui.notify(out['message'], type='info')
            if out['changed'] or not quiet:
                self.reload()

    def _dispatch_dialog(self) -> None:
        try:
            preview = self._call('dispatch_preview')
        except ValueError as exc:
            with self.stage, ui.dialog() as dialog, ui.card().classes('w-96 max-w-full'):
                ui.label('No hay a dónde entregarlo').classes('text-lg font-semibold')
                ui.label(str(exc)).classes('text-sm')
                with ui.row().classes('w-full justify-end gap-2'):
                    ui.button('Cerrar', on_click=dialog.close).props('flat')
                    ui.button('Ir a Integraciones', on_click=lambda: ui.navigate.to('/integrations')).props('color=primary')
            dialog.on('hide', dialog.delete)
            dialog.open()
            return
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-[640px] max-w-full'):
            ui.label(f'Entregar a {preview["connector_name"]}').classes('text-lg font-semibold')
            ui.label(f'{preview["target"]} · {preview["work_item_type"]}').classes('text-sm text-gray-500')
            mode = ui.radio({'create': 'Crear un work item nuevo', 'link': 'Vincular a uno que ya existe'}, value='create') \
                .props('inline dense').mark('dispatch-mode')
            existing = ui.input('Número del work item o clave del issue').props('outlined dense maxlength=64') \
                .classes('w-full').mark('dispatch-existing')
            existing.bind_visibility_from(mode, 'value', backward=lambda v: v == 'link')
            ui.label('Lo que sale').classes('text-sm font-medium mt-2')
            ui.label(preview['title']).classes('text-sm font-medium')
            ui.code(preview['text'], language='markdown').classes('w-full').style('max-height:240px;overflow:auto') \
                .mark('dispatch-preview')
            evidence = ui.checkbox('Adjuntar la evidencia (PDF y ltw.failure/1)',
                                   value=preview['evidence_allowed'] and preview['has_evidence']).mark('dispatch-evidence')
            if not preview['evidence_allowed'] or not preview['has_evidence']:
                evidence.set_enabled(False)
                ui.label('Este defecto no tiene evidencia de una ejecución.' if not preview['has_evidence'] else
                         'La política no deja salir la evidencia hacia este gestor (se configura en Integraciones).') \
                    .classes('text-xs text-amber-700')

            async def send():
                payload = {'include_evidence': bool(evidence.value)}
                if mode.value == 'link':
                    if not (existing.value or '').strip():
                        raise ValueError('Indica el work item o el issue al que se vincula')
                    payload['existing_id'] = existing.value.strip()
                button.disable()   # a second click would create another one there
                try:
                    out = await self._outside('dispatch', payload)
                finally:
                    button.enable()
                dialog.close()
                with self.stage:
                    ui.notify(out['message'], multi_line=True,
                              type='negative' if not out['ok'] else 'warning' if out['warning'] else 'positive')
                    self.reload()
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                button = ui.button('Entregar', icon='send', on_click=guard(send)).props('color=primary').mark('dispatch-send')
        dialog.on('hide', dialog.delete)
        dialog.open()


def _brief(brief: dict) -> None:
    """The evidence as it was frozen (ltw.failure/1)."""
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
        body = response.get('body')
        shown = body if isinstance(body, str) else '' if body is None else json.dumps(body, indent=2, ensure_ascii=False)
        ui.code(shown[:6000] or '(vacía)', language='json').classes('w-full')
    if brief.get('error'):
        ui.label(f'Error: {brief["error"]}').classes('text-sm text-red-700')
    if brief.get('brief_markdown'):
        with ui.expansion('Brief para un agente', icon='smart_toy').classes('w-full border rounded mt-2'):
            ui.button('Copiar', icon='content_copy', on_click=lambda: (
                ui.clipboard.write(brief['brief_markdown']), ui.notify('Brief copiado', type='positive'))) \
                .props('flat dense no-caps')
            ui.markdown(brief['brief_markdown']).classes('w-full text-sm')


# --------------------------------------------------------------------------- routes

def defects(status: str = 'open') -> None:
    with frame('Defectos', LIST_ROUTE, doc_style=True):
        project_id = require_project()
        if project_id:
            _Defects(project_id, status)


def defect(id: str = '') -> None:
    with frame('Defecto', LIST_ROUTE, doc_style=True):
        project_id = require_project()
        if not project_id:
            return
        try:
            session.invoke('defects.get', {'defect_id': id}, project_id=project_id)
        except ValueError:
            empty_state('Ese defecto no existe en el proyecto activo.')
            ui.link('← Volver a los defectos', LIST_ROUTE)
            return
        _Defect(project_id, id)


def register() -> None:
    protected_page(LIST_ROUTE)(defects)
    protected_page(VIEW_ROUTE)(defect)
