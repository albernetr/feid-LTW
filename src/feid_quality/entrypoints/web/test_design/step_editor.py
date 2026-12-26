"""How one step of a test case is carried out: its type, its technical part and a try against an environment."""
from __future__ import annotations

import json

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import dict_editor, guard
from feid_quality.entrypoints.web.shared import execution_detail
from feid_quality.entrypoints.web.shared.widgets import assertion_rows
from feid_quality.shared_kernel.http import HTTP_METHODS

KIND_LABELS = {'MANUAL': 'Manual', 'HTTP': 'API', 'UI': 'UI (navegador)', 'CONVERSATION': 'Conversación'}
EDITABLE_KINDS = ('MANUAL', 'HTTP', 'UI')
_STEP_LOCATOR_LABELS = {'label': 'Etiqueta (label)', 'text': 'Texto', 'role': 'Rol ARIA', 'testid': 'data-testid', 'placeholder': 'Placeholder'}
_STEP_ROLES = ['button', 'link', 'heading', 'textbox', 'checkbox', 'combobox', 'listitem', 'row', 'cell', 'tab', 'dialog', 'img']
_STEP_FIELD_LABELS = {'url': 'URL o ruta', 'value': 'Valor', 'expected': 'Esperado'}
_PROOF_KEYS = ('last_run_status', 'last_run_environment_id', 'last_run_snapshot')
_ACTIONS: dict = {}


def _ui_actions() -> dict:
    """{action: {label, needs}} of a browser step (fixed: asked once)."""
    if not _ACTIONS:
        _ACTIONS.update(session.invoke('materialization.ui_steps.vocabulary')['actions'])
    return _ACTIONS


def _technical_editor(step_type, technical):
    """The technical part of a step: the same shape and editors as an executable test."""
    if step_type == 'MANUAL':
        ui.label('Un paso manual no tiene parte técnica.').classes('text-sm text-gray-400')
        return
    if step_type == 'HTTP':
        technical.setdefault('method', 'GET'); technical.setdefault('path', '')
        technical.setdefault('headers', {}); technical.setdefault('query', {}); technical.setdefault('variables', {})
        technical.setdefault('extract', []); technical.setdefault('assertions', [])
        with ui.row().classes('gap-2 w-full items-start'):
            ui.select(list(HTTP_METHODS), value=technical.get('method', 'GET'), label='Método').props('outlined dense').classes('w-32') \
                .mark('spec-step-method').on_value_change(lambda e: technical.__setitem__('method', e.value))
            ui.input('Ruta', value=technical.get('path', '')).props('outlined dense').classes('grow').mark('spec-step-path') \
                .on_value_change(lambda e: technical.__setitem__('path', e.value))
        ui.label('Headers').classes('text-sm font-semibold mt-2'); dict_editor(technical['headers'], 'Header', 'Valor')
        ui.label('Query').classes('text-sm font-semibold mt-2'); dict_editor(technical['query'], 'Parámetro', 'Valor')
        ui.label('Variables').classes('text-sm font-semibold mt-2'); dict_editor(technical['variables'], 'Nombre', 'Valor')
        body_box = ui.textarea('Body JSON (opcional)', value=json.dumps(technical['body'], indent=2, ensure_ascii=False)
                               if technical.get('body') is not None else '').props('outlined autogrow').classes('w-full font-mono mt-2') \
            .mark('spec-step-body')

        def keep_body():
            text = (body_box.value or '').strip()
            try:
                technical['body'] = json.loads(text) if text else None
            except ValueError:
                raise ValueError('El body del paso no es JSON válido: no se guardó el cambio.')
        body_box.on('blur', guard(keep_body))
        ui.label('Aserciones').classes('text-sm font-semibold mt-2')
        assertion_rows(lambda: technical['assertions'])
    elif step_type == 'UI':
        actions = _ui_actions()
        technical.setdefault('action', 'click')

        @ui.refreshable
        def action_fields():
            needs = actions[technical['action']]['needs']
            if 'locator' in needs:
                spec = technical.setdefault('locator', {'by': 'label', 'value': ''})
                ui.select(_STEP_LOCATOR_LABELS, value=spec.get('by', 'label'), label='Ubicar por') \
                    .props('outlined dense').classes('w-44').on_value_change(
                        lambda e, sp=spec: (sp.clear(), sp.__setitem__('by', e.value), action_fields.refresh()))
                if spec.get('by') == 'role':
                    ui.select(_STEP_ROLES, value=spec.get('role'), label='Rol', with_input=True, new_value_mode='add-unique') \
                        .props('outlined dense').classes('w-36').on_value_change(lambda e, sp=spec: sp.__setitem__('role', e.value))
                    ui.input('Nombre accesible', value=spec.get('value', '')).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, sp=spec: sp.__setitem__('value', e.value))
                else:
                    ui.input('Valor del locator', value=spec.get('value', '')).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, sp=spec: sp.__setitem__('value', e.value))
            for field in ('url', 'value', 'expected'):
                if field in needs:
                    ui.input(_STEP_FIELD_LABELS[field], value=str(technical.get(field, ''))).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, f=field: technical.__setitem__(f, e.value))
        with ui.row().classes('gap-2 w-full items-start'):
            ui.select({k: v['label'] for k, v in actions.items()}, value=technical['action'], label='Acción') \
                .props('outlined dense').classes('w-52').mark('spec-step-ui-action').on_value_change(
                    lambda e: (technical.__setitem__('action', e.value), action_fields.refresh()))
            action_fields()


def step_how(context, how) -> None:
    """Inside a step's dialog; `how` {kind, technical} is edited in place (the dialog keeps it only if accepted)."""
    technical = how.setdefault('technical', {})
    ui.label('Cómo se ejecuta').classes('text-sm font-semibold')
    kinds = [*EDITABLE_KINDS, *([how['kind']] if how['kind'] not in EDITABLE_KINDS else [])]
    kind = ui.select({k: KIND_LABELS[k] for k in kinds}, value=how['kind'], label='Tipo').props('outlined dense') \
        .classes('w-48').mark('spec-step-type')

    @ui.refreshable
    def technical_section():
        _technical_editor(kind.value, technical)

    def on_kind(e):
        how['kind'] = e.value
        technical.clear()   # what one kind needs means nothing to another
        technical_section.refresh()
    kind.on_value_change(on_kind)
    technical_section()

    async def try_step():
        if not environment.value:
            raise ValueError('Elige un ambiente para ejecutar')
        title = context.form.values()['title'] if context.form else ''
        with ui.dialog() as busy, ui.card():
            ui.spinner(size='lg')
            ui.label('Ejecutando…')
        busy.open()
        try:
            out = await run.io_bound(session.in_background('test_design.steps.try', {
                'kind': kind.value, 'technical': technical, 'environment_id': environment.value, 'name': title},
                project_id=context.project_id))
        finally:
            busy.close()
        for key in _PROOF_KEYS:
            technical.pop(key, None)
        technical.update(out['proof'] or {})
        execution_detail.show(context.project_id, unsaved=out['execution'])

    environments = session.invoke('execution.environments.list', project_id=context.project_id)['environments']
    if environments:
        with ui.row().classes('gap-2 items-center mt-2'):
            environment = ui.select({e['id']: e['name'] for e in environments}, label='Ambiente').props('outlined dense') \
                .classes('w-48').mark('spec-step-env')
            ui.button('Ejecutar este paso', icon='play_arrow', on_click=guard(try_step)).props('outline color=positive') \
                .bind_visibility_from(kind, 'value', lambda v: v in ('HTTP', 'UI')).mark('spec-step-run')


def badges(context, steps) -> dict[str, str]:
    """{step id: label} of the steps that something carries out («API ✓»: proven as it is)."""
    carried = [(s['id'], context.how[s['id']]) for s in steps
               if context.how.get(s['id'], {}).get('kind', 'MANUAL') != 'MANUAL']
    if not carried:
        return {}
    proven = session.invoke('test_design.steps.proven', {'steps': [how for _, how in carried]})['proven']
    return {step_id: KIND_LABELS[how['kind']] + (' ✓' if ok else '') for (step_id, how), ok in zip(carried, proven)}
