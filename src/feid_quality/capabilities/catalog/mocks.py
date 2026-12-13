"""Mock servers (WB-23): a port on this machine that answers as a component's contract says, so whoever depends on that
component (a frontend, another service, a test) can work before it exists or while it is down. What it answers with is
decided here by composing three sources (the rules are `exploration.mock_response`): a response a person pinned in a
collection, the last sample the Observador saw, and what the contract declares. The server itself knows no module."""
from __future__ import annotations

import dataclasses
import json
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.test_items import api as test_items
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

MOCK = ArtifactType.MOCK.value
rules = exploration.mock_response
STATUS_HEADER = 'x-mock-status'       # asks for another code the contract declares (a 404, a 422…)
DELAY_HEADER = 'x-mock-delay'         # asks for a delay in ms, up to what a mock may have


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class MockOut(BaseModel):
    id: str
    project_id: str
    name: str
    listen_port: int
    test_item_id: str
    component: str = Field('', description='Nombre del componente; vacío si ya no existe')
    operations: int = Field(0, description='Cuántas operaciones declara su contrato')
    routes: list[str] = Field(default_factory=list, description='«MÉTODO /ruta» de cada operación, como las escribe el contrato')
    delay_ms: int = 0
    rules: list[dict] = Field(default_factory=list, description='Sus escenarios: {method, path, repeat, when: [{source, name, op, value}], steps: [{status, body, delay_ms}]}')


def _out(ctx: CapabilityContext, mock: exploration.Mock) -> MockOut:
    component = test_items.get_item(ctx.connection, mock.test_item_id)
    operations = (component.definition.get('operations') or []) if component else []
    return MockOut(id=mock.id, project_id=mock.project_id, name=mock.name, listen_port=mock.listen_port,
                   test_item_id=mock.test_item_id, component=component.name if component else '', operations=len(operations),
                   routes=rules.known_routes(operations), delay_ms=mock.delay_ms, rules=mock.rules)


class MocksOutput(BaseModel):
    mocks: list[MockOut] = Field(description='Los más recientes primero')
    suggested_port: int = Field(description='El primer puerto que ningún tap ni mock usa')


def _mocks(ctx: CapabilityContext, data: _Input) -> MocksOutput:
    return MocksOutput(mocks=[_out(ctx, m) for m in exploration.list_mocks(ctx.connection, ctx.project_id)],
                       suggested_port=exploration.suggested_tap_port(ctx.connection))


class MockCreateInput(_Input):
    name: str = Field(..., max_length=255)
    listen_port: int
    test_item_id: str = Field(..., max_length=36, description='El componente cuyo contrato responde')


class MockOutput(BaseModel):
    mock: MockOut


def _component(ctx: CapabilityContext, test_item_id: str) -> test_items.TestItem:
    found = test_items.get_item(ctx.connection, test_item_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Componente inexistente', test_item_id=test_item_id)
    return found


def _create(ctx: CapabilityContext, data: MockCreateInput) -> MockOutput:
    component = _component(ctx, data.test_item_id)
    if not (component.definition.get('operations') or []):
        raise InvalidValue(f'El componente «{component.name}» no tiene operaciones: importa su contrato primero')
    found = exploration.create_mock(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(), **data.model_dump())
    ctx.touch(MOCK, found.id, found.revision)
    return MockOutput(mock=_out(ctx, found))


class MockRef(_Input):
    mock_id: str = Field(..., max_length=36)


class MockUpdateInput(MockRef):
    delay_ms: int = Field(0, description='Cuánto tarda en responder, salvo que un paso del escenario diga otra cosa')
    rules: list[dict] = Field(default_factory=list, description='TODOS sus escenarios: lo que no se envía no se conserva')


def _update(ctx: CapabilityContext, data: MockUpdateInput) -> MockOutput:
    mock = exploration.get_mock(ctx.connection, data.mock_id, ctx.project_id)
    component = test_items.get_item(ctx.connection, mock.test_item_id)
    declared = set(rules.known_routes((component.definition.get('operations') or []) if component else []))
    for rule in exploration.mock_rules.checked_rules(data.rules):      # the same check the store makes, to say which one fails
        if f'{rule["method"]} {rule["path"]}' not in declared:
            raise InvalidValue(f'{rule["method"]} {rule["path"]} no es una operación del contrato de «{component.name if component else "?"}»')
    found = exploration.update_mock(ctx.connection, mock.id, project_id=ctx.project_id, delay_ms=data.delay_ms, rules=data.rules,
                                    by=ctx.actor.id, at=utc_now())
    ctx.touch(MOCK, found.id, found.revision)
    return MockOutput(mock=_out(ctx, found))


class IdOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: MockRef) -> IdOutput:
    found = exploration.delete_mock(ctx.connection, data.mock_id, ctx.project_id)
    ctx.touch(MOCK, found.id)
    return IdOutput(id=found.id)


# --------------------------------------------------------------------------- answering

class RespondInput(MockRef):
    """One request the mock received."""
    method: str = Field(..., max_length=10)
    path: str = Field(..., max_length=4000)
    headers: dict[str, str] = Field(default_factory=dict, description='Con los nombres en minúsculas')
    body: str = Field('', max_length=100_000, description='El cuerpo recibido (lo que las condiciones de un escenario miran)')
    counts: dict[str, int] = Field(default_factory=dict, description='Cuántas veces contestó ya cada escenario («MÉTODO /plantilla#n»): de ahí sale su paso')


class AnswerOutput(BaseModel):
    status: int
    content_type: str
    body: str
    source: str = Field(description='rule · pinned · observed · contract · none')
    note: str = ''
    route: str = Field('', description='«MÉTODO /plantilla» que contestó, para contarla; vacío si ninguna')
    delay_ms: int = Field(0, description='Cuánto esperar antes de enviar la respuesta')


def _pinned(ctx: CapabilityContext, method: str, template: str) -> rules.Answer | None:
    """The newest response pinned, in the collections this person sees, for that operation."""
    found = None
    for _, items in exploration.collections(ctx.connection, actor_id=ctx.actor.id, project_id=ctx.project_id, include_loose=False):
        for item in items:
            answer = rules.pinned_answer(item.request, item.response, item.summary, method, template) if item.pinned else None
            if answer is not None and (found is None or item.updated_at >= found[0]):
                found = (item.updated_at, answer)
    return found[1] if found else None


def _observed(ctx: CapabilityContext, method: str, template: str) -> rules.Answer | None:
    samples = []
    for interface in exploration.list_interfaces(ctx.connection, ctx.project_id):
        if interface.method == method and interface.path_template == template:
            samples += interface.document().get('samples') or []
    return rules.observed_answer(sorted(samples, key=lambda s: s.get('at') or ''))


def _none(status: int, note: str, **extra) -> rules.Answer:
    return rules.Answer(status, 'application/json', json.dumps({'error': f'mock: {note}', **extra}, ensure_ascii=False), 'none', note)


def _answer(answer: rules.Answer, **extra) -> AnswerOutput:
    return AnswerOutput(**dataclasses.asdict(answer), **extra)


def _asked_delay(headers: dict) -> int | None:
    asked = (headers.get(DELAY_HEADER) or '').strip()
    return min(int(asked), exploration.mock_rules.MAX_DELAY_MS) if asked.isdigit() else None


def _respond(ctx: CapabilityContext, data: RespondInput) -> AnswerOutput:
    mock = exploration.get_mock(ctx.connection, data.mock_id, ctx.project_id)
    component = test_items.get_item(ctx.connection, mock.test_item_id)
    if component is None:
        return _answer(_none(503, 'el componente de este mock ya no existe'))
    operations, servers = component.definition.get('operations') or [], component.definition.get('servers') or []
    method = 'GET' if data.method.upper() == 'HEAD' else data.method.upper()
    matched = rules.match_operation(operations, method, data.path, servers)
    if matched is None:
        answer = _none(404, f'{method} {data.path} no está en el contrato de «{component.name}»', routes=rules.known_routes(operations))
        return _answer(answer, delay_ms=_asked_delay(data.headers) or mock.delay_ms)
    operation, template = matched
    route, delay = f'{method} {template}', mock.delay_ms
    wanted = data.headers.get(STATUS_HEADER, '').strip()
    query = dict(reversed(parse_qsl(urlsplit(data.path).query, keep_blank_values=True)))      # the first value of each name wins
    scenario = exploration.mock_rules.rule_for(mock.rules, method, template, query, data.headers, data.body)
    if wanted:                                  # what a call asks for beats what the mock was set up to do
        status = int(wanted) if wanted.isdigit() else -1
        answer = rules.contract_answer(operation, status) or _none(
            400, f'el contrato no declara el código {wanted} para {method} {template}', declared=rules.declared_statuses(operation))
    elif scenario:
        index, scenario = scenario
        route = f'{route}#{index}'                  # each scenario counts its own calls
        step = exploration.mock_rules.step_for(scenario, data.counts.get(route, 0))
        if step.get('body') is not None:            # its body may take values from this request
            step = {**step, 'body': exploration.mock_template.render(
                step['body'], query=query, headers=data.headers, body_text=data.body, path=rules.path_values(template, data.path, servers))}
        answer = rules.rule_answer(operation, step)
        delay = mock.delay_ms if step.get('delay_ms') is None else step['delay_ms']
    else:
        answer = (_pinned(ctx, method, template) or _observed(ctx, method, template) or rules.contract_answer(operation))
    asked = _asked_delay(data.headers)
    return _answer(answer, route=route, delay_ms=delay if asked is None else asked)


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('exploration.mocks.list', 'Los mocks del proyecto (servidores locales que responden como un contrato).',
               EffectClass.READ, _Input, MocksOutput, _mocks, **_REF),
    Capability('exploration.mocks.create', 'Registra un mock: en qué puerto escucha y el componente cuyo contrato responde.',
               EffectClass.WRITE, MockCreateInput, MockOutput, _create, **_REF),
    Capability('exploration.mocks.update', 'Fija el retardo de un mock y sus escenarios (por operación, los pasos que contesta en orden).',
               EffectClass.WRITE, MockUpdateInput, MockOutput, _update, **_REF),
    Capability('exploration.mocks.delete', 'Elimina un mock.', EffectClass.DESTRUCTIVE, MockRef, IdOutput, _delete, **_REF),
    Capability('exploration.mocks.respond', 'Lo que un mock contesta a una petición: la respuesta fijada en una colección, '
               'si no la última muestra observada y, si no, lo que el contrato declara. No cambia nada.', EffectClass.READ,
               RespondInput, AnswerOutput, _respond, **_REF),
]
