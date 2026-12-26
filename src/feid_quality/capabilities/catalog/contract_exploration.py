"""The automatic exploration of a component's contract (CR-6), one step per call so whoever drives it shows its
progress and can stop between operations: plan (harvest identifiers from the listings and see what can be called),
probe one operation (its test from the contract, run for real, healed once if only the guess of where the id sits
was wrong, what it answered learnt by the Observador), the write-up, and keeping the tests. Only reads (GET) are
ever called. The rules live in `exploration.contract_probe`; the requests go by the execution engine."""
from __future__ import annotations

import json

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.test_items import api as test_items
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from . import materialization as _implementations
from .components import _component
from .requests import environment_record, run_once

probe = exploration.contract_probe


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ExplorationInput(_Input):
    test_item_id: str = Field(..., max_length=36, description='El componente cuyo contrato se explora')
    environment_id: str = Field(..., max_length=36, description='Un ambiente backend del proyecto')
    headers: dict[str, str] = Field(default_factory=dict, description='Cabeceras para cada petición (p. ej. '
                                                                     'Authorization: Bearer {{secret:NOMBRE}})')


class Operation(BaseModel):
    method: str
    path: str
    summary: str = ''


class ReadyEntry(BaseModel):
    operation: Operation
    resolved_path: str = Field(description='La ruta con sus parámetros resueltos')
    kind: str = Field(description='listing | leaf')
    listing_paths: list[str] = []


class BlockedEntry(BaseModel):
    operation: Operation
    reason: str


class PlanOutput(BaseModel):
    ready: list[ReadyEntry] = Field(description='Lecturas que se pueden llamar, en orden')
    blocked: list[BlockedEntry] = Field(description='Lecturas sin datos para sus parámetros')
    writes: int = Field(description='Escrituras del contrato: se listan, nunca se llaman aquí')


def _setup(ctx: CapabilityContext, data: ExplorationInput):
    component = _component(ctx, data.test_item_id)
    environment = environment_record(ctx.connection, data.environment_id)
    if environment is None or environment['project_id'] != ctx.project_id:
        raise NotFound('Ambiente inexistente', environment_id=data.environment_id)
    if not execution.environment_flags(environment)[0]:
        raise InvalidValue(f'El ambiente «{environment["name"]}» no está marcado como backend')
    return component, environment, list(component.definition.get('operations') or [])


def _schema(operation) -> dict | None:
    return test_items.operation_response_schema(operation, str(probe.success_status(operation)))


def _call(ctx, environment, technical, name) -> dict:
    """One request, by the engine; nothing enters the history (it is exploration, not a test result)."""
    item, _ = run_once(ctx, 'api', technical, environment, {'name': name, 'type': 'api', **technical},
                       project_id=ctx.project_id)
    return item


def _operation(operation) -> Operation:
    return Operation(method=operation['method'], path=operation['path'], summary=operation.get('summary', ''))


def _plan(ctx: CapabilityContext, data: ExplorationInput) -> PlanOutput:
    """Calls the parameterless listings to harvest real identifiers (a bare probe, without rules: only its HTTP
    outcome and body matter), then sees which reads can be called with them."""
    _, environment, operations = _setup(ctx, data)
    listings, pool, sources = {}, {}, {}
    for op in probe.harvest_sources(operations):
        schema = _schema(op)
        found = probe.listing_paths(schema) if schema else []
        listings[probe.operation_key(op)] = found
        if not found:
            continue
        try:
            answer = _call(ctx, environment, {'method': 'GET', 'path': op['path'], 'headers': dict(data.headers),
                                              'query': {}, 'body': None, 'timeout': probe.TIMEOUT}, op['path'])
            body = json.loads((answer.get('response') or {})['body'])
        except Exception:   # an unreachable listing or a body that is not JSON harvests nothing
            continue
        if answer.get('error') or not (200 <= (answer.get('http_status') or 0) < 300):
            continue
        for listing_path in found:
            try:
                values = execution.extract_path(body, probe.every_item(listing_path))
            except execution.PathError:
                continue
            values = [str(v) for v in (values if isinstance(values, list) else [values])[:probe.MAX_LISTING_SAMPLES]
                      if v is not None]
            if values:
                for key in probe.pool_keys(op['path']):
                    pool.setdefault(key, values)
                    sources.setdefault(key, op['path'])
    found = probe.plan(operations, listings, pool, sources)
    return PlanOutput(ready=[ReadyEntry(operation=_operation(e['operation']), resolved_path=e['resolved_path'],
                                        kind=e['kind'], listing_paths=e['listing_paths']) for e in found['ready']],
                      blocked=[BlockedEntry(operation=_operation(b['operation']), reason=b['reason'])
                               for b in found['blocked']],
                      writes=len(found['writes']))


class GeneratedTest(BaseModel):
    """A test the exploration built, as it would be kept."""
    name: str = Field(..., max_length=250)
    method: str
    path: str
    headers: dict[str, str] = {}
    assertions: list[dict] = []
    extract: list[dict] = []
    tags: list[str] = []
    notes: str = ''
    explorer: dict = Field(description='{module_id, operation, id_paths, id_path_attempt}')


class ProbeInput(ExplorationInput):
    entry: ReadyEntry


class ProbeOutput(BaseModel):
    operation: Operation
    test: GeneratedTest
    classification: str = Field(description='passed, o la categoría del diagnóstico (contract_mismatch, auth, '
                                            'not_found…): lo que necesita que alguien lo mire')
    status: str | None
    http_status: int | None
    error: str | None
    duration_ms: float | None
    healed: bool = Field(description='Pasó con otra ruta del identificador que ofrecía el contrato')


def _technical(case) -> dict:
    return {key: case[key] for key in ('method', 'path', 'headers', 'query', 'body', 'variables', 'assertions',
                                       'extract', 'timeout')}


def _probe(ctx: CapabilityContext, data: ProbeInput) -> ProbeOutput:
    component, environment, operations = _setup(ctx, data)
    key = f'{data.entry.operation.method} {data.entry.operation.path}'
    op = next((o for o in operations if probe.operation_key(o) == key and o['method'] == 'GET'), None)
    if op is None:
        raise NotFound('El contrato del componente no tiene esa lectura', operation=key)
    entry = {'operation': op, 'resolved_path': data.entry.resolved_path}
    case = probe.build_case(entry, _schema(op), component.id, component.name, data.headers)
    answer = _call(ctx, environment, _technical(case), case['name'])
    healed = False
    if answer['status'] != 'passed':
        retry = probe.healed(case, answer, op)
        if retry is not None:
            second = _call(ctx, environment, _technical(retry), retry['name'])
            if second['status'] == 'passed':
                case, answer, healed = retry, second, True
    _learn(ctx, component, environment, op, answer)
    return ProbeOutput(operation=_operation(op), test=GeneratedTest(**{k: case[k] for k in GeneratedTest.model_fields}),
                       classification='passed' if answer['status'] == 'passed' else execution.failure_category(answer),
                       status=answer.get('status'), http_status=answer.get('http_status'), error=answer.get('error'),
                       duration_ms=answer.get('duration_ms'), healed=healed)


def _learn(ctx, component, environment, op, answer) -> None:
    """The Observador learns the interface from what it answered (a JSON body only)."""
    try:
        body = json.loads((answer.get('response') or {})['body'])
    except (KeyError, TypeError, ValueError):
        return
    found = exploration.learn_interface(
        ctx.connection, by=ctx.actor.id, at=utc_now(), project_id=ctx.project_id, module=component.name,
        method=op['method'], path=op['path'], status=answer.get('http_status') or 0, response_text=json.dumps(body),
        duration_ms=answer.get('duration_ms') or 0, origin=environment.get('base_url', ''))
    ctx.touch(ArtifactType.OBSERVED_INTERFACE.value, found.id, found.revision)


class Probed(BaseModel):
    operation: Operation
    classification: str
    http_status: int | None = None
    error: str | None = None


class ReportInput(_Input):
    test_item_id: str = Field(..., max_length=36)
    results: list[Probed]
    blocked: list[BlockedEntry] = []


class ReportOutput(BaseModel):
    markdown: str


def _report(ctx: CapabilityContext, data: ReportInput) -> ReportOutput:
    component = _component(ctx, data.test_item_id)
    project = projects.get_project(ctx.connection, ctx.project_id)
    return ReportOutput(markdown=probe.report(
        component.name, len(component.definition.get('operations') or []), project.name if project else '',
        [r.model_dump() for r in data.results], [b.model_dump() for b in data.blocked]))


class SaveInput(_Input):
    test_item_id: str = Field(..., max_length=36)
    environment_id: str = Field(..., max_length=36, description='Donde se ejecutan por defecto')
    tests: list[GeneratedTest] = Field(..., min_length=1)


class SaveOutput(BaseModel):
    saved: int = Field(description='Pruebas creadas o actualizadas')
    tag: str = Field(description='La etiqueta que las reúne')


def _save(ctx: CapabilityContext, data: SaveInput) -> SaveOutput:
    """Keeps each test as a request of the project, updating the one an earlier exploration of the same component
    and operation left instead of piling up duplicates."""
    component = _component(ctx, data.test_item_id)
    existing = {}
    for found in materialization.list_implementations(ctx.connection, ctx.project_id):
        info = (found.attributes or {}).get('explorer') or {}
        if info and not materialization.is_own(found):
            existing.setdefault((info.get('module_id'), info.get('operation')), found.id)
    for test in data.tests:
        if test.explorer.get('module_id') != component.id:
            raise InvalidValue('Una de las pruebas es de otro componente')
        technical = {'method': test.method, 'path': test.path, 'headers': dict(test.headers), 'query': {}, 'body': None,
                     'variables': {}, 'assertions': test.assertions, 'extract': test.extract, 'timeout': probe.TIMEOUT}
        values = dict(title=test.name, steps=[{'kind': 'HTTP', 'technical': technical}],
                      environment_id=data.environment_id, tags=test.tags,
                      attributes={'module_id': component.id, 'notes': test.notes, 'explorer': test.explorer})
        current = existing.get((component.id, test.explorer.get('operation')))
        if current:
            _implementations._update(ctx, _implementations.UpdateInput(implementation_id=current, **values))
        else:
            _implementations._create(ctx, _implementations.CreateInput(**values))
    return SaveOutput(saved=len(data.tests), tag=probe.GENERATED_TAG)


_REF = dict(requires_project=True)
_X = 'exploration.contract'
CAPABILITIES = [
    Capability(f'{_X}.plan', 'Planea la exploración del contrato de un componente: llama sus listados sin '
               'parámetros para conseguir identificadores reales y dice qué lecturas se pueden llamar y cuáles no.',
               EffectClass.EXECUTE, ExplorationInput, PlanOutput, _plan, **_REF),
    Capability(f'{_X}.probe', 'Prueba una lectura del plan con lo que declara el contrato (código y schema), la '
               'corrige una vez si solo erró dónde está el identificador, y el Observador aprende la respuesta. No '
               'entra al historial.', EffectClass.EXECUTE, ProbeInput, ProbeOutput, _probe, **_REF),
    Capability(f'{_X}.report', 'El informe en Markdown de una exploración: cobertura, lo que necesita revisión y '
               'lo que no se pudo ejecutar.', EffectClass.READ, ReportInput, ReportOutput, _report, **_REF),
    Capability(f'{_X}.save', 'Guarda las pruebas de una exploración en el proyecto; las de una exploración anterior '
               'del mismo componente y operación se actualizan.', EffectClass.WRITE, SaveInput, SaveOutput, _save,
               events=('test_implementation.saved',), **_REF),
]
