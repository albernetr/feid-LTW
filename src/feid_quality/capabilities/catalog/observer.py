"""The Observador (CR-16): what really enters and leaves each component. A tap (a proxy in front of it) or the history
feed one catalog of interfaces; each one learns its shape, can have it frozen as the baseline and says what drifted, is
compared with the contract, or becomes a regression test. The rules live in `exploration`; this composes them with the
components (test_items), the history and environments (execution) and the tests (materialization)."""
from __future__ import annotations

import json
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_items import api as test_items
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from . import materialization as _implementations
from .requests import project_environment

TAP, INTERFACE = ArtifactType.TAP.value, ArtifactType.OBSERVED_INTERFACE.value
shape = exploration.interface_shape


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- what it saw, by component

class ModulesOutput(BaseModel):
    modules: list[dict] = Field(description='{module, interfaces, calls, drift, unbaselined, last_seen, company?, owner?}')


def _modules(ctx: CapabilityContext, data: _Input) -> ModulesOutput:
    return ModulesOutput(modules=exploration.observed_modules(ctx.connection, ctx.project_id))


# --------------------------------------------------------------------------- taps

class TapOut(BaseModel):
    id: str
    project_id: str
    name: str
    company: str
    owner: str
    listen_port: int
    target: str
    test_item_id: str | None


def _tap_out(t: exploration.Tap) -> TapOut:
    return TapOut(**{name: getattr(t, name) for name in TapOut.model_fields})


class TapsOutput(BaseModel):
    taps: list[TapOut] = Field(description='Los más recientes primero')
    suggested_port: int = Field(description='El primer puerto que ningún tap usa')


def _taps(ctx: CapabilityContext, data: _Input) -> TapsOutput:
    return TapsOutput(taps=[_tap_out(t) for t in exploration.list_taps(ctx.connection, ctx.project_id)],
                      suggested_port=exploration.suggested_tap_port(ctx.connection))


class TapCreateInput(_Input):
    name: str = Field(..., max_length=255, description='El componente que se observa')
    listen_port: int
    target: str = Field(..., max_length=2000, description='Dónde responde el componente')
    scheme: str = Field('https', pattern='^https?$', description='Si la dirección no lo trae')
    company: str = Field('', max_length=255)
    owner: str = Field('', max_length=255)
    test_item_id: str | None = Field(None, max_length=36, description='El componente cuyo contrato nombra sus rutas')


class TapOutput(BaseModel):
    tap: TapOut


def _component(ctx: CapabilityContext, test_item_id: str) -> test_items.TestItem:
    found = test_items.get_item(ctx.connection, test_item_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Componente inexistente', test_item_id=test_item_id)
    return found


def _create_tap(ctx: CapabilityContext, data: TapCreateInput) -> TapOutput:
    if data.test_item_id:
        _component(ctx, data.test_item_id)
    try:
        target = execution.normalize_url(data.target, data.scheme)
        execution.split_url(target)
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    found = exploration.create_tap(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(),
                                   **{**data.model_dump(exclude={'scheme'}), 'target': target})
    ctx.touch(TAP, found.id, found.revision)
    return TapOutput(tap=_tap_out(found))


class TapRef(_Input):
    tap_id: str = Field(..., max_length=36)


class IdOutput(BaseModel):
    id: str


def _delete_tap(ctx: CapabilityContext, data: TapRef) -> IdOutput:
    found = exploration.delete_tap(ctx.connection, data.tap_id, ctx.project_id)
    ctx.touch(TAP, found.id)
    return IdOutput(id=found.id)


class RecordInput(TapRef):
    """One request and its answer, as they went through the tap."""
    method: str = Field(..., min_length=1, max_length=10)
    path: str = Field(..., max_length=4000)
    query: str = Field('', max_length=4000)
    request_text: str = ''
    status: int = 0
    response_text: str = ''
    duration_ms: float = 0.0


class LearntOutput(BaseModel):
    interface_id: str


def _record(ctx: CapabilityContext, data: RecordInput) -> LearntOutput:
    tap = exploration.get_tap(ctx.connection, data.tap_id, ctx.project_id)
    component = test_items.get_item(ctx.connection, tap.test_item_id) if tap.test_item_id else None
    templates = [o['path'] for o in (component.definition.get('operations') or [])] if component else []
    found = exploration.learn_interface(ctx.connection, by=ctx.actor.id, at=utc_now(), project_id=ctx.project_id,
                                        module=tap.name, templates=templates, origin=tap.target.rstrip('/'),
                                        **data.model_dump(exclude={'tap_id'}))
    ctx.touch(INTERFACE, found.id, found.revision)
    return LearntOutput(interface_id=found.id)


# --------------------------------------------------------------------------- the interfaces it learnt

class InterfaceRow(BaseModel):
    id: str
    module: str
    method: str
    path_template: str
    count: int
    statuses: dict[str, int]
    last_seen: str
    state: str = Field(description='sin línea base | sin cambios | N cambio(s)')


class InterfacesOutput(BaseModel):
    interfaces: list[InterfaceRow] = Field(description='Por componente, ruta y método')


def _row(found: exploration.ObservedInterface) -> dict:
    doc = found.document()
    return {'state': shape.state_of(doc), **{k: doc[k] for k in InterfaceRow.model_fields if k != 'state'}}


def _interfaces(ctx: CapabilityContext, data: _Input) -> InterfacesOutput:
    found = sorted(exploration.list_interfaces(ctx.connection, ctx.project_id),
                   key=lambda i: (i.module.lower(), i.path_template, i.method))
    return InterfacesOutput(interfaces=[InterfaceRow(**_row(i)) for i in found])


class InterfaceRef(_Input):
    interface_id: str = Field(..., max_length=64)


class InterfaceDetail(InterfaceRow):
    origin: str | None
    first_seen: str
    avg_ms: float
    non_json: int = Field(description='Respuestas (o solicitudes) que no eran JSON: no se analizan')
    query_params: dict[str, int]
    sections: list[dict] = Field(description='{label, total, fields: [{path, types, count, base, required, examples}], schema}')
    samples: list[dict] = Field(description='{at, path, query, status, request, response}, con los valores sensibles ocultos')
    baseline: dict | None = Field(description='{at, count}')
    drift: list[dict] = Field(description='{kind, where, path, detail, count, first_seen, last_seen}, lo último primero')


class InterfaceOutput(BaseModel):
    interface: InterfaceDetail


def _own(ctx: CapabilityContext, interface_id: str) -> exploration.ObservedInterface:
    found = exploration.get_interface(ctx.connection, interface_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('La interfaz no existe', interface_id=interface_id)
    return found


def _detail(found: exploration.ObservedInterface) -> InterfaceOutput:
    doc = found.document()
    baseline = doc.get('baseline')
    return InterfaceOutput(interface=InterfaceDetail(
        **_row(found), **{k: doc[k] for k in ('origin', 'first_seen', 'avg_ms', 'non_json', 'query_params', 'samples')},
        sections=shape.sections_of(doc), baseline={k: baseline[k] for k in ('at', 'count')} if baseline else None,
        drift=sorted(doc['drift'], key=lambda e: e['last_seen'], reverse=True)))


def _get(ctx: CapabilityContext, data: InterfaceRef) -> InterfaceOutput:
    found = _own(ctx, data.interface_id)
    ctx.touch(INTERFACE, found.id, found.revision)
    return _detail(found)


def _baseline(ctx: CapabilityContext, data: InterfaceRef) -> InterfaceOutput:
    found = exploration.set_interface_baseline(ctx.connection, data.interface_id, project_id=ctx.project_id,
                                               by=ctx.actor.id, at=utc_now())
    ctx.touch(INTERFACE, found.id, found.revision)
    return _detail(found)


def _forget(ctx: CapabilityContext, data: InterfaceRef) -> IdOutput:
    found = exploration.forget_interface(ctx.connection, data.interface_id, ctx.project_id)
    ctx.touch(INTERFACE, found.id)
    return IdOutput(id=found.id)


class HistoryOutput(BaseModel):
    learnt: int = Field(description='Ejecuciones nuevas de las que aprendió')


def _learn_history(ctx: CapabilityContext, data: _Input) -> HistoryOutput:
    """Each API execution of the history counts once."""
    known = exploration.observed_executions(ctx.connection, ctx.project_id)
    environments = {e.id: e.name for e in execution.list_environments(ctx.connection, ctx.project_id)}
    used = []
    for found in sorted(execution.list_executions(ctx.connection, ctx.project_id), key=lambda e: e.started_at):
        if found.id in known:
            continue
        view = execution.execution_view(found)
        request, answer = view['request'], view['response']
        if view['kind'] != 'api' or not request or answer is None:
            continue
        url, body = urlsplit(request['url']), request.get('body')
        learnt = exploration.learn_interface(
            ctx.connection, by=ctx.actor.id, at=utc_now(), project_id=ctx.project_id,
            module=environments.get(view['environment_id']) or url.netloc, method=request['method'], path=url.path,
            query=url.query, request_text=json.dumps(body) if body is not None else '', status=view['http_status'] or 0,
            response_text=answer.get('body') or '', duration_ms=view['duration_ms'] or 0, origin=f'{url.scheme}://{url.netloc}')
        ctx.touch(INTERFACE, learnt.id, learnt.revision)
        used.append(found.id)
    exploration.mark_observed(ctx.connection, ctx.project_id, used)
    return HistoryOutput(learnt=len(used))


# --------------------------------------------------------------------------- against the contract, and into a test

class CompareInput(InterfaceRef):
    test_item_id: str = Field(..., max_length=36, description='El componente con el contrato')


class CompareOutput(BaseModel):
    matched: bool = Field(description='El contrato declara esa operación')
    issues: list[str]


def _compare(ctx: CapabilityContext, data: CompareInput) -> CompareOutput:
    found, component = _own(ctx, data.interface_id), _component(ctx, data.test_item_id)
    return CompareOutput(**exploration.contract_comparison.compare(
        found.document(), list(component.definition.get('operations') or []), component.name,
        test_items.operation_response_schema))


class CaseOutput(BaseModel):
    implementation_id: str
    title: str
    environment: str = Field(description='El ambiente donde se ejecuta (el de su servidor; se crea si no había)')
    unresolved: list[str] = Field(description='Las variables que hay que completar')


def _create_case(ctx: CapabilityContext, data: InterfaceRef) -> CaseOutput:
    """A regression test from the last sample: the same request, and what it answered as what is expected."""
    found = _own(ctx, data.interface_id)
    doc = found.document()
    if not doc['samples']:
        raise PreconditionFailed('La interfaz no tiene muestras')
    if not found.origin:
        raise PreconditionFailed('No se conoce el servidor de origen de esta interfaz')
    sample = doc['samples'][-1]
    origin, _ = execution.split_url(found.origin)
    environment_id = project_environment(ctx, {'id': execution.TRANSIENT_ID, 'base_url': origin})
    answered = sample['response'] is not None
    body = shape.placeholders(sample['request']) if sample['request'] is not None else None
    technical = {'method': found.method, 'path': sample['path'], 'query': dict(parse_qsl(sample.get('query') or '', keep_blank_values=True)),
                 'headers': {}, 'body': body,
                 'assertions': materialization.snapshot_assertions(sample['status'], json.dumps(sample['response']) if answered else '',
                                                                   'structure' if answered else 'status')}
    saved = _implementations._create(ctx, _implementations.CreateInput(
        title=f'{found.method} {found.path_template} (observado)'[:250], steps=[{'kind': 'HTTP', 'technical': technical}],
        environment_id=environment_id)).implementation
    return CaseOutput(implementation_id=saved.id, title=saved.title, unresolved=execution.find_unresolved(body),
                      environment=execution.get_environment(ctx.connection, environment_id).name)


_REF = dict(requires_project=True)
_I = 'exploration.interfaces'
CAPABILITIES = [
    Capability('exploration.observed_modules', 'Lo que el Observador vio, por componente observado: interfaces, '
               'llamadas, cambios pendientes y sin línea base.', EffectClass.READ, _Input, ModulesOutput, _modules, **_REF),
    Capability('exploration.taps.list', 'Los taps del proyecto (proxies de observación).', EffectClass.READ, _Input,
               TapsOutput, _taps, **_REF),
    Capability('exploration.taps.create', 'Registra un tap: dónde escucha en esta máquina y a qué componente reenvía.',
               EffectClass.WRITE, TapCreateInput, TapOutput, _create_tap, **_REF),
    Capability('exploration.taps.delete', 'Elimina un tap; lo aprendido se conserva.', EffectClass.DESTRUCTIVE, TapRef,
               IdOutput, _delete_tap, **_REF),
    Capability('exploration.taps.record', 'El Observador aprende de una petición que pasó por un tap: la forma del '
               'JSON (valores sensibles ocultos), los códigos y, si tiene línea base, lo que cambió.', EffectClass.WRITE,
               RecordInput, LearntOutput, _record, **_REF),
    Capability(f'{_I}.list', 'Las interfaces observadas del proyecto.', EffectClass.READ, _Input, InterfacesOutput,
               _interfaces, **_REF),
    Capability(f'{_I}.get', 'Una interfaz observada: campos, schema, muestras, línea base y cambios.', EffectClass.READ,
               InterfaceRef, InterfaceOutput, _get, **_REF),
    Capability(f'{_I}.set_baseline', 'Fija la forma actual como lo conocido y aceptado; los cambios pendientes quedan '
               'aceptados.', EffectClass.WRITE, InterfaceRef, InterfaceOutput, _baseline, **_REF),
    Capability(f'{_I}.forget', 'Borra lo aprendido de una interfaz. Irreversible.', EffectClass.DESTRUCTIVE,
               InterfaceRef, IdOutput, _forget, **_REF),
    Capability(f'{_I}.learn_history', 'El Observador aprende de las ejecuciones API del historial que aún no usó.',
               EffectClass.WRITE, _Input, HistoryOutput, _learn_history, **_REF),
    Capability(f'{_I}.compare', 'Lo observado de una interfaz contra el contrato de un componente.', EffectClass.READ,
               CompareInput, CompareOutput, _compare, **_REF),
    Capability(f'{_I}.create_case', 'Crea una prueba de regresión desde la última muestra de una interfaz.',
               EffectClass.WRITE, InterfaceRef, CaseOutput, _create_case, events=('test_implementation.saved',), **_REF),
]
