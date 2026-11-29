"""The workbench's own panels (CR-3): what a tab offers besides its editor — capturing the bench as evidence and
reporting a defect with what the tab tried. Each one is an `Extension` like the host's, drawn by the screen in its
place; everything goes through capabilities."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard
from feid_quality.entrypoints.web.shared import execution_detail, screen_capture
from feid_quality.entrypoints.web.shared.defect_report import report_dialog

from . import drafts
from .host import Extension, WorkbenchContext

CAPTURE_PANE = '.ltw-capture-pane'


# --------------------------------------------------------------------------- screen captures (toolbar)

def _render_capture(context: WorkbenchContext) -> None:
    state = {'recording': False}
    client = ui.context.client

    def show(capture):
        """At the page's root: inside the clicked button, the refresh of the buttons would take the dialog away."""
        try:
            with client.layout:
                execution_detail.show(context.project_id or session.active_project_id(), capture['id'])
        except RuntimeError:
            pass   # the capture is kept anyway; the page went away before its detail could open

    async def screenshot():
        capture = await screen_capture.screenshot(CAPTURE_PANE, drafts.title_of(context.draft()), context.project_id,
                                                  client=client)
        ui.notify('Captura guardada', type='positive')
        show(capture)

    async def toggle():
        if state['recording']:
            capture = await screen_capture.stop_recording(drafts.title_of(context.draft()), context.project_id,
                                                          client=client)
            state['recording'] = False
            ui.notify('Video guardado', type='positive')
            buttons.refresh()
            show(capture)
        else:
            await screen_capture.start_recording(CAPTURE_PANE, client=client)
            state['recording'] = True
            buttons.refresh()
            ui.notify('Grabando — toca de nuevo para detener', type='info')

    @ui.refreshable
    def buttons():
        ui.button(icon='photo_camera', on_click=guard(screenshot)).props('flat round dense').mark('wb-capture-screenshot') \
            .tooltip('Capturar la pantalla del banco (como evidencia)')
        ui.button(icon='stop_circle' if state['recording'] else 'videocam', on_click=guard(toggle)) \
            .props(f'flat round dense color={"negative" if state["recording"] else ""}').mark('wb-record-video') \
            .tooltip('Detener grabación' if state['recording'] else 'Capturar video (sucesión de fotos) del banco')
    buttons()


# --------------------------------------------------------------------------- reporting a defect (toolbar)

def report_from_tab(context: WorkbenchContext) -> None:
    """With the evidence of the tab's last try: its execution if it just ran (counted or not), or the answer it
    shows from the person's history."""
    project_id = context.project_id
    if not project_id:
        raise ValueError('Elige un proyecto activo para reportar el defecto')
    draft, run, result = context.draft(), context.run(), context.result()
    source = draft.get('source') or {}
    implementation_id = source.get('id') if source.get('type') == 'implementation' else None
    counted = bool(run) and bool(run.get('implementation_id')) and context.counted()
    detection = {'kind': 'EXECUTION' if counted else ('EXPLORATION' if (run or result) else 'MANUAL'),
                 'execution_id': run['id'] if counted else None, 'record_id': None if counted else context.record(),
                 'implementation_id': implementation_id,
                 'environment_id': (run or {}).get('environment_id') or draft.get('env_id') or None}   # where it ran
    if run:
        ref = {'record_id': run['id']} if counted else {'unsaved': run}
        brief = session.invoke('execution.failure.get', {**ref, 'within_flow': False}, project_id=project_id)['failure']
    elif result:
        brief = session.invoke('execution.failure.of_answer', {'request': drafts.request_of(draft), 'answer': result},
                               project_id=project_id)['failure']
    else:
        brief = {}
    report_dialog(project_id=project_id, title=brief.get('title') or draft.get('name') or '', failure_brief=brief,
                  detection=detection,
                  on_reported=lambda d: ui.notify(f'Defecto {d["code"]} reportado: lo encuentras en «Defectos»',
                                                  type='positive'))


def _render_report_defect(context: WorkbenchContext) -> None:
    ui.button(icon='bug_report', on_click=guard(lambda: report_from_tab(context))) \
        .props('flat round dense color=negative').tooltip('Reportar un defecto con la evidencia de esta pestaña') \
        .mark('wb-report-defect')


EXTENSIONS = [
    Extension('capture', 'Capturas', 'photo_camera', _render_capture, placement='toolbar', kinds=('api', 'ui')),
    Extension('defect', 'Reportar defecto', 'bug_report', _render_report_defect, placement='toolbar',
              kinds=('api', 'ui')),
]
