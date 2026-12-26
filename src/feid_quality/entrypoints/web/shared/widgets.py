"""Small editors shared by the screens that build tests. They take
GETTERS so they keep working when the draft is replaced."""
import json

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, parse_value, show_value
from feid_quality.entrypoints.web.design_system.tokens import BORDER

_VOCABULARY: dict = {}


def _assertion_vocabulary() -> dict:
    """{types, json_types} of the rules a response is tested with (fixed: asked once)."""
    if not _VOCABULARY:
        _VOCABULARY.update(session.invoke('materialization.assertions.vocabulary'))
    return _VOCABULARY


STRING_ONLY = ('contains', 'not_contains', 'regex', 'json_regex', 'header_equals', 'header_contains', 'body_equals')
METHOD_TONE = {'GET': 'positive', 'POST': 'primary', 'PUT': 'attention', 'PATCH': 'accent', 'DELETE': 'negative'}


def status_chip(http_status, error=False):
    if error or not http_status:
        return badge('error' if error else '—', 'negative' if error else 'neutral', classes='text-xs')
    tone = 'positive' if http_status < 300 else 'warning' if http_status < 400 else 'negative'
    return badge(str(http_status), tone, classes='text-xs')


def json_box(value, on_set):
    """Editable JSON with the same fold/unfold affordances as a JSON formatter, instead of one giant textarea
    that only ever grows taller. on_set(value) runs with the parsed value whenever it changes validly."""
    def changed(e):
        content = e.content or {}
        if 'json' in content:
            on_set(content['json'])
            return
        try:
            on_set(json.loads(content.get('text') or 'null'))
        except ValueError:
            pass   # mid-edit invalid text (e.g. a trailing comma): keep the last valid value, don't discard it
    return ui.json_editor({'content': {'json': value}}, on_change=changed).classes('w-full').style('height:280px')


def assertion_rows(get_rules, get_results=lambda: [], on_change=None, get_paths=lambda: []):
    """Visual editor of assertions; shows pass/fail of the last response next to each rule.
    get_paths: () -> [(path, preview), ...] from the last response, so a JSONPath can be picked instead of typed."""
    @ui.refreshable
    def view():
        rules = get_rules()
        results = get_results()
        if not rules:
            ui.label('Sin pruebas. Agrégalas o genéralas desde la respuesta.').classes('text-gray-500 text-sm')
        line = f'1px solid {BORDER}'
        # A compact table, one line per rule (the result, its type, its fields), as the key/value tables
        table = ui.element('div').classes('w-full shrink-0').style(f'border:{line};border-radius:6px;overflow:hidden') \
            .mark('assertion-table') if rules else None
        for index, rule in enumerate(rules):
            fields = _assertion_vocabulary()['types'].get(rule['type'], {}).get('fields', [])
            with table, ui.column().classes('w-full gap-0').style(f'border-bottom:{line}' if index < len(rules) - 1 else ''):
                with ui.row().classes('w-full items-center gap-0 no-wrap'):
                    with ui.element('div').classes('flex justify-center shrink-0').style('width:30px'):
                        if index < len(results):
                            ui.icon('check_circle' if results[index]['passed'] else 'cancel',
                                    color='positive' if results[index]['passed'] else 'negative', size='xs')

                    def change_type(event, r=rule):
                        r.clear()
                        r['type'] = event.value
                        view.refresh()
                    ui.select({k: v['label'] for k, v in _assertion_vocabulary()['types'].items()}, value=rule['type'],
                              on_change=change_type).props('dense borderless options-dense') \
                        .classes('px-2 text-sm').style(f'width:34%;min-width:150px;border-left:{line}')
                    if 'path' in fields:
                        path_options = {path: f'{path}   ·   {preview}' for path, preview in get_paths()}
                        current = rule.get('path', '')
                        if current and current not in path_options:
                            path_options = {current: current, **path_options}
                        ui.select(path_options, value=current or None, with_input=True, new_value_mode='add-unique') \
                            .props('dense borderless options-dense fill-input hide-selected input-debounce=0 '
                                   'placeholder="JSONPath"') \
                            .classes('px-2 grow font-mono text-sm').style(f'border-left:{line}') \
                            .on_value_change(lambda e, r=rule: r.__setitem__('path', e.value or '')) \
                            .tooltip('Elige un campo de la última respuesta o escribe la ruta tú mismo')
                    if 'name' in fields:
                        ui.input(placeholder='Header', value=rule.get('name', '')).props('dense borderless') \
                            .classes('px-2 grow text-sm font-mono').style(f'border-left:{line}') \
                            .on_value_change(lambda e, r=rule: r.__setitem__('name', e.value))
                    if not ('path' in fields or 'name' in fields):
                        ui.space()
                    if 'expected' in fields and rule['type'] == 'json_type':
                        ui.select(list(_assertion_vocabulary()['json_types']), value=rule.get('expected')) \
                            .props('dense borderless options-dense').classes('px-2 text-sm') \
                            .style(f'width:120px;border-left:{line}') \
                            .on_value_change(lambda e, r=rule: r.__setitem__('expected', e.value))
                    elif 'expected' in fields and rule['type'] not in ('json_matches',):
                        def set_expected(e, r=rule):
                            r['expected'] = e.value if r['type'] in STRING_ONLY else parse_value(e.value)
                        ui.input(placeholder='Esperado', value=show_value(rule['expected']) if 'expected' in rule else '') \
                            .props('dense borderless').classes('px-2 text-sm font-mono') \
                            .style(f'width:140px;border-left:{line}').on_value_change(set_expected)
                    with ui.element('div').classes('flex justify-center shrink-0').style('width:32px'):
                        ui.button(icon='close', on_click=lambda _, r=rule: (rules.remove(r), view.refresh(), on_change and on_change())) \
                            .props('flat round dense size=xs color=grey').tooltip('Quitar')
                if rule['type'] == 'json_matches' or 'schema' in fields or (index < len(results) and not results[index]['passed']):
                    with ui.column().classes('w-full gap-1 px-2 pb-2').style('padding-left:38px'):
                        if rule['type'] == 'json_matches':
                            ui.label('JSON esperado').classes('text-xs text-gray-500')
                            json_box(rule.get('expected', {}), lambda v, r=rule: r.__setitem__('expected', v))
                            ui.input('Ignorar (JSONPath, coma)', value=', '.join(rule.get('ignore', []))).props('outlined dense').classes('w-full') \
                                .on_value_change(lambda e, r=rule: r.__setitem__('ignore', [p.strip() for p in (e.value or '').split(',') if p.strip()]))
                        if 'schema' in fields:
                            ui.label('JSON Schema').classes('text-xs text-gray-500')
                            json_box(rule.get('schema', {}), lambda v, r=rule: r.__setitem__('schema', v))
                            ui.input('Ignorar (JSONPath, coma)', value=', '.join(rule.get('ignore', []))).props('outlined dense').classes('w-full') \
                                .on_value_change(lambda e, r=rule: r.__setitem__('ignore', [p.strip() for p in (e.value or '').split(',') if p.strip()])) \
                                .tooltip('Lo deja fuera del schema (ni requerido ni validado) — útil para campos volátiles como fechas')
                        if index < len(results) and not results[index]['passed']:
                            ui.label('→ obtenido: ' + show_value(results[index]['actual'])[:200]).classes('text-xs text-red-700 whitespace-pre-wrap')
        ui.button('Agregar prueba', icon='add', on_click=lambda: (rules.append({'type': 'status', 'expected': 200}), view.refresh(), on_change and on_change())).props('flat dense color=primary size=sm')
    view()
    return view
