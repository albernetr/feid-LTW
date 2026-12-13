"""Observador (CR-16): what really enters and leaves each component — its taps, the catalog of interfaces it learnt, and
the detail of one. It talks only to capabilities; the taps run in this app (`worker.taps`)."""
from __future__ import annotations

import json

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard, local_time
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project
from feid_quality.entrypoints.worker.mocks import mocks as mock_worker
from feid_quality.entrypoints.worker.taps import taps as worker

ROUTE, DETAIL_ROUTE = '/observer', '/observer/interface'
STATE_COLOR = {'sin línea base': 'grey', 'sin cambios': 'positive'}


def _invoke(capability: str, payload: dict | None, project_id: str) -> dict:
    return session.invoke(f'exploration.{capability}', payload, project_id=project_id)


def _contracts(project_id: str) -> dict[str, str]:
    """{id: name} of the components with a catalog of operations."""
    found = session.invoke('test_items.items.list', {'kind': 'COMPONENT'}, project_id=project_id)['items']
    return {c['id']: c['name'] for c in found if c['definition'].get('operations')}


def _calls(counted: dict[str, int]) -> str:
    return ', '.join(f'{code}×{times}' for code, times in sorted(counted.items()))


# --------------------------------------------------------------------------- the page

def _module_cards(modules: list[dict], pick) -> None:
    with ui.row().classes('gap-3 flex-wrap'):
        for row in modules:
            with ui.card().classes('w-72' + (' cursor-pointer' if pick else '')) as card:
                if pick:
                    card.on('click', lambda _, module=row['module']: pick(module))
                ui.label(row['module']).classes('font-semibold')
                meta = ' · '.join(x for x in (row.get('company'), row.get('owner')) if x)
                if meta:
                    ui.label(meta).classes('text-xs text-gray-500')
                ui.label(f'{row["interfaces"]} interfaces · {row["calls"]} llamadas').classes('text-sm')
                if row['drift']:
                    ui.badge(f'{row["drift"]} cambio(s) sin aprobar', color='negative')
                elif row['unbaselined']:
                    ui.badge(f'{row["unbaselined"]} sin línea base', color='grey')
                elif row['interfaces']:
                    ui.badge('sin cambios', color='positive')


def _new_tap(project_id: str, suggested_port: int, opened: bool) -> None:
    with ui.expansion('Nuevo tap (proxy de observación)', icon='compare_arrows', value=opened).classes('w-full border rounded'):
        ui.label('Un tap escucha en tu equipo (127.0.0.1) y reenvía todo al componente destino sin modificarlo, registrando el JSON. '
                 'Apunta al tap el componente que llama, en lugar de apuntar directo al destino.').classes('text-sm text-gray-600')
        with ui.row().classes('w-full gap-3 items-start'):
            name = ui.input('Componente (nombre)').props('outlined dense').classes('w-52').mark('tap-name')
            company = ui.input('Empresa / equipo (opcional)').props('outlined dense').classes('w-52')
            owner = ui.input('Responsable (opcional)').props('outlined dense').classes('w-52')
        with ui.row().classes('w-full gap-3 items-start no-wrap'):
            port = ui.number('Puerto local', value=suggested_port, min=1024, max=65535, precision=0).props('outlined dense').classes('w-36')
            scheme = ui.select(['https', 'http'], value='https', label='Protocolo').props('outlined dense').classes('w-28')
            target = ui.input('Dirección del componente destino', placeholder='componente.ejemplo.com:8443/base') \
                .props('outlined dense').classes('grow').mark('tap-target')

            def follow(event):
                typed = (event.value or '').strip().lower()
                for candidate in ('https', 'http'):
                    if typed.startswith(candidate + '://') and scheme.value != candidate:
                        scheme.set_value(candidate)
            target.on_value_change(follow)
        contract = ui.select({'': 'Sin contrato', **_contracts(project_id)}, value='',
                             label='Contrato OpenAPI del componente (opcional: normaliza las rutas)').props('outlined dense').classes('w-96')

        def create():
            _invoke('taps.create', {'name': name.value or '', 'company': company.value or '', 'owner': owner.value or '',
                                    'listen_port': int(port.value or 0), 'target': target.value or '', 'scheme': scheme.value,
                                    'test_item_id': contract.value or None}, project_id)
            session.notify_next('Tap creado. Pulsa «Iniciar» para empezar a observar.', type='positive')
            ui.navigate.reload()
        ui.button('Crear tap', icon='add', on_click=guard(create)).props('color=primary').mark('tap-create')


def _tap_card(project_id: str, tap: dict) -> None:
    running = worker.running(tap['id'])

    def toggle():
        if worker.running(tap['id']):
            worker.stop(tap['id'])
        else:
            worker.start(tap, session.in_background('exploration.taps.record', project_id=project_id))
        ui.navigate.reload()

    def remove():
        worker.stop(tap['id'])
        _invoke('taps.delete', {'tap_id': tap['id']}, project_id)
        session.notify_next('Tap eliminado', type='positive')
        ui.navigate.reload()
    with ui.card().classes('w-full').props('flat bordered'), ui.row().classes('items-center gap-3 w-full no-wrap'):
        ui.icon('podcasts', color='positive' if running else 'grey')
        with ui.column().classes('gap-0 grow'):
            ui.label(tap['name'] + (f' · {tap["company"]}' if tap['company'] else '')).classes('font-semibold')
            ui.label(f'http://127.0.0.1:{tap["listen_port"]}  →  {tap["target"]}').classes('font-mono text-sm text-gray-600')
        calls = ui.label(f'{worker.calls(tap["id"])} llamadas' if running else 'detenido').classes('text-sm text-gray-500')
        if running:
            ui.timer(2.0, lambda: calls.set_text(f'{worker.calls(tap["id"])} llamadas'))
        ui.button('Detener' if running else 'Iniciar', icon='stop' if running else 'play_arrow', on_click=guard(toggle)) \
            .props('outline dense color=' + ('negative' if running else 'positive'))
        ui.button(icon='delete', on_click=lambda: confirm(f'¿Eliminar el tap «{tap["name"]}»? El catálogo aprendido se conserva.', remove)) \
            .props('flat round dense color=negative').tooltip('Eliminar')


# --------------------------------------------------------------------------- mocks (WB-23)

SOURCE_NAME = {'query': 'query', 'header': 'cabecera', 'body': 'cuerpo'}
OPERATOR_LABEL = {'equals': 'es igual a', 'contains': 'contiene', 'regex': 'cumple la expresión', 'exists': 'existe', 'missing': 'no existe'}
SOURCE_LABEL = {'pinned': 'fijadas', 'observed': 'observadas', 'contract': 'del contrato', 'none': 'sin ruta'}


def _new_mock(project_id: str, suggested_port: int, opened: bool) -> None:
    contracts = _contracts(project_id)
    with ui.expansion('Nuevo mock (responde como un contrato)', icon='theater_comedy', value=opened).classes('w-full border rounded'):
        ui.label('Un mock escucha en tu equipo (127.0.0.1) y responde como el contrato de un componente, sin llamar a nadie. Para cada '
                 'operación contesta, en este orden: la respuesta que fijaste en una colección, la última muestra que el Observador vio y, '
                 'si no hay ninguna, un ejemplo del contrato. Con la cabecera X-Mock-Status pides otro código que el contrato declare '
                 '(un 404, un 422…).').classes('text-sm text-gray-600')
        if not contracts:
            ui.label('Ningún componente del proyecto tiene operaciones: importa un contrato en Componentes.').classes('text-sm text-amber-700')
            return
        with ui.row().classes('w-full gap-3 items-start no-wrap'):
            name = ui.input('Nombre').props('outlined dense').classes('w-60').mark('mock-name')
            port = ui.number('Puerto local', value=suggested_port, min=1024, max=65535, precision=0).props('outlined dense').classes('w-36')
            component = ui.select(contracts, value=next(iter(contracts)), label='Componente cuyo contrato responde')                 .props('outlined dense').classes('grow').mark('mock-component')

        def create():
            _invoke('mocks.create', {'name': name.value or contracts[component.value], 'listen_port': int(port.value or 0),
                                     'test_item_id': component.value}, project_id)
            session.notify_next('Mock creado. Pulsa «Iniciar» para que responda.', type='positive')
            ui.navigate.reload()
        ui.button('Crear mock', icon='add', on_click=guard(create)).props('color=primary').mark('mock-create')


def _scenarios_dialog(project_id: str, mock: dict) -> None:
    """Its delay and scenarios: for an operation, the steps it answers in order («first a 503, then a 200»)."""
    rules = [dict(r) for r in mock['rules']]
    with ui.dialog().props('persistent') as dialog, ui.card().classes('w-[46rem] max-w-full gap-2').mark('mock-scenarios'):
        ui.label(f'Escenarios de «{mock["name"]}»').classes('text-lg font-semibold')
        ui.label('Un escenario fija, para una operación, lo que contesta en cada llamada: el primer paso a la primera, el segundo a la '
                 'segunda… y luego se queda en el último o vuelve a empezar. Un paso sin cuerpo contesta el que el contrato declara para su '
                 'código. El cuerpo puede usar valores de la petición: {{query.x}}, {{header.x}}, {{path.x}} (como {id} de la ruta), {{body.a.b}}, '
                 '{{body}}, y generar otros: {{uuid}}, {{now}}, {{timestamp}}; «{{query.x|otro}}» dice qué poner si falta. También funciones: {{upper(query.x)}}, {{concat(\'Hola \', query.x)}}, '
                 '{{add(body.n, 1)}}, {{date(now(), \'%d/%m/%Y\')}}, {{pick(\'a\', \'b\')}}… Sin escenario, '
                 'contesta lo fijado, lo observado o el contrato. Con X-Mock-Status o X-Mock-Delay, una llamada pide otro código o otra espera.').classes('text-sm text-gray-600')
        delay = ui.number('Retardo general (ms)', value=mock['delay_ms'], min=0, max=10000, precision=0).props('outlined dense').classes('w-48') \
            .mark('mock-delay')
        listing = ui.column().classes('w-full gap-1')

        def draw() -> None:
            listing.clear()
            with listing:
                if not rules:
                    ui.label('Sin escenarios').classes('text-sm text-gray-500')
                for rule in list(rules):
                    codes = ', '.join(str(step['status']) + (f' ({step["delay_ms"]} ms)' if step.get('delay_ms') else '') for step in rule['steps'])
                    with ui.row().classes('items-center gap-2 w-full no-wrap border rounded px-2'):
                        ui.label(f'{rule["method"]} {rule["path"]}').classes('font-mono text-sm')
                        when = ' y '.join(f'{SOURCE_NAME[c["source"]]} {c["name"]} {OPERATOR_LABEL[c["op"]]}' + (f' «{c["value"]}»' if c['value'] else '')
                                          for c in rule.get('when') or [])
                        ui.label((f'si {when}: ' if when else 'siempre: ') + f'{codes} · '
                                 + ('vuelve a empezar' if rule['repeat'] == 'cycle' else 'se queda en el último')).classes('text-sm text-gray-600 grow')
                        ui.button(icon='delete', on_click=lambda _=None, r=rule: (rules.remove(r), draw())) \
                            .props('flat round dense color=negative').tooltip('Quitar el escenario')
        draw()
        ui.separator()
        ui.label('Nuevo escenario').classes('font-semibold')
        with ui.row().classes('w-full gap-3 no-wrap'):
            route = ui.select(mock['routes'], value=mock['routes'][0] if mock['routes'] else None, label='Operación') \
                .props('outlined dense').classes('grow').mark('scenario-route')
            repeat = ui.select({'last': 'Se queda en el último', 'cycle': 'Vuelve a empezar'}, value='last', label='Después del último paso') \
                .props('outlined dense').classes('w-60')
        ui.label('Solo si la petición cumple (opcional; contesta el primer escenario con condiciones que se cumplan y, si ninguno, el que no tiene)')             .classes('text-sm text-gray-600')
        when_box, conditions = ui.column().classes('w-full gap-1'), []

        def add_condition() -> None:
            with when_box:
                with ui.row().classes('items-center gap-2 w-full no-wrap') as row:
                    source = ui.select(SOURCE_NAME, value='body', label='Mira').props('outlined dense').classes('w-28')
                    name = ui.input('Nombre o campo ($.a.b[0])').props('outlined dense').classes('grow')
                    operator = ui.select(OPERATOR_LABEL, value='equals', label='Compara').props('outlined dense').classes('w-48')
                    value = ui.input('Valor').props('outlined dense').classes('w-40')
                    ui.button(icon='close', on_click=lambda: (conditions.remove(entry), row.delete())).props('flat round dense')                         .tooltip('Quitar la condición')
            entry = (source, name, operator, value)
            conditions.append(entry)
        ui.button('Agregar condición', icon='filter_alt', on_click=add_condition).props('flat dense').mark('scenario-condition')
        ui.label('Lo que contesta').classes('text-sm text-gray-600')
        steps_box, steps = ui.column().classes('w-full gap-1'), []

        def add_step(status: int = 200) -> None:
            with steps_box:
                with ui.row().classes('items-center gap-2 w-full no-wrap') as row:
                    ui.label(f'Paso {len(steps) + 1}').classes('w-14 text-sm')
                    code = ui.number('Código', value=status, min=100, max=599, precision=0).props('outlined dense').classes('w-24')
                    wait = ui.number('Espera (ms)', value=None, min=0, max=10000, precision=0).props('outlined dense').classes('w-28')
                    body = ui.input('Cuerpo (vacío: el del contrato)').props('outlined dense').classes('grow')
                    ui.button(icon='close', on_click=lambda: (steps.remove(entry), row.delete())).props('flat round dense').tooltip('Quitar el paso')
            entry = (code, wait, body)
            steps.append(entry)
        add_step(503)
        add_step(200)
        ui.button('Agregar paso', icon='add', on_click=lambda: add_step()).props('flat dense')

        def add_rule() -> None:
            if not route.value or not steps:
                ui.notify('Elige una operación y al menos un paso', type='warning')
                return
            method, path = route.value.split(' ', 1)
            rule = {'method': method, 'path': path, 'repeat': repeat.value,
                    'when': [{'source': source.value, 'name': (name.value or '').strip(), 'op': operator.value, 'value': value.value or ''}
                             for source, name, operator, value in conditions],
                    'steps': [{'status': int(code.value or 0), 'delay_ms': None if wait.value in (None, '') else int(wait.value),
                               'body': body.value if (body.value or '').strip() else None} for code, wait, body in steps]}
            if not rule['when']:        # one without conditions per operation: the new one takes the place of the old
                rules[:] = [r for r in rules if (r['method'], r['path'], bool(r.get('when'))) != (method, path, False)]
            rules.append(rule)
            draw()

        def save() -> None:
            _invoke('mocks.update', {'mock_id': mock['id'], 'delay_ms': int(delay.value or 0), 'rules': rules}, project_id)
            session.notify_next('Escenarios guardados', type='positive')
            ui.navigate.reload()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Agregar el escenario', icon='playlist_add', on_click=guard(add_rule)).props('outline').mark('scenario-add')
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Guardar', icon='save', on_click=guard(save)).props('color=primary').mark('scenario-save')
    dialog.open()


def _mock_card(project_id: str, mock: dict) -> None:
    running = mock_worker.running(mock['id'])

    def toggle():
        if mock_worker.running(mock['id']):
            mock_worker.stop(mock['id'])
        else:
            mock_worker.start(mock, session.in_background('exploration.mocks.respond', project_id=project_id))
        ui.navigate.reload()

    def remove():
        mock_worker.stop(mock['id'])
        _invoke('mocks.delete', {'mock_id': mock['id']}, project_id)
        session.notify_next('Mock eliminado', type='positive')
        ui.navigate.reload()

    def served() -> str:
        calls = mock_worker.calls(mock['id'])
        return (f'{sum(calls.values())} llamadas · ' + ', '.join(f'{n} {SOURCE_LABEL.get(k, k)}' for k, n in sorted(calls.items())))             if calls else 'sin llamadas'
    with ui.card().classes('w-full').props('flat bordered').mark('mock-card'), ui.row().classes('items-center gap-3 w-full no-wrap'):
        ui.icon('theater_comedy', color='positive' if running else 'grey')
        with ui.column().classes('gap-0 grow'):
            ui.label(mock['name']).classes('font-semibold')
            ui.label(f'http://127.0.0.1:{mock["listen_port"]}  ←  contrato de {mock["component"] or "un componente que ya no existe"} '
                     f'({mock["operations"]} operaciones)' + (f' · espera {mock["delay_ms"]} ms' if mock['delay_ms'] else '')
                     + (f' · {len(mock["rules"])} escenario(s)' if mock['rules'] else '')).classes('font-mono text-sm text-gray-600')
        calls = ui.label(served() if running else 'detenido').classes('text-sm text-gray-500')
        if running:
            ui.timer(2.0, lambda: calls.set_text(served()))
        ui.button('Detener' if running else 'Iniciar', icon='stop' if running else 'play_arrow', on_click=guard(toggle))             .props('outline dense color=' + ('negative' if running else 'positive')).mark('mock-toggle')
        if running:
            ui.button(icon='restart_alt', on_click=lambda: (mock_worker.restart_counts(mock['id']), ui.notify('Los escenarios empiezan de nuevo')))\
                .props('flat round dense').tooltip('Reiniciar los escenarios (vuelven a su primer paso)')
        ui.button(icon='tune', on_click=lambda: _scenarios_dialog(project_id, mock)).props('flat round dense') \
            .tooltip('Retardo y escenarios').mark('mock-tune')
        ui.button(icon='delete', on_click=lambda: confirm(f'¿Eliminar el mock «{mock["name"]}»?', remove))             .props('flat round dense color=negative').tooltip('Eliminar')


def _learn_button(project_id: str) -> None:
    async def learn():
        learnt = (await run.io_bound(session.in_background('exploration.interfaces.learn_history', project_id=project_id)))['learnt']
        if not learnt:
            ui.notify('No hay ejecuciones nuevas que aprender', type='info')
            return
        session.notify_next(f'{learnt} ejecución(es) nuevas aprendidas del historial', type='positive')
        ui.navigate.reload()
    ui.button('Aprender del historial', icon='history', on_click=guard(learn)).props('outline') \
        .tooltip('Usa las peticiones y respuestas de tus ejecuciones registradas; cada una cuenta una sola vez')


COLUMNS = [{'name': 'module', 'label': 'Componente', 'field': 'module', 'align': 'left', 'sortable': True},
           {'name': 'method', 'label': 'Método', 'field': 'method', 'align': 'left'},
           {'name': 'path', 'label': 'Ruta', 'field': 'path', 'align': 'left'},
           {'name': 'count', 'label': 'Llamadas', 'field': 'count', 'sortable': True},
           {'name': 'codes', 'label': 'Códigos', 'field': 'codes', 'align': 'left'},
           {'name': 'seen', 'label': 'Última vez', 'field': 'seen', 'align': 'left'},
           {'name': 'state', 'label': 'Estado', 'field': 'state', 'align': 'left'}]


def _catalog(interfaces: list[dict]):
    """Draws the catalog; answers how to show only one component's."""
    with ui.row().classes('items-center gap-3'):
        module = ui.select({'': 'Todos los componentes', **{i['module']: i['module'] for i in interfaces}}, value='', label='Componente') \
            .props('outlined dense').classes('w-60').mark('observer-module')
        text = ui.input('Buscar ruta').props('outlined dense clearable').classes('w-60').mark('observer-search')

    def rows():
        return [{'id': i['id'], 'module': i['module'], 'method': i['method'], 'path': i['path_template'], 'count': i['count'],
                 'codes': _calls(i['statuses']), 'seen': local_time(i['last_seen']), 'state': i['state']}
                for i in interfaces if (not module.value or i['module'] == module.value)
                and (text.value or '').lower() in i['path_template'].lower()]
    table = ui.table(columns=COLUMNS, rows=rows(), row_key='id', pagination=15).classes('w-full').props('flat bordered')
    table.add_slot('body-cell-state', """<q-td :props="props"><q-badge :color="props.value==='sin cambios'?'positive':(props.value==='sin línea base'?'grey':'negative')">{{ props.value }}</q-badge></q-td>""")

    def refresh(_=None):
        table.rows = rows()
        table.update()
    module.on_value_change(refresh)
    text.on_value_change(refresh)
    table.on('rowClick', lambda e: ui.navigate.to(f'{DETAIL_ROUTE}?id={e.args[1]["id"]}'))
    ui.label('Haz clic en una fila para ver campos, muestras, cambios y comparación con el contrato.').classes('text-sm text-gray-500')
    return module.set_value


def observer_page() -> None:
    with frame('Observador de interfaces', ROUTE):
        project_id = require_project()
        if not project_id:
            return
        ui.label('Qué entra y qué sale de cada componente, aprendido del tráfico real (solo JSON). Pon un tap entre quien llama y el componente, '
                 'o aprende de las ejecuciones ya registradas. Fija una línea base y el observador avisa de cambios sin anuncio.').classes('text-gray-600')
        modules = _invoke('observed_modules', None, project_id)['modules']
        interfaces = _invoke('interfaces.list', None, project_id)['interfaces']
        only = {'show': None}   # known once the catalog below is drawn
        if modules:
            _module_cards(modules, (lambda module: only['show'](module)) if interfaces else None)
        found = _invoke('taps.list', None, project_id)
        _new_tap(project_id, found['suggested_port'], not found['taps'])
        for tap in found['taps']:
            _tap_card(project_id, tap)
        mocks = _invoke('mocks.list', None, project_id)
        _new_mock(project_id, mocks['suggested_port'], False)
        for mock in mocks['mocks']:
            _mock_card(project_id, mock)
        _learn_button(project_id)
        if not interfaces:
            empty_state('Todavía no se ha observado nada. Crea y arranca un tap, o aprende del historial.')
            return
        only['show'] = _catalog(interfaces)


# --------------------------------------------------------------------------- one interface

FIELD_COLUMNS = [{'name': k, 'label': label, 'field': k, 'align': 'left'} for k, label in
                 (('path', 'Campo'), ('types', 'Tipos'), ('presence', 'Presencia'), ('required', 'Obligatorio'), ('examples', 'Ejemplos'))]


def _as_json(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)


def _fields_tab(doc: dict) -> None:
    if not doc['sections']:
        ui.label('Aún no hay JSON observado en esta interfaz.').classes('text-gray-500')
    for section in doc['sections']:
        with ui.expansion(f'{section["label"]} · {section["total"]} observación(es)', icon='data_object', value=True).classes('w-full border rounded'):
            if section['total'] < 2:
                ui.label('Con una sola observación no se puede saber qué campos son obligatorios.').classes('text-xs text-amber-700')
            rows = [{'path': f['path'], 'types': ' / '.join(f['types']), 'required': '✓' if f['required'] else '',
                     'presence': f'{f["count"]}/{f["base"]}' + (f' ({round(100 * f["count"] / f["base"])}%)' if f['base'] else ''),
                     'examples': ', '.join(json.dumps(e, ensure_ascii=False) for e in f['examples'])} for f in section['fields']]
            ui.table(columns=FIELD_COLUMNS, rows=rows, row_key='path').classes('w-full').props('flat dense')
            with ui.expansion('JSON Schema observado').classes('w-full'):
                ui.code(_as_json(section['schema']), language='json').classes('w-full')


def _changes_tab(doc: dict) -> None:
    if not doc['baseline']:
        ui.label('Fija una línea base para empezar a detectar cambios: lo observado hasta ahora pasa a ser «lo conocido».').classes('text-gray-600')
        return
    ui.label(f'Línea base fijada el {local_time(doc["baseline"]["at"])} con {doc["baseline"]["count"]} llamadas.').classes('text-sm text-gray-600')
    if not doc['drift']:
        ui.label('Sin cambios respecto a la línea base.').classes('text-green-800')
    for event in doc['drift']:
        with ui.row().classes('items-start gap-2 no-wrap'):
            ui.icon('warning', color='negative')
            ui.label(f'[{event["where"]}] {event["kind"]}: {event["detail"]} — {event["count"]} vez/veces, última '
                     f'{local_time(event["last_seen"])}').classes('text-sm')


def _samples_tab(doc: dict) -> None:
    for sample in reversed(doc['samples']):
        query = f'?{sample["query"]}' if sample.get('query') else ''
        with ui.expansion(f'{local_time(sample["at"])} · {sample["path"]}{query} · {sample["status"]}').classes('w-full border rounded'):
            ui.label('Los valores sensibles aparecen como ***.').classes('text-xs text-gray-500')
            for label, value in (('Solicitud', sample['request']), ('Respuesta', sample['response'])):
                if value is not None:
                    ui.label(label).classes('font-medium')
                    ui.code(_as_json(value), language='json').classes('w-full')


def _contract_tab(doc: dict, project_id: str) -> None:
    contracts = _contracts(project_id)
    if not contracts:
        ui.label('Importa el contrato OpenAPI del componente (menú Componentes) para compararlo con lo observado.').classes('text-gray-600')
        return
    pick = ui.select(contracts, label='Contrato OpenAPI', value=next(iter(contracts))).props('outlined dense').classes('w-80')

    def compare():
        found = _invoke('interfaces.compare', {'interface_id': doc['id'], 'test_item_id': pick.value}, project_id)
        out.clear()
        with out:
            if not found['issues']:
                ui.label('Lo observado coincide con el contrato.').classes('text-green-800')
            for issue in found['issues']:
                with ui.row().classes('items-start gap-2 no-wrap'):
                    ui.icon('error_outline', color='negative' if found['matched'] else 'grey')
                    ui.label(issue).classes('text-sm')
    ui.button('Comparar con lo observado', icon='compare', on_click=guard(compare)).props('color=primary')
    out = ui.column().classes('w-full gap-1')


def _summary(doc: dict) -> str:
    text = (f'{doc["count"]} llamadas · promedio {doc["avg_ms"]} ms · códigos {_calls(doc["statuses"])}'
            f' · desde {local_time(doc["first_seen"])} hasta {local_time(doc["last_seen"])}')
    if doc['non_json']:
        text += f' · {doc["non_json"]} respuesta(s) no JSON (no analizadas)'
    if doc['query_params']:
        text += f' · parámetros de query: {", ".join(doc["query_params"])}'
    return text


def interface_detail(id: str = '') -> None:
    with frame('Interfaz observada', ROUTE):
        project_id = require_project()
        if not project_id:
            return
        ref = {'interface_id': id}
        try:
            doc = _invoke('interfaces.get', ref, project_id)['interface']
        except ValueError:
            ui.link('← Volver al Observador', ROUTE).classes('text-sm')
            ui.label('La interfaz no existe en el proyecto activo.').classes('text-amber-700')
            return
        ui.link('← Volver al Observador', ROUTE).classes('text-sm')
        with ui.row().classes('items-center gap-3'):
            ui.badge(doc['method'], color='primary').classes('text-base')
            ui.label(doc['path_template']).classes('font-mono text-lg')
            ui.label(f'· {doc["module"]}').classes('text-gray-600')
            ui.badge(doc['state'], color=STATE_COLOR.get(doc['state'], 'negative'))
        ui.label(_summary(doc)).classes('text-sm text-gray-600')

        def baseline():
            _invoke('interfaces.set_baseline', ref, project_id)
            session.notify_next('Línea base fijada: estos son los formatos aceptados', type='positive')
            ui.navigate.reload()

        def make_case():
            made = _invoke('interfaces.create_case', ref, project_id)
            holes = f'. Completa las variables: {", ".join(made["unresolved"])}' if made['unresolved'] else ''
            ui.notify(f'Caso «{made["title"]}» creado en el ambiente «{made["environment"]}»{holes}', type='positive', multi_line=True)

        def forget():
            _invoke('interfaces.forget', ref, project_id)
            session.notify_next('Interfaz olvidada', type='positive')
            ui.navigate.to(ROUTE)
        with ui.row().classes('gap-2'):
            ui.button('Aceptar cambios y fijar línea base' if doc['baseline'] and doc['drift'] else 'Fijar línea base', icon='flag',
                      on_click=guard(baseline)).props('color=primary')
            ui.button('Crear caso de regresión desde la última muestra', icon='playlist_add', on_click=guard(make_case)).props('outline')
            ui.button('Olvidar esta interfaz', icon='delete', on_click=lambda: confirm(
                'Se borra lo aprendido de esta interfaz (no afecta a tus casos).', forget, 'Olvidar')).props('flat color=negative')

        with ui.tabs().classes('w-full') as tabs:
            names = [ui.tab(t) for t in ('Campos', f'Cambios ({len(doc["drift"])})', 'Muestras', 'Contrato')]
        with ui.tab_panels(tabs, value=names[0]).classes('w-full'):
            for tab, draw in zip(names, (lambda: _fields_tab(doc), lambda: _changes_tab(doc), lambda: _samples_tab(doc),
                                         lambda: _contract_tab(doc, project_id))):
                with ui.tab_panel(tab):
                    draw()


def register() -> None:
    protected_page(ROUTE)(observer_page)
    protected_page(DETAIL_ROUTE)(interface_detail)
