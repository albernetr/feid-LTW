"""Live document typography (size, font, spacing), remembered per person; moved from the v1 (E5.4)."""
from __future__ import annotations

from nicegui import ui

from .preferences import remembered

DOC_SIZE_PX = {'small': 13, 'normal': 15, 'large': 17}


DOC_SIZE_LABELS = {'small': 'Pequeño', 'normal': 'Normal', 'large': 'Grande'}


DOC_FONT_STACKS = {'default': "'Segoe UI',Calibri,Arial,sans-serif", 'serif': "Georgia,'Times New Roman',serif", 'mono': "'Cascadia Code',Consolas,monospace"}


DOC_FONT_LABELS = {'default': 'Predeterminada', 'serif': 'Serif', 'mono': 'Monoespaciada'}


DOC_SPACING_PX = {'compact': 12, 'normal': 20, 'relaxed': 32}


DOC_SPACING_LABELS = {'compact': 'Compacto', 'normal': 'Normal', 'relaxed': 'Amplio'}


DOC_TYPOGRAPHY_DEFAULT = {'size': 'normal', 'font': 'default', 'spacing': 'normal'}


def doc_typography():
    """Devuelve (dict con 'size'/'font'/'spacing', set_fn) — mismo patrón que remembered() para cualquier otra
    preferencia de layout (compacto, modo de centro, ...), pero esta la comparten las 4 pantallas."""
    prefs, set_prefs = remembered('doc_typography', default=DOC_TYPOGRAPHY_DEFAULT)
    return (dict(prefs) if isinstance(prefs, dict) else dict(DOC_TYPOGRAPHY_DEFAULT)), set_prefs


def live_doc_html(fragment, typography):
    """Envuelve un fragmento HTML (de spec_report: render_sections_html/render_story_view_html/
    render_test_case_view_html) en el contenedor que aplica la tipografía elegida — pasar a ui.html(sanitize=False)
    tal cual (sanitize=False porque spec_report escapa con html.escape() cada valor dinámico que incrusta; con
    sanitize=True, DOMPurify recorta en silencio el atributo target de los links de campos tipo URL, ver
    spec_report._render_typed_content_html)."""
    size = DOC_SIZE_PX.get(typography.get('size'), DOC_SIZE_PX['normal'])
    font = DOC_FONT_STACKS.get(typography.get('font'), DOC_FONT_STACKS['default'])
    gap = DOC_SPACING_PX.get(typography.get('spacing'), DOC_SPACING_PX['normal'])
    return f'<div class="ltw-live-doc" style="--ltw-doc-size:{size}px;--ltw-doc-font:{font};--ltw-doc-gap:{gap}px">{fragment}</div>'


def typography_button(on_change):
    """Botón compacto (icono) + menú con 3 selects — tamaño de texto, tipo de letra, espaciado entre secciones.
    `on_change()` se llama después de cada cambio para que el caller refresque su propia vista de documento
    (el nuevo valor ya quedó guardado en remembered(), así que el próximo live_doc_html() ya lo usa)."""
    typography, set_typography = doc_typography()

    def pick(dimension, e):
        typography[dimension] = e.value
        set_typography(typography)
        on_change()
    with ui.button(icon='format_size').props('flat round dense').mark('doc-typography-button') \
            .tooltip('Tamaño de texto, tipo de letra y espaciado del documento'):
        with ui.menu().props('anchor="bottom right" self="top right" persistent'):
            with ui.column().classes('p-3 gap-2').style('min-width:220px'):
                ui.select(DOC_SIZE_LABELS, value=typography['size'], label='Tamaño de texto').props('outlined dense').classes('w-full') \
                    .mark('doc-typography-size').on_value_change(lambda e: pick('size', e))
                ui.select(DOC_FONT_LABELS, value=typography['font'], label='Tipo de letra').props('outlined dense').classes('w-full') \
                    .mark('doc-typography-font').on_value_change(lambda e: pick('font', e))
                ui.select(DOC_SPACING_LABELS, value=typography['spacing'], label='Espaciado entre secciones').props('outlined dense').classes('w-full') \
                    .mark('doc-typography-spacing').on_value_change(lambda e: pick('spacing', e))
