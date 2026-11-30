"""How the interactive viewer (spec_viewer) draws the sections of a specification report on screen; the report itself is
`representation.specification_reports` (CR-8). Everything here disappears with `app/` (CR-24)."""
import html
import json
import re
from . import core, v2_bridge

_TYPE_ES = {'functional': 'Funcional', 'regression': 'Regresión', 'smoke': 'Smoke', 'exploratory': 'Exploratorio'}
_SPEC_STATUS_ES = {'draft': 'Borrador', 'ready': 'Listo', 'automated': 'Automatizado'}


def report(kind, record, template=None):
    """The report of a v1 record (`kind`: story | test_case), as data."""
    return v2_bridge.invoke('representation.specification_reports.get', {
        'kind': kind, 'record_id': record['id'], 'document_key': (template or {}).get('id')},
        project_id=record['project_id'])['data']


def _render_content_html(content):
    e = html.escape
    if content is None:
        return '<p class="muted">No aplica a este documento.</p>'
    if isinstance(content, str):
        return f'<p>{e(content) if content else "—"}</p>'
    if isinstance(content, dict) and 'as_a' in content:
        return (f'<div class="story-card"><p><b>{e(content["title"])}</b></p><p><b>Como</b> {e(content["as_a"])}</p>'
                f'<p><b>Quiero</b> {e(content["i_want"])}</p><p><b>Para</b> {e(content["so_that"])}</p>'
                f'<p class="meta">Prioridad: {e(content["priority"])} · Estado: {e(content["status"])}</p></div>')
    if isinstance(content, dict) and 'total' in content:
        card = lambda v, l: f'<div class="card"><div class="v">{v}</div><div class="l">{e(l)}</div></div>'   # noqa: E731
        return f'<div class="cards">{card(content["total"], "Casos de prueba")}{card(content["automated"], "Automatizados")}{card(content["passing"], "Pasan")}</div>'
    if isinstance(content, list) and not content:
        return '<p class="muted">Ninguno.</p>'
    if isinstance(content, list) and 'steps' in content[0]:
        parts = []
        for tc in content:
            parts.append(f'<div class="tc"><b>{e(tc["title"])}</b> <span class="meta">{e(_TYPE_ES.get(tc.get("type"), ""))} · '
                         f'{e(core.PRIORITY_LABELS.get(tc.get("priority"), ""))} · {e(_SPEC_STATUS_ES.get(tc.get("status"), ""))}</span>')
            if tc.get('preconditions'):
                parts.append(f'<div class="meta">Precondición: {e(tc["preconditions"])}</div>')
            steps = tc.get('steps') or []
            parts.append(('<ol>' + ''.join(f'<li>{e(s.get("action", ""))} → {e(s.get("expected", ""))}</li>' for s in steps) + '</ol>')
                        if steps else '<p class="muted">Sin pasos.</p>')
            parts.append('</div>')
        return ''.join(parts)
    if isinstance(content, list) and 'status' in content[0] and 'text' in content[0]:
        # checkbox real del navegador, no un glifo de fuente (un círculo vacío "○" puede confundirse con una "O" suelta
        # según la fuente/el renderizador — un checkbox no depende de ninguna fuente y es inequívoco). Estilo en
        # línea (no una clase CSS externa): este fragmento también se incrusta tal cual en la vista de solo
        # lectura de la propia pantalla (ver render_story_view_html), que no carga HTML_CSS. Si el criterio trae
        # Dado/Cuando/Entonces (Gherkin), se muestra debajo del resumen — si no (p. ej. Definición de Listo/Hecho,
        # o un criterio "viejo" sin estructurar), solo el resumen.
        items = []
        for c in content:
            label = e(c['text']) if c.get('text') else '<i style="color:#9ca3af">(sin resumen)</i>'
            gherkin = ''
            if c.get('given') or c.get('when') or c.get('then'):
                gherkin = (f'<div style="margin:2px 0 0 24px;font-size:13px;color:#4b5563">'
                          f'<b>Dado</b> {e(c.get("given", ""))} <b>cuando</b> {e(c.get("when", ""))} <b>entonces</b> {e(c.get("then", ""))}</div>')
            items.append(f'<li style="margin:8px 0"><label style="cursor:default"><input type="checkbox" disabled{" checked" if c.get("status") == "met" else ""} '
                        f'style="margin-right:6px;vertical-align:middle"> {label}</label>{gherkin}</li>')
        return '<ul style="list-style:none;padding-left:0;margin:0">' + ''.join(items) + '</ul>'
    if isinstance(content, list) and isinstance(content[0], str):
        return '<ul>' + ''.join(f'<li>{e(c)}</li>' for c in content) + '</ul>'
    if isinstance(content, list) and 'case' in content[0]:
        rows = ''.join(f'<tr><td>{e(r["story"])}</td><td>{e(r["case"])}</td><td>{e(r["type"])}</td><td>{e(r["priority"])}</td><td>{e(r["status"])}</td></tr>' for r in content)
        return f'<table><tr><th>Historia</th><th>Caso de prueba</th><th>Tipo</th><th>Prioridad</th><th>Estado</th></tr>{rows}</table>'
    return f'<pre>{e(json.dumps(content, ensure_ascii=False, indent=2))}</pre>'


def _file_url(value):
    return f'/evidence/{value["id"]}/{value["id"]}-{value["filename"]}'


def _render_typed_content_html(content, field_type):
    """Mismo espíritu que _render_content_html, pero para los 5 tipos CUSTOM que puede declarar una plantilla
    (ver core.CUSTOM_FIELD_TYPES) — un campo fijo conocido (field_type=None) sigue usando _render_content_html."""
    e = html.escape
    if content is None:
        return '<p class="muted">No aplica a este documento.</p>'
    # El campo pudo cambiar de tipo en la Plantilla DESPUÉS de haberse guardado este valor (ver
    # core._field_impact: el dato existente nunca se migra solo) — si la forma real ya no coincide con lo
    # que el tipo ACTUAL espera, nunca intentar el render típico (revienta): mostrar el valor crudo, igual
    # criterio que _render_content_html ya usa para una forma que no reconoce.
    expected_shape = {'text': str, 'textarea': str, 'list': list, 'table': dict, 'image': dict, 'attachment': dict}
    if not isinstance(content, expected_shape.get(field_type, object)):
        return f'<pre>{e(json.dumps(content, ensure_ascii=False, indent=2))}</pre>'
    if field_type in ('text', 'textarea'):
        style = ' style="white-space:pre-wrap"' if field_type == 'textarea' else ''
        if re.fullmatch(r'https?://\S+', content.strip()):
            return f'<p{style}><a href="{e(content)}" target="_blank" rel="noopener">{e(content)}</a></p>'
        return f'<p{style}>{e(content)}</p>'
    if field_type == 'list':
        items = []
        for it in content:
            it = it if isinstance(it, dict) else {'text': str(it), 'done': False}
            label = e(it.get('text', '')) or '<i style="color:#9ca3af">(vacío)</i>'
            items.append(f'<li style="margin:4px 0"><label><input type="checkbox" disabled{" checked" if it.get("done") else ""} '
                        f'style="margin-right:6px;vertical-align:middle">{label}</label></li>')
        return '<ul style="list-style:none;padding-left:0;margin:0">' + ''.join(items) + '</ul>'
    if field_type == 'table':
        headers, rows = content.get('headers') or [], content.get('rows') or []
        head = ''.join(f'<th>{e(str(h))}</th>' for h in headers)
        body = ''.join('<tr>' + ''.join(f'<td>{e(str(c))}</td>' for c in row) + '</tr>' for row in rows)
        return f'<table><tr>{head}</tr>{body}</table>'
    if field_type == 'image':
        return f'<img src="{e(_file_url(content))}" alt="{e(content["filename"])}" style="max-width:100%;border-radius:8px">'
    if field_type == 'attachment':
        return f'<p><a href="{e(_file_url(content))}">{e(content["filename"])}</a> ({content.get("size", 0)} bytes)</p>'
    return '<p class="muted">(sin datos)</p>'


def _render_section_html(section, level=2):
    e = html.escape
    tag = f'h{min(level, 6)}'
    if section['kind'] == 'group':
        head = f'<{tag}>{e(section["label"])}</{tag}>' if section['label'] else ''
        return head + _render_sections_html(section['children'], level + 1)
    head = f'<{tag}>{e(section["label"])}</{tag}>'
    body = _render_typed_content_html(section['content'], section['field_type']) if section['field_type'] else _render_content_html(section['content'])
    return head + body


def _render_sections_html(sections, level=2):
    parts = []
    for row in core.pair_rows(sections):
        if len(row) == 2:
            cols = ''.join(f'<div style="flex:1 1 0;min-width:0">{_render_section_html(n, level)}</div>' for n in row)
            parts.append(f'<div style="display:flex;gap:16px;align-items:flex-start">{cols}</div>')
        else:
            parts.append(_render_section_html(row[0], level))
    return ''.join(parts)


def render_sections_html(sections):
    return _render_sections_html(sections)
