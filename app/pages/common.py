"""Shared layout and widgets for every page."""
import base64
import datetime as dt
import json
import re
import tempfile
from pathlib import Path
from nicegui import app, ui, run
from .. import core, evidence_report, reporting, spec_report, v2_bridge
from feid_quality.entrypoints.web.design_system.components import badge, confirm, dict_editor, empty_state, guard
from feid_quality.entrypoints.web.representation.designer.nodes import (  # moved (E5.4)
    CUSTOM_SENTINEL, GROUP_ICON_OPTIONS, ICON_SEP, KNOWN_FIELD_LABELS, new_field_node, new_group_node,
    slugify_node_label)
from feid_quality.entrypoints.web.design_system.components.editors import (  # moved (E5.4)
    _custom_file_editor, custom_list_editor, custom_table_editor, radio_options_editor, read_upload, set_file_saver)
from feid_quality.entrypoints.web.design_system.components.documents import (  # moved (E5.4)
    DOC_FONT_LABELS, DOC_FONT_STACKS, DOC_SIZE_LABELS, DOC_SIZE_PX, DOC_SPACING_LABELS, DOC_SPACING_PX,
    DOC_TYPOGRAPHY_DEFAULT, doc_typography, live_doc_html, typography_button)
from feid_quality.entrypoints.web.design_system.components.preferences import remembered  # moved (E5.4)

set_file_saver(core.save_custom_field_file)   # files live in the v1 evidence folder while it exists

STATUS_TONE = {'passed': 'positive', 'failed': 'negative', 'error': 'warning', 'cancelled': 'neutral', 'skipped': 'neutral'}
STATUS_LABEL = {'passed': 'Pasó', 'failed': 'Falló', 'error': 'Error', 'cancelled': 'Cancelada', 'skipped': 'Omitido'}

# The frame, the route guard and the session moved to the v2 web (CR-4/CR-30): the v1 screens that still live
# here use the same ones.
from feid_quality.entrypoints.web import session  # noqa: E402
from feid_quality.entrypoints.web.shared import execution_detail  # noqa: E402

session.configure(v2_bridge.invoke, data_folder=lambda: core.ROOT, background=v2_bridge.background_invoke)   # the v2 web uses the runtime and folder the v1 opened
from feid_quality.entrypoints.web.shell.frame import (  # noqa: E402,F401
    ARIA_SCRIPT, DOC_CSS, HTML2CANVAS_SCRIPT, ICON_LABELS, NAV, NAV_GROUPS, frame, protected_page, require_project)
from feid_quality.entrypoints.web.shell.frame import sign_out as logout  # noqa: E402,F401


def current_user():
    return session.current_user()


def current_user_id():
    return session.signed_in_id()


def login(user):
    session.sign_in(user['id'])


def active_project_id():
    return session.active_project_id()


def confirm_with_phrase(message, phrase, on_yes, confirm_label='Confirmar'):
    confirm(message, on_yes, confirm_label, phrase=phrase)


def team_config_card():
    """Tarjeta «Exportar / importar configuración del equipo»: junta modelos de IA (con su clave) y la conexión
    a base de datos (con su contraseña) en un solo archivo cifrado — lo único que no puede vivir en git pero
    que todo el equipo necesita igual. Se muestra tanto en /models como en /storage para que sea visible desde
    cualquiera de las dos pantallas de «Configuraciones»."""
    from .. import team_config
    with ui.card().classes('w-full'):
        ui.label('Exportar / importar configuración del equipo').classes('text-lg font-semibold')
        ui.label('Junta en un solo archivo cifrado los modelos de IA (con su clave) y la conexión a base de '
                 'datos (con su contraseña) — lo que no puede ir a git pero el equipo necesita igual. '
                 'Comparte la frase de cifrado por un canal distinto del archivo (nunca en el mismo correo/chat).').classes('text-sm text-gray-500')
        with ui.row().classes('w-full gap-8 flex-wrap'):
            with ui.column().classes('gap-2'):
                ui.label('Exportar').classes('font-semibold')
                exp_models = ui.checkbox('Modelos de IA', value=True).mark('team-config-export-models')
                exp_db = ui.checkbox('Base de datos', value=True).mark('team-config-export-db')
                exp_phrase = ui.input('Frase de cifrado', password=True, password_toggle_button=True) \
                    .props('outlined dense').classes('w-64').mark('team-config-export-phrase')

                def do_export():
                    phrase = (exp_phrase.value or '').strip()
                    if not phrase:
                        raise ValueError('Indica una frase para cifrar el archivo')
                    data = team_config.export_encrypted(phrase, include_db=exp_db.value, include_models=exp_models.value)
                    ui.download(data, 'ltw-config-equipo.json')
                    ui.notify('Archivo descargado. Comparte la frase por un canal aparte (no en el mismo correo/chat).',
                             type='positive', multi_line=True)
                ui.button('Exportar', icon='download', on_click=guard(do_export)).props('color=primary').mark('team-config-export-submit')

            with ui.column().classes('gap-2'):
                ui.label('Importar').classes('font-semibold')
                pending = {}

                async def on_upload(event):
                    pending['data'] = await read_upload(event)
                    ui.notify('Archivo cargado. Escribe la frase y pulsa Importar.', type='positive')
                ui.upload(label='Elige el archivo', on_upload=on_upload, auto_upload=True) \
                    .props('accept=.json flat bordered').classes('w-64').mark('team-config-import-upload')
                imp_phrase = ui.input('Frase de cifrado', password=True, password_toggle_button=True) \
                    .props('outlined dense').classes('w-64').mark('team-config-import-phrase')

                def do_import():
                    if 'data' not in pending:
                        raise ValueError('Primero elige el archivo exportado por tu equipo')
                    phrase = (imp_phrase.value or '').strip()
                    if not phrase:
                        raise ValueError('Indica la frase que se usó para exportarlo')
                    summary = team_config.import_encrypted(pending['data'], phrase)
                    parts = []
                    if summary['db']:
                        parts.append('conexión de base de datos guardada')
                    if summary['models_imported']:
                        parts.append(f'{summary["models_imported"]} modelo(s) de IA importado(s)')
                    for skipped in summary['models_skipped']:
                        ui.notify(f'Se omitió el modelo «{skipped["name"]}»: {skipped["reason"]}', type='warning', multi_line=True)
                    ui.notify('Importado: ' + (', '.join(parts) if parts else 'nada nuevo') + '. Nada se activó solo.',
                             type='positive', multi_line=True)
                ui.button('Importar', icon='upload', on_click=guard(do_import)).props('outline').mark('team-config-import-submit')


def status_badge(status):
    return badge(STATUS_LABEL.get(status, status), STATUS_TONE.get(status, 'neutral'))


def fmt_time(iso):
    if not iso:
        return '—'
    try:
        return dt.datetime.fromisoformat(iso).astimezone().strftime('%Y-%m-%d %H:%M:%S')
    except ValueError:
        return iso


def parse_value(text):
    """Visual editor values: '5' -> 5, 'true' -> True, '"x"' -> 'x', anything else stays text."""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def show_value(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


# --------------------------------------------------------------------------- key/value editor

kv_editor = dict_editor


# --------------------------------------------------------------------------- Rediseño de Plantillas: motor
# genérico de ENTRADA (recorre el árbol `body` de una plantilla — ver core.py, sección «plantillas») y el
# visor de pestañas/vista dividida reutilizable (mismo recipe que construyó Historias de usuario, Fase 6).


def render_template_tree(body, values, known_renderers, on_change=None):
    """Renderer genérico de ENTRADA para el árbol `body` de una plantilla (ver core.py, constantes
    CUSTOM_FIELD_TYPES/KNOWN_*_FIELDS y _clean_template_body): recorre los nodos y, por cada 'field' —
    - con `field_type is None` (un campo FIJO conocido: as_a, criteria, preconditions, ...): delega al editor
      especializado ya construido para ese field_key, tomado de `known_renderers` (dict {field_key: callable
      sin argumentos}) — cero regresión en las UX ya existentes.
    - con `field_type` declarado (un campo NUEVO definido por la plantilla): renderiza un editor genérico según
      el tipo, guardando el valor en `values[field_key]` (el dict `custom_fields` del registro, mutado en el
      lugar — el caller es quien lo persiste al guardar).
    Un nodo 'group' (sección/subsección) solo agrega un encabezado y recursión sobre sus `children`.
    `on_change()` (sin argumentos) se llama después de cada edición — mismo espíritu que el document_view.
    refresh() que ya usa cada página de Especificación. Dos nodos HERMANOS consecutivos con `width == 'half'`
    quedan lado a lado en una fila de dos columnas (ver core.pair_rows) — el mismo `width` que ya gobernaba
    esto en el documento exportado, ahora también acá."""
    on_change = on_change or (lambda: None)

    def render_node(node):
        if node.get('kind') == 'group':
            if node.get('label'):
                ui.label(node['label']).classes('font-semibold mt-2')
            render_template_tree(node.get('children') or [], values, known_renderers, on_change)
            return
        field_key, field_type = node.get('field_key'), node.get('field_type')
        if field_type is None:
            renderer = known_renderers.get(field_key)
            if renderer:
                renderer()
            return
        label = node.get('label') or field_key
        if field_type in ('text', 'textarea'):
            # label directo en el widget (mismo estilo que el resto de la app, p. ej. ui.input('Nombre', ...))
            # — no un ui.label aparte arriba: así el campo se puede ubicar por su propio prop `label`.
            value = values.get(field_key) if isinstance(values.get(field_key), str) else ''
            widget = ui.textarea if field_type == 'textarea' else ui.input
            widget(label, value=value).props('outlined dense' + (' autogrow' if field_type == 'textarea' else '')).classes('w-full') \
                .on_value_change(lambda e, k=field_key: (values.__setitem__(k, e.value), on_change()))
        else:
            ui.label(label).classes('text-sm text-gray-500 mt-1')
            if field_type in ('list', 'checklist'):
                custom_list_editor(values, field_key, on_change, with_done=True)
            elif field_type == 'bullet_list':
                custom_list_editor(values, field_key, on_change, with_done=False)
            elif field_type == 'table':
                custom_table_editor(values, field_key, on_change)
            elif field_type in ('image', 'attachment'):
                _custom_file_editor(values, field_key, on_change, 'image/*' if field_type == 'image' else '*/*')
            elif field_type == 'radio':
                options = [o for o in (node.get('options') or []) if o]
                value = values.get(field_key) if values.get(field_key) in options else None
                ui.radio(options, value=value).props('inline' if len(options) <= 4 else '') \
                    .on_value_change(lambda e, k=field_key: (values.__setitem__(k, e.value), on_change()))

    for row in core.pair_rows([n for n in (body or []) if isinstance(n, dict)]):
        if len(row) == 2:
            with ui.row().classes('w-full gap-3 no-wrap items-start'):
                for node in row:
                    with ui.column().classes('gap-1').style('flex:1 1 0;min-width:0'):
                        render_node(node)
        else:
            render_node(row[0])


def tabbed_split_view(panels, mode='tabs', max_open=3, compact=False):
    """Visor de pestañas/vista dividida reutilizable — mismo recipe que Historias de usuario (Fase 6:
    center_area/nested_split), factorizado para que lo use también el visor interactivo de reportes.
    `panels`: lista de (key, label, icon, render) ya en el orden deseado; `render()` dibuja el contenido
    completo de ese panel (esta función ya le pone su propia tarjeta con encabezado). `mode='tabs'` oculta la
    barra si queda un solo panel; `mode='split'` los reparte en splitters anidados (hasta `max_open`, 2 o 3)."""
    keys = [p[0] for p in panels][:max_open]
    by_key = {p[0]: p for p in panels}

    def panel_card(key):
        _, label, icon, render = by_key[key]
        with ui.card().classes('w-full').style('height:100%;overflow:auto' if compact else ''):
            with ui.row().classes('items-center gap-1'):
                ui.icon(icon, size='xs', color='grey')
                ui.label(label).classes('text-xs text-gray-500')
            render()

    def nested_split(ks):
        if len(ks) == 1:
            panel_card(ks[0])
            return
        with ui.splitter(value=round(100 / len(ks))).classes('w-full').style('height:100%' if compact else '') as sp:
            with sp.before:
                panel_card(ks[0])
            with sp.after:
                nested_split(ks[1:])

    if not keys:
        ui.label('Nada para mostrar todavía.').classes('text-sm text-gray-400')
    elif mode == 'split' and len(keys) >= 2:
        nested_split(keys)
    elif len(keys) == 1:
        panel_card(keys[0])
    else:
        with ui.tabs().props('dense no-caps').classes('w-full') as tabs:
            for key in keys:
                _, label, icon, _ = by_key[key]
                ui.tab(key, label=label, icon=icon)
        with ui.tab_panels(tabs, value=keys[0]).classes('w-full').style('height:100%' if compact else ''):
            for key in keys:
                with ui.tab_panel(key).classes('p-0').style('height:100%' if compact else ''):
                    panel_card(key)


# --------------------------------------------------------------------------- run details


CONTENT_TYPES = {'html': 'text/html', 'pdf': 'application/pdf', 'md': 'text/markdown',
                 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}


async def render_evidence(data, kind):
    """Devuelve (bytes, content_type) en el formato pedido — mismo contenido en los tres, reusado tanto para
    descargar como para enviar a un ticket (y, desde otras páginas como Chat, para un reporte de varias corridas
    sueltas armado a mano con evidence_report.build_multi_report_data)."""
    if kind == 'pdf':
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'r.pdf'
            await run.io_bound(evidence_report.render_evidence_pdf, evidence_report.render_evidence_html(data), target)
            return target.read_bytes(), CONTENT_TYPES['pdf']
    if kind == 'docx':
        return await run.io_bound(evidence_report.render_evidence_docx, data), CONTENT_TYPES['docx']
    if kind == 'md':
        return evidence_report.render_evidence_markdown(data).encode('utf-8'), CONTENT_TYPES['md']
    return evidence_report.render_evidence_html(data).encode('utf-8'), CONTENT_TYPES['html']


async def render_spec_download(data, kind):
    """Mismo espíritu que render_evidence (de acá arriba), para los reportes de la Especificación
    (spec_report.py: Historia de usuario, Caso de prueba, Matriz de trazabilidad) -- movida a público acá
    (antes vivía privada solo en user_stories.py) para que cualquier página con un botón de exportar un
    reporte individual la reuse, en vez de duplicarla."""
    if kind == 'pdf':
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'r.pdf'
            await run.io_bound(spec_report.render_spec_pdf, spec_report.render_spec_html(data), target)
            return target.read_bytes()
    if kind == 'docx':
        return await run.io_bound(spec_report.render_spec_docx, data)
    if kind == 'md':
        return spec_report.render_spec_markdown(data).encode('utf-8')
    return spec_report.render_spec_html(data).encode('utf-8')


def open_evidence_in_new_tab(view_id, filename, client=None):
    """`ui.navigate.to(..., new_tab=True)` igual pasa por `Client.open`, que en el navegador real manda un mensaje
    al cliente para que abra la pestaña — pero bajo pruebas (NiceGUI testing) `new_tab` se ignora y el harness
    simula una navegación COMPLETA de página, que falla para una ruta como /evidence/ que no devuelve una página
    NiceGUI sino un archivo (FileResponse). `window.open` por JS logra lo mismo en el navegador real sin pasar
    por ese camino — fire-and-forget, no se espera respuesta, así que tampoco bloquea bajo pruebas. `client`
    (opcional, ver _run_js) evita la resolución de context.client cuando quien llama viene de «Hablale al
    Asistente», con un refresh previo en el mismo turno de por medio."""
    _run_js(client, f'window.open({json.dumps(f"/evidence/{view_id}/{filename}")}, "_blank")', 5.0)


_HEALTH_REPORT_RENDERERS = {'suite_group': (reporting.render_suite_group_html, reporting.render_suite_group_markdown, reporting.render_suite_group_docx),
                            'case': (reporting.render_case_html, reporting.render_case_markdown, reporting.render_case_docx)}


async def render_health_report(kind, data, fmt):
    """Mismo espíritu que render_evidence, para el reporte histórico de una Suite o de un Caso (Pruebas) —
    `kind` es 'suite_group' o 'case', `data` ya viene armado por reporting.build_suite_group_report_data/
    build_case_report_data (quien llama decide cuál, acá solo se renderiza)."""
    html_fn, md_fn, docx_fn = _HEALTH_REPORT_RENDERERS[kind]
    if fmt == 'pdf':
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'r.pdf'
            await run.io_bound(reporting.render_pdf, html_fn(data), target)
            return target.read_bytes(), CONTENT_TYPES['pdf']
    if fmt == 'docx':
        return await run.io_bound(docx_fn, data), CONTENT_TYPES['docx']
    if fmt == 'md':
        return md_fn(data).encode('utf-8'), CONTENT_TYPES['md']
    return html_fn(data).encode('utf-8'), CONTENT_TYPES['html']


def _health_report_stem(data):
    return re.sub(r'[\\/:*?"<>|]+', '_', data.get('title') or 'reporte').replace(' ', '_')


async def download_health_report(kind, data, fmt):
    content, _ = await render_health_report(kind, data, fmt)
    ui.download(content, f'{_health_report_stem(data)}.{fmt}')
    ui.notify('Reporte generado', type='positive')


def view_health_report_in_tab(kind, data, client=None):
    html = _HEALTH_REPORT_RENDERERS[kind][0](data)
    view_id = core.uid()
    filename = f'{view_id}-health-report.html'
    (core.ARTIFACTS / filename).write_text(html, encoding='utf-8')
    open_evidence_in_new_tab(view_id, filename, client=client)


# --------------------------------------------------------------------------- capturas y video (Fase D): Chat y
# Espacio de trabajo no tienen un navegador de prueba propio del lado del servidor para grabar (son la UI misma
# de LTW) — se hace del lado del CLIENTE con html2canvas sobre el panel pedido. El video es un «slideshow»
# (fotos sucesivas sobre un <canvas> oculto, grabadas con MediaRecorder vía canvas.captureStream()) — nunca
# getDisplayMedia, así que no pide permiso de pantalla al navegador. Limitación real, no oculta: no es un video
# fluido, es una sucesión de capturas — se documenta así en el manual.

def _run_js(client, code, timeout):
    """`ui.run_javascript` resuelve el cliente «actual» a partir del slot activo de la tarea — si quien llama
    viene de «Hablale al Asistente», un refresh anterior en ese mismo turno (assistant_chat_view) ya dejó ese
    slot apuntando a un elemento borrado, y la resolución puede quedarse esperando para siempre (no es un error
    inmediato — `await client.connected()` nunca se cumple, y el timeout no lo cubre). `client`, si se pasa, es
    una referencia capturada ANTES de ese refresh (ver handle_assistant_message) y evita tener que resolverla
    de nuevo acá; sin ella (botón directo, sin refresh de por medio), se resuelve como siempre."""
    if client is not None:
        return client.run_javascript(code, timeout=timeout)
    return ui.run_javascript(code, timeout=timeout)


def notify_via_client(client, message, **options):
    """Mismo motivo que _run_js: `ui.notify` también resuelve el cliente «actual» vía context.client — con un
    slot ya viejo, ni siquiera el AVISO DE ERROR del propio guard() se llega a mostrar (las dos resoluciones
    fallan igual, en silencio). Replica lo mínimo de nicegui.functions.notify.notify con un cliente ya resuelto."""
    if client is None:
        ui.notify(message, **options)
        return
    arg_map = {'close_button': 'closeBtn', 'multi_line': 'multiLine'}
    payload = {arg_map.get(k, k): v for k, v in options.items() if v is not None}
    payload['message'] = str(message)
    client.outbox.enqueue_message('notify', payload, client.id)


async def capture_screenshot(selector, case_name, project_id=None, client=None):
    """Captura el panel que matchee `selector` (CSS) con html2canvas y la guarda como una corrida suelta tipo
    'screenshot' — show_run la muestra con _evidence(), sin pedirle veredicto (no es un Caso API/UI)."""
    data_url = await _run_js(client,
        'const el = document.querySelector(%s); if (!el) return null; '
        'const canvas = await html2canvas(el); return canvas.toDataURL("image/png");' % json.dumps(selector),
        15.0)
    if not data_url:
        raise ValueError('No se encontró el panel a capturar')
    content = base64.b64decode(data_url.split(',', 1)[1])
    run_id = core.uid()
    (core.ARTIFACTS / f'{run_id}.png').write_bytes(content)
    return core.save('runs', {'id': run_id, 'type': 'screenshot', 'case_name': case_name, 'project_id': project_id,
                              'status': 'passed', 'started_at': core.now(), 'screenshot': f'{run_id}.png'})


async def start_screen_recording(selector, client=None):
    """Arranca el «slideshow»: una captura por segundo sobre un <canvas> oculto, grabada con MediaRecorder. El
    estado (recorder, intervalo, canvas) queda en `window.__ltwVideo` — stop_screen_recording lo retoma más
    tarde, en otra llamada separada a run_javascript (misma página, el estado de JS sigue vivo entre medio)."""
    ok = await _run_js(client,
        'const el = document.querySelector(%s); if (!el) return false; '
        'if (window.__ltwVideo) return false; '
        'const w = el.offsetWidth || 800, h = el.offsetHeight || 600; '
        'const canvas = document.createElement("canvas"); canvas.width = w; canvas.height = h; '
        'const ctx = canvas.getContext("2d"); '
        'const stream = canvas.captureStream(2); '
        'const recorder = new MediaRecorder(stream, {mimeType: "video/webm"}); '
        'const chunks = []; '
        'recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); }; '
        'recorder.start(); '
        'const tick = async () => { try { '
        '  const shot = await html2canvas(el); ctx.clearRect(0, 0, w, h); ctx.drawImage(shot, 0, 0, w, h); '
        '} catch (e) {} }; '
        'tick(); '
        'const interval = setInterval(tick, 1000); '
        'window.__ltwVideo = {recorder, chunks, interval}; '
        'return true;' % json.dumps(selector), 15.0)
    if not ok:
        raise ValueError('No se encontró el panel a grabar, o ya había una grabación en curso')


async def stop_screen_recording(case_name, project_id=None, client=None):
    """Termina el «slideshow» en curso y guarda el .webm como corrida tipo 'video' — mismo tratamiento que
    capture_screenshot. ValueError claro si no había ninguna grabación arrancada."""
    b64 = await _run_js(client,
        'const state = window.__ltwVideo; if (!state) return null; '
        'clearInterval(state.interval); '
        'const blob = await new Promise((resolve) => { state.recorder.onstop = () => '
        '  resolve(new Blob(state.chunks, {type: "video/webm"})); state.recorder.stop(); }); '
        'delete window.__ltwVideo; '
        'const buf = await blob.arrayBuffer(); const bytes = new Uint8Array(buf); '
        'let binary = ""; for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]); '
        'return btoa(binary);', 20.0)
    if not b64:
        raise ValueError('No había ninguna grabación en curso')
    content = base64.b64decode(b64)
    run_id = core.uid()
    (core.ARTIFACTS / f'{run_id}.webm').write_bytes(content)
    return core.save('runs', {'id': run_id, 'type': 'video', 'case_name': case_name, 'project_id': project_id,
                              'status': 'passed', 'started_at': core.now(), 'video': f'{run_id}.webm'})


def show_run(run_doc):
    """The detail of a run (shared/execution_detail): an entry of the history by its id, or a run that was never
    saved (a try in the bench, a conversation turn) as it was executed."""
    project_id = run_doc.get('project_id') or session.active_project_id()
    if run_doc.get('id') and core.get('runs', run_doc['id']) is not None:
        execution_detail.show(project_id, run_doc['id'])
        return
    execution_detail.show(project_id, unsaved=core.run_record_parts({**run_doc, 'id': run_doc.get('id') or core.uid()}))


