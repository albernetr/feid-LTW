"""The frame every screen of the product sits in: header with the active project and the person signed in, the
grouped menu and the content column, over the design system's `app_shell`. Plus the guard every route uses
(`protected_page`) and the call to action when there is no active project (`require_project`)."""
from __future__ import annotations

import functools
import json
from contextlib import contextmanager

from fastapi.responses import RedirectResponse
from nicegui import app, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.layouts import app_shell

from .project_selector import project_selector

NAV = [
    ('Inicio', '/', 'home'), ('Resumen', '/resumen', 'monitor_heart'), ('Banco de trabajo', '/workbench', 'space_dashboard'), ('Proyectos', '/projects', 'folder_open'),
    ('Módulos', '/module-groups', 'account_tree'), ('Componentes', '/modules', 'widgets'), ('Ambientes', '/environments', 'dns'),
    ('Historias de usuario', '/stories', 'auto_stories'), ('Casos de prueba', '/test-specs', 'checklist'),
    ('Casos API', '/cases', 'http'), ('Casos UI', '/ui-cases', 'web'), ('Funcionalidades', '/features', 'flag'),
    ('Flujos', '/suites', 'playlist_play'), ('Suites', '/suite-groups', 'folder_special'), ('Conversaciones', '/chat', 'forum'), ('Observador', '/observer', 'visibility'), ('Programaciones', '/schedules', 'schedule'),
    ('Modelos de IA', '/models', 'smart_toy'), ('Variables y secuencias', '/sequences', 'numbers'), ('Conjuntos de datos', '/datasets', 'dataset'),
    ('Integraciones', '/integrations', 'extension'),
    ('Historial', '/runs', 'history'), ('Defectos', '/defects', 'bug_report'), ('Importar / Exportar', '/portable', 'swap_vert'),
    ('Reporte: Historias de usuario', '/reports/user-story', 'auto_stories'), ('Reporte: Casos de prueba', '/reports/test-case', 'checklist'),
    ('Reporte: Casos ejecutables', '/reports/case', 'science'), ('Reporte: Suites', '/reports/suite-group', 'folder_special'),
    ('Reporte: Evidencias', '/reports/evidence', 'history'), ('Reporte: Matriz de trazabilidad', '/reports/matrix', 'alt_route'),
    ('Diseñador de plantillas', '/report-designer', 'design_services'),
    ('Base de datos', '/storage', 'storage'),
]
# Agrupa el menú (ya son ~20 opciones) en secciones desplegables/replegables — NAV sigue siendo la lista plana
# y autoritativa (test_manual.py la recorre tal cual); esto solo decide cómo se presenta en el drawer.
NAV_GROUPS = [
    ('Proyecto', 'folder_open', ('/projects', '/module-groups', '/modules', '/environments')),
    ('Especificación', 'auto_stories', ('/stories', '/test-specs', '/report-designer')),
    ('Pruebas', 'science', ('/cases', '/ui-cases', '/features', '/suites', '/suite-groups', '/chat')),
    ('Automatización', 'smart_toy', ('/observer', '/schedules', '/sequences', '/datasets', '/integrations')),
    ('Resultados', 'history', ('/runs', '/defects', '/portable')),
    ('Reportes', 'summarize', ('/reports/user-story', '/reports/test-case', '/reports/case', '/reports/suite-group', '/reports/evidence', '/reports/matrix')),
    ('Configuraciones', 'settings', ('/models', '/storage')),
]

ICON_LABELS = {'delete': 'Eliminar', 'edit': 'Editar', 'play_arrow': 'Ejecutar', 'content_copy': 'Duplicar', 'arrow_upward': 'Subir',
               'arrow_downward': 'Bajar', 'close': 'Quitar', 'menu': 'Mostrar u ocultar el menú', 'add': 'Agregar'}
ARIA_SCRIPT = """<script>
(function(){const L=%s;
function fix(){document.querySelectorAll('button.q-btn:not([aria-label])').forEach(b=>{
 const i=b.querySelector('.q-icon'); if(i&&!b.querySelector('.q-btn__content > .block')){const n=i.textContent.trim(); b.setAttribute('aria-label',L[n]||n);}});}
new MutationObserver(fix).observe(document.documentElement,{childList:true,subtree:true});document.addEventListener('DOMContentLoaded',fix);})();
</script>""" % json.dumps(ICON_LABELS)



# Aire de "documento" (fondo suave + tarjetas tipo papel) — solo para frame(doc_style=True), hoy únicamente
# Historias de usuario / Casos de prueba / Plantillas, porque conceptualmente SON documentos de especificación.
# Inyectado por página (ui.add_head_html vuelve a renderizar en cada carga), nunca toca el resto de la app.
DOC_CSS = '''<style>
body{background:var(--ltw-page)}
.ltw-doc .q-card,.ltw-doc .q-table{border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.07),0 1px 2px rgba(0,0,0,.04);border:1px solid #e9eaee;overflow:hidden}
.ltw-doc .q-card+.q-card{margin-top:4px}
.ltw-doc>.q-page-title,.ltw-doc .ltw-doc-title{font-size:26px;font-weight:700;letter-spacing:-.01em;margin-bottom:2px}
.ltw-doc .ltw-doc-subtitle{color:#6b7280;font-size:14px;margin-bottom:8px}
/* ltw-live-doc: el fragmento HTML de un documento mostrado EN VIVO dentro de la app (vista previa de HU/Caso
   de prueba/Plantillas, visor interactivo) — a diferencia del documento EXPORTADO (HTML_CSS en spec_report.py,
   con su propio <head><style>), esto se inserta sin ningún CSS propio vía ui.html(), así que sin estas reglas
   un <h2>/<h3> suelto queda con el tamaño gigante por defecto del navegador. Tamaño/tipo de letra/espaciado
   son variables CSS que cada ui.html() fija inline según la preferencia guardada (ver typography_button) —
   nunca afectan el documento exportado, que siempre se ve igual para quien lo reciba.*/
.ltw-live-doc{font-family:var(--ltw-doc-font,'Segoe UI',Calibri,Arial,sans-serif);font-size:var(--ltw-doc-size,15px);line-height:1.5;color:#111827}
/* Jerarquía por nivel (h1..h6, uno por profundidad de sección/subsección anidada — ver spec_report.py:
   _render_section_html(section, level)): antes todos los niveles se veían idénticos (mismo tamaño/peso), así
   que una subsección no se distinguía de su sección — ahora cada nivel baja de tamaño/peso y se indenta un
   poco más, hasta volverse una etiqueta chica en mayúsculas para los niveles más profundos (h4+). */
.ltw-live-doc h1,.ltw-live-doc h2{font-size:calc(var(--ltw-doc-size,15px) + 3px);font-weight:600;color:#374151;
  margin:var(--ltw-doc-gap,20px) 0 8px;border-bottom:1px solid #e5e7eb;padding-bottom:4px}
.ltw-live-doc h3{font-size:calc(var(--ltw-doc-size,15px) + 1px);font-weight:600;color:#4b5563;
  margin:calc(var(--ltw-doc-gap,20px) * 0.75) 0 6px 10px;border-bottom:1px solid #eef0f2;padding-bottom:3px}
.ltw-live-doc h4,.ltw-live-doc h5,.ltw-live-doc h6{font-size:var(--ltw-doc-size,15px);font-weight:600;color:#6b7280;
  margin:calc(var(--ltw-doc-gap,20px) * 0.5) 0 4px 20px;text-transform:uppercase;letter-spacing:.03em}
.ltw-live-doc h1:first-child,.ltw-live-doc h2:first-child,.ltw-live-doc h3:first-child{margin-top:0}
.ltw-live-doc p,.ltw-live-doc ul,.ltw-live-doc ol{margin:6px 0}
.ltw-live-doc ul{list-style:disc;padding-left:22px}
.ltw-live-doc ol{list-style:decimal;padding-left:22px}
.ltw-live-doc table{width:100%;border-collapse:collapse;font-size:var(--ltw-doc-size,15px)}
.ltw-live-doc th,.ltw-live-doc td{text-align:left;padding:4px 8px;border-bottom:1px solid #e5e7eb;vertical-align:top}
.ltw-live-doc th{background:var(--ltw-surface-muted);color:#374151}
/* <details>/<summary> (Historia ligada de un Caso de prueba, ver spec_report.render_test_case_view_html): el
   triángulo nativo del navegador para expandir/colapsar también queda anulado por el reset de Quasar (mismo
   motivo que list-style:none en ol/ul más arriba) — sin esto, un <summary> se ve como texto plano sin ninguna
   pista de que se puede abrir/cerrar. Se repone a mano, rotando con [open] en vez de depender del marcador
   nativo (que varía entre navegadores).*/
.ltw-live-doc summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:6px}
.ltw-live-doc summary::-webkit-details-marker{display:none}
.ltw-live-doc summary::before{content:'▸';display:inline-block;transition:transform .15s;color:#6b7280;font-size:12px}
.ltw-live-doc details[open]>summary::before{transform:rotate(90deg)}
</style>'''


# Captura de pantalla y video «slideshow» del propio Chat/Espacio de trabajo (Fase D) — nunca Playwright (no hay
# navegador de prueba del lado del servidor para esas dos pantallas, es la UI misma de LTW), así que se hace en
# el cliente con html2canvas sobre el panel pedido. Cargado una sola vez acá, en el esqueleto compartido de
# página — no depende de qué pantalla lo necesite. «-pro»: el html2canvas original (1.4.1) no sabe parsear
# oklch() — el color que usa Tailwind/Quasar en esta misma pantalla — y tira la captura entera; el fork
# mantenido lo soporta, es reemplazo directo (mismo global `html2canvas`, confirmado probando ambos en vivo).
# Va dentro del paquete (web/static, MIT, versión 2.6.3) y lo sirve la propia aplicación: sin internet también hay captura.
STATIC_ROUTE = '/ltw-static'
HTML2CANVAS_SCRIPT = f'<script src="{STATIC_ROUTE}/html2canvas-pro.min.js"></script>'


def protected_page(route, **kwargs):
    """Like ui.page(route), but sends to /login when nobody signed in on this browser. Every route of the product
    uses it, so no new route can forget the protection."""
    def decorator(func):
        @ui.page(route, **kwargs)
        @functools.wraps(func)
        def wrapper(*args, **kw):
            if not session.current_user():
                return RedirectResponse('/login')
            return func(*args, **kw)
        return wrapper
    return decorator


def sign_out() -> None:
    session.sign_out()
    ui.navigate.to('/login')


def _header_right() -> None:
    def switch(project_id):
        session.set_active_project(project_id)
        ui.navigate.reload()
    project_selector(session.invoke, active_id=session.active_project_id(), on_switch=switch,
                     on_manage=lambda: ui.navigate.to('/projects'))
    user = session.current_user()
    if user:
        with ui.button(user['name'], icon='account_circle').props('flat dense no-caps color=grey-8'):
            with ui.menu():
                ui.menu_item('Usuarios', on_click=lambda: ui.navigate.to('/users'))
                ui.menu_item('Cerrar sesión', on_click=sign_out)


def _nav_button(label, route, icon, current, extra=''):
    selected = route == current
    ui.button(label, icon=icon, on_click=lambda r=route: ui.navigate.to(r))         .props(f'flat align=left no-caps {"color=primary" if selected else "color=grey-8"}')         .classes('w-full' + extra + (' bg-blue-50' if selected else ''))


def _drawer_content(current):
    """The same grouped menu on every screen, wide (mini, collapsible) or not. Whether a group is open is
    remembered per browser."""
    grouped_routes = {route for _, _, routes in NAV_GROUPS for route in routes}
    for label, route, icon in NAV:
        if route not in grouped_routes:
            _nav_button(label, route, icon, current)
    try:
        layout = app.storage.browser
    except Exception:
        layout = {}
    for name, group_icon, routes in NAV_GROUPS:
        items = [item for item in NAV if item[1] in routes]
        has_current = any(route == current for _, route, _ in items)
        key = f'nav_group_{name}'
        stored = layout.get(key) if hasattr(layout, 'get') else None
        with ui.expansion(name, icon=group_icon, value=has_current if stored is None else bool(stored))                 .props('dense').classes('w-full') as section:
            def remember(e, k=key):
                try:
                    layout[k] = e.value
                except Exception:
                    pass
            section.on_value_change(remember)
            for label, route, icon in items:
                _nav_button(label, route, icon, current, ' pl-2')


@contextmanager
def frame(title, current, wide=False, doc_style=False, full_width=False):
    """Page skeleton. wide=True is for work screens: the menu collapses to icons (expands on hover) and the
    content uses the whole window. doc_style=True gives the content a document look (soft background, paper
    cards), only for screens that are documents (Especificación). full_width=True gives the whole width without
    the automatic title, but keeps the normal menu."""
    with app_shell(title, app_name='Local Test Workspace', wide=wide, doc_style=doc_style, full_width=full_width,
                   header_right=_header_right, drawer_content=lambda: _drawer_content(current),
                   extra_head_html=[ARIA_SCRIPT, HTML2CANVAS_SCRIPT], doc_css=DOC_CSS, doc_class='ltw-doc'):
        for notice in session.take_notices():
            ui.notify(**notice)
        yield


def require_project(message='Primero crea y selecciona un proyecto.') -> str | None:
    """The active project's id, or None after showing the call to action to go and pick one."""
    project_id = session.active_project_id()
    if project_id:
        return project_id
    with ui.card().classes('bg-amber-50'):
        ui.label(message)
        ui.button('Ir a Proyectos', icon='folder_open', on_click=lambda: ui.navigate.to('/projects')).props('color=primary')
    return None
