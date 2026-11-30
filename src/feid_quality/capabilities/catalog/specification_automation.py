"""A test specification with how it is carried out (CR-9): trying one step, and saving the specification, its own
implementation, the test linked to it and the flow made from its proven steps — everything or nothing."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from . import materialization as _materialization
from . import test_design as _test_design
from . import workflows as _workflows
from .execution import ExecutionModel
from .requests import environment_record, run_once
from .specification_records import Specifications
from .test_design import SpecificationOut

made = materialization.from_specification
StepKind = materialization.StepKind


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- trying one step

class StepTechnical(_Input):
    kind: StepKind = StepKind.MANUAL
    technical: dict = {}


class TryInput(StepTechnical):
    environment_id: str = Field(..., max_length=36)
    name: str = Field('', max_length=250, description='Cómo se llama lo que se prueba')


class TryOutput(BaseModel):
    status: str
    error: str | None
    proof: dict | None = Field(description='Si pasó, lo que deja en la parte técnica del paso')
    execution: ExecutionModel


def _try(ctx: CapabilityContext, data: TryInput) -> TryOutput:
    """One try of a step (nothing enters the run history)."""
    environment = environment_record(ctx.connection, data.environment_id)
    if environment is None or environment['project_id'] != ctx.project_id:
        raise NotFound('Elige un ambiente del proyecto para ejecutar', environment_id=data.environment_id)
    if data.kind not in (StepKind.HTTP, StepKind.UI):
        raise InvalidValue('Un paso manual no se puede ejecutar')
    technical = materialization.clean_technical(data.kind, {k: v for k, v in data.technical.items()
                                                            if k not in materialization.PROOF_KEYS})
    name = data.name.strip() or 'Paso'
    if data.kind is StepKind.UI:
        problems = materialization.ui_steps_problems([technical])
        if problems:
            raise InvalidValue('; '.join(problems))
        spec = {'id': None, 'type': 'ui', 'name': name, 'project_id': ctx.project_id, 'steps': [technical]}
        item, model = run_once(ctx, 'ui', spec, environment, spec, project_id=ctx.project_id, executed_by=ctx.actor.id)
    else:
        item, model = run_once(ctx, 'api', technical, environment, {'name': name, 'type': 'api', **technical},
                               project_id=ctx.project_id, executed_by=ctx.actor.id)
    proven = data.kind is StepKind.HTTP and item.get('status') == 'passed'
    return TryOutput(status=item.get('status') or 'error', error=item.get('error'),
                     proof=materialization.proof(technical, environment['id']) if proven else None, execution=model)


class ProvenInput(_Input):
    steps: list[StepTechnical]


class ProvenOutput(BaseModel):
    proven: list[bool] = Field(description='En el mismo orden')


def _proven(ctx: CapabilityContext, data: ProvenInput) -> ProvenOutput:
    return ProvenOutput(proven=[materialization.is_proven(s.kind, s.technical) for s in data.steps])


# --------------------------------------------------------------------------- saving it all

class SpecificationIn(_test_design.CreateInput):
    title: str = Field(..., max_length=250)


class AutomationIn(_Input):
    steps: list[_materialization.OwnStepIn] = Field([], description='Cómo se ejecuta cada paso')
    linked_implementation_id: str | None = Field(None, max_length=36, description='La prueba suelta que lo implementa')


class SaveInput(_Input):
    specification_id: str | None = Field(None, max_length=36, description='Vacío: crea uno')
    specification: SpecificationIn
    automation: AutomationIn = AutomationIn()
    flow: bool = Field(True, description='Poner al día el flujo de sus pasos probados')


class FlowOut(BaseModel):
    id: str
    title: str


class SaveOutput(BaseModel):
    specification: SpecificationOut
    record: dict = Field(description='El caso como registro plano, con cómo se ejecuta cada paso')
    flow: FlowOut | None = Field(description='El flujo de sus pasos probados, si lo tiene')
    warning: str | None = Field(description='Por qué no se puso al día su flujo')


def _link(ctx: CapabilityContext, specification_id: str, implementation_id: str | None) -> None:
    """One standalone test implements a specification from its screen: another one stops implementing it (it stays,
    on its own)."""
    found = [i for i in materialization.implementations_of(ctx.connection, specification_id)
             if not materialization.is_own(i)]
    current = min(found, key=lambda i: i.created_at).id if found else None
    if current == implementation_id:
        return
    if current:
        _materialization._update(ctx, _materialization.UpdateInput(implementation_id=current, specification_id=None))
    if implementation_id:
        _materialization._update(ctx, _materialization.UpdateInput(implementation_id=implementation_id,
                                                                   specification_id=specification_id))


def _test(ctx: CapabilityContext, tests, specification, position: int, step, technical: dict, requirement) -> str:
    """The test of one proven step, created or brought up to date; its id."""
    code = specification.code
    criterion_ids = set(_test_design.verifies(ctx.connection, specification.id)[1])
    criterion = next((c for c in requirement.criteria if c.id in criterion_ids), None) if requirement else None
    title = made.test_title(code, position, step.action, (requirement.code or '') if requirement else '',
                            (criterion.code or '') if criterion else '')
    source = made.source_of(code, position)
    request = {k: technical.get(k) for k in materialization.REQUEST_KEYS}
    origin = {made.SOURCE: source, made.SOURCE_STEP: step.id}
    existing = made.test_of(tests, step.id, source)
    if existing is None:
        return _materialization._create(ctx, _materialization.CreateInput(
            title=title, steps=[{'kind': 'HTTP', 'technical': request}], tags=[made.TAG],
            attributes=origin)).implementation.id
    first = existing.steps[0] if existing.steps else None
    return _materialization._update(ctx, _materialization.UpdateInput(
        implementation_id=existing.id, title=title, tags=sorted({*existing.tags, made.TAG}),
        steps=[{'id': first.id if first else None, 'kind': 'HTTP',
                'technical': {**(first.technical if first else {}), **request}}],
        attributes={**existing.attributes, **origin})).implementation.id


def _flow_steps(current, made_ids: list[str], known_ids: set[str]) -> list[dict]:
    """The steps of the flow: those made from the specification follow its order in the places they had (a new one
    goes last); a step someone added by hand keeps its place."""
    kept = {s.implementation_id: s for s in current}
    taken = {s.alias for s in current}
    queue = list(made_ids)
    order = []
    for step in current:
        if step.implementation_id not in known_ids:
            order.append(step.implementation_id)
        elif queue:
            order.append(queue.pop(0))
    steps = []
    for implementation_id in order + queue:
        known = kept.get(implementation_id)
        alias = known.alias if known else next(a for a in (f'paso-{n}' for n in range(len(steps) + 1, 1000)) if a not in taken)
        taken.add(alias)
        steps.append({'id': known.id if known else None, 'alias': alias, 'implementation_id': implementation_id,
                      'environment_id': known.environment_id if known else None,
                      'enrich': [dict(op) for op in known.enrich] if known else []})
    return steps


def _flow(ctx: CapabilityContext, specification: test_design.TestSpecification) -> tuple[FlowOut | None, str | None]:
    """The flow of the specification's proven steps, created or brought up to date: its steps and name follow the
    specification; what the person configured in it (failure policy, variables, their own steps, a step's environment…) stays."""
    own = next((i for i in materialization.implementations_of(ctx.connection, specification.id)
                if materialization.is_own(i)), None)
    technical = {s.test_step_id: s for s in own.steps} if own else {}
    proven = [(position, step, technical[step.id].technical) for position, step in enumerate(specification.steps, 1)
              if step.id in technical and materialization.is_proven(technical[step.id].kind, technical[step.id].technical)]
    if not proven:
        return None, None
    if not specification.code:
        return None, 'sus pasos probados no forman un flujo: el proyecto no numera sus casos de prueba (Proyecto → Identificadores)'
    existing = next((w for w in materialization.workflows_of(ctx.connection, specification.id)
                     if w.attributes.get(made.SOURCE) == specification.code), None)
    environment_ids = [existing.environment_id if existing else None,
                       *(t.get('last_run_environment_id') for _, _, t in proven)]
    environment_id = next((i for i in environment_ids if i and (environment_record(ctx.connection, i) or {}).get('project_id')
                           == ctx.project_id), None)
    if environment_id is None:
        return None, 'sus pasos probados no forman un flujo: el ambiente donde pasaron ya no existe'
    requirement_id = _test_design.verifies(ctx.connection, specification.id)[0]
    requirement = requirements.get_requirement(ctx.connection, requirement_id) if requirement_id else None
    tests = materialization.list_implementations(ctx.connection, ctx.project_id)
    made_ids = [_test(ctx, tests, specification, position, step, request, requirement) for position, step, request in proven]
    steps = _flow_steps(existing.steps if existing else (), made_ids,
                        {t.id for t in tests if str(t.attributes.get(made.SOURCE) or '').startswith(f'{specification.code}#')})
    title = made.flow_title(specification.code, specification.title, (requirement.code or '') if requirement else '')
    try:
        if existing is None:
            out = _workflows._create(ctx, _workflows.CreateInput(
                title=title, steps=steps, environment_id=environment_id, specification_id=specification.id,
                attributes={made.SOURCE: specification.code}))
        else:
            out = _workflows._update(ctx, _workflows.UpdateInput(workflow_id=existing.id, title=title, steps=steps,
                                                                 environment_id=environment_id))
    except InvalidValue as exc:   # e.g. a step that now runs before the one its enrichment reads: the flow stays as it was
        return None, f'su flujo no se pudo poner al día: {exc.message}'
    return FlowOut(id=out.workflow.id, title=out.workflow.title), None


def _save(ctx: CapabilityContext, data: SaveInput) -> SaveOutput:
    given = data.specification
    if data.specification_id:
        fields = {k: getattr(given, k) for k in given.model_fields_set - {'id', 'schema_ref', 'source'}}
        specification_id = _test_design._update(ctx, _test_design.UpdateInput(specification_id=data.specification_id,
                                                                              **fields)).id
    else:
        specification_id = _test_design._create(ctx, _test_design.CreateInput(
            **{k: getattr(given, k) for k in given.model_fields_set})).id
    saved = test_design.get_specification(ctx.connection, specification_id)
    sent = [s.id for s in given.steps or []]   # a step whose id is taken elsewhere (an imported copy) got its own
    ids = dict(zip(sent, (s.id for s in saved.steps))) if len(sent) == len(saved.steps) else {}
    _materialization._save(ctx, _materialization.SaveInput(specification_id=specification_id, steps=[
        s.model_copy(update={'test_step_id': ids.get(s.test_step_id, s.test_step_id)}) for s in data.automation.steps]))
    linked = data.automation.linked_implementation_id
    if linked and materialization.get_implementation(ctx.connection, linked) is None:
        linked = None   # it was deleted meanwhile
    _link(ctx, specification_id, linked)
    flow, warning = _flow(ctx, saved) if data.flow else (None, None)
    ctx.touch(_test_design.SPECIFICATION, saved.id, saved.version)
    return SaveOutput(specification=_test_design._out(ctx, saved), flow=flow, warning=warning,
                      record=Specifications(ctx.connection, ctx.project_id).record(saved))


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('test_design.steps.try', 'Prueba un paso (API o navegador) contra un ambiente, sin dejarlo en el '
               'historial; si pasa, devuelve su prueba.', EffectClass.EXECUTE, TryInput, TryOutput, _try, **_REF),
    Capability('test_design.steps.proven', 'Qué pasos siguen siendo exactamente los que se probaron con éxito.',
               EffectClass.READ, ProvenInput, ProvenOutput, _proven),
    Capability('test_design.specifications.save', 'Guarda un caso de prueba con cómo se ejecuta cada paso, la prueba '
               'que lo implementa y el flujo de sus pasos probados: todo o nada.', EffectClass.WRITE, SaveInput,
               SaveOutput, _save, events=('test_specification.created', 'test_specification.updated',
                                          'test_implementation.saved', 'test_implementation.deleted',
                                          'test_workflow.saved'), **_REF),
]
