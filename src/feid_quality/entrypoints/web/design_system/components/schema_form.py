"""A capture form drawn from a `FieldSchema` (E5.5): the sections and fields of its `capture_layout`, each field
with the widget its type (or the layout's `field_type`) asks for. Knows nothing about requirements or test cases:
a FIELD whose key is not a schema field (title, criteria…, the core fields of the artifact) is drawn by the
caller through `slots`. Values live in `values` (the record's `attributes`), edited in place."""
from __future__ import annotations

import json
from typing import Callable

from nicegui import ui

from .editors import _custom_file_editor, custom_list_editor, custom_table_editor

_SPAN = {'half': 6, 'full': 12}


def widget_of(field: dict, attributes: dict) -> str:
    """The widget a field is edited with: the layout's choice if it made one, otherwise what its type implies."""
    chosen = attributes.get('field_type')
    if chosen:
        return chosen
    kind = field.get('type', 'STRING')
    if field.get('allowed_values'):
        return 'radio'
    if kind == 'STRING':
        return 'textarea'
    if kind in ('INTEGER', 'DECIMAL'):
        return 'number'
    if kind == 'BOOLEAN':
        return 'boolean'
    if kind in ('DATE', 'TIME', 'DATETIME'):
        return 'date_text'
    if kind == 'LIST':
        return 'bullet_list'
    if kind == 'ARRAY' and field.get('item_type') == 'DICTIONARY':
        keys = {p['key'] for p in field.get('properties') or []}
        return 'checklist' if keys >= {'text', 'done'} else 'json'
    if kind == 'FILE':
        return 'attachment'
    return 'json'


def _span(attributes: dict) -> int:
    return attributes.get('col_span') or _SPAN.get(attributes.get('width') or 'full', 12)


class SchemaForm:
    """`draw` the whole form, or `grid` the elements of one of its `sections`, wherever the caller puts each one."""

    def __init__(self, layout: dict, fields: list[dict], values: dict, slots: dict[str, Callable[[dict], None]] | None = None,
                 on_change: Callable[[], None] | None = None):
        self.layout = layout or {}
        self.fields = {f['key']: f for f in fields}
        self.values = values
        self.slots = slots or {}
        self.on_change = on_change or (lambda: None)

    def sections(self) -> list[dict]:
        """{id, label, icon, children} of each one; what is not in any goes together in the first."""
        body = self.layout.get('body') or []
        loose = [e for e in body if e.get('kind') != 'CONTAINER']
        found = [{'id': 'general', 'label': 'General', 'icon': 'edit_note', 'children': loose}] if loose else []
        for n, element in enumerate(e for e in body if e.get('kind') == 'CONTAINER'):
            attributes = element.get('attributes') or {}
            found.append({'id': element.get('id') or f'section-{n}', 'label': attributes.get('label') or f'Sección {n + 1}',
                          'icon': attributes.get('icon') or 'folder', 'children': element.get('children') or []})
        return found

    def draw(self) -> None:
        sections = self.sections()
        if not sections:
            ui.label('Este esquema no tiene secciones todavía.').classes('text-sm text-gray-400')
        for section in sections:
            with ui.card().classes('w-full gap-2').mark(f'schema-form-section-{section["id"]}'):
                with ui.row().classes('items-center gap-2'):
                    ui.icon(section['icon']).classes('text-gray-500')
                    ui.label(section['label']).classes('font-semibold')
                self.grid(section['children'])

    def grid(self, children: list):
        with ui.element('div').classes('grid grid-cols-12 gap-3 w-full'):
            for child in children:
                attributes = child.get('attributes') or {}
                with ui.element('div').style(f'grid-column: span {_span(attributes)} / span {_span(attributes)}'):
                    if child.get('kind') == 'CONTAINER':
                        ui.label(attributes.get('label') or '').classes('text-sm font-medium text-gray-600')
                        self.grid(child.get('children') or [])
                    elif child.get('kind') == 'FIELD':
                        self._field(attributes)

    def _field(self, attributes: dict):
        key = attributes.get('field_key') or ''
        if key in self.slots:
            self.slots[key](attributes)
            return
        field = self.fields.get(key)
        if field is None:
            ui.label(f'«{attributes.get("label") or key}»: este campo no está en el esquema.') \
                .classes('text-xs text-gray-400')
            return
        self.field_widget(field, attributes)

    def field_widget(self, field: dict, attributes: dict | None = None):
        """One schema field with its widget; also usable on its own by a caller that places a field itself."""
        attributes = attributes or {}
        key, label = field['key'], attributes.get('label') or field['label']
        widget = widget_of(field, attributes)
        values = self.values
        hint = field.get('description') or ''

        def put(value):
            values[key] = value
            self.on_change()

        mark = f'schema-field-{key}'
        if widget in ('text', 'textarea'):
            box = ui.input(label, value=values.get(key) or '') if widget == 'text' else \
                ui.textarea(label, value=values.get(key) or '').props('autogrow')
            box.props('outlined dense').classes('w-full').mark(mark).on_value_change(lambda e: put(e.value))
            if hint:
                box.props(f'hint="{hint}"')
        elif widget == 'radio':
            options = list(attributes.get('options') or field.get('allowed_values') or [])
            ui.label(label).classes('text-sm text-gray-600')
            ui.radio(options, value=values.get(key) or None).props('inline').mark(mark) \
                .on_value_change(lambda e: put(e.value or ''))
        elif widget == 'number':
            integer = field.get('type') == 'INTEGER'
            ui.number(label, value=values.get(key), format='%d' if integer else None) \
                .props('outlined dense clearable').classes('w-full').mark(mark) \
                .on_value_change(lambda e: put(None if e.value is None else (int(e.value) if integer else e.value)))
        elif widget == 'boolean':
            ui.checkbox(label, value=bool(values.get(key))).mark(mark).on_value_change(lambda e: put(e.value))
        elif widget == 'date_text':
            ui.input(label, value=values.get(key) or '', placeholder='AAAA-MM-DD').props('outlined dense') \
                .classes('w-full').mark(mark).on_value_change(lambda e: put(e.value or None))
        elif widget in ('list', 'checklist', 'bullet_list'):
            ui.label(label).classes('text-sm text-gray-600')
            with ui.column().classes('w-full gap-1').mark(mark):
                custom_list_editor(values, key, self.on_change, with_done=widget != 'bullet_list')
        elif widget == 'table':
            ui.label(label).classes('text-sm text-gray-600')
            with ui.column().classes('w-full gap-1').mark(mark):
                custom_table_editor(values, key, self.on_change)
        elif widget in ('image', 'attachment'):
            ui.label(label).classes('text-sm text-gray-600')
            with ui.column().classes('w-full gap-1').mark(mark):
                _custom_file_editor(values, key, self.on_change, 'image/*' if widget == 'image' else '*')
        else:   # JSON without a declared shape: edited as text, kept as JSON when it parses
            def parse(text):
                try:
                    put(json.loads(text) if text.strip() else None)
                except ValueError:
                    pass
            ui.textarea(label, value=json.dumps(values.get(key), ensure_ascii=False, indent=2)
                        if values.get(key) is not None else '').props('outlined dense autogrow').classes('w-full font-mono') \
                .mark(mark).on_value_change(lambda e: parse(e.value))


def declared_values(fields: list[dict], values: dict) -> dict:
    """Only what the schema declares (plus the migration's `legacy`), so a value of another schema never travels."""
    keys = {f['key'] for f in fields}
    kept = {k: v for k, v in values.items() if k in keys}
    if values.get('legacy'):
        kept['legacy'] = values['legacy']
    return kept


def placed_keys(elements) -> set:
    """The keys of the fields a capture layout places, at any depth."""
    keys = set()
    for element in elements or []:
        if element.get('kind') == 'FIELD':
            keys.add((element.get('attributes') or {}).get('field_key'))
        keys |= placed_keys(element.get('children'))
    return keys
