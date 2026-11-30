"""Workflow capabilities (materialization, E6.3c-1): a v1 «Flujo», implementations run in order with data passed
from step to step. A workflow may IMPLEMENT a test specification, at the version it was written against."""
from __future__ import annotations

import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .runs import drawn_row
from .specification_records import last_run_data, latest_decisive, runs_of

WORKFLOW = ArtifactType.TEST_WORKFLOW.value
SPECIFICATION = ArtifactType.TEST_SPECIFICATION.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class StepIn(_Input):
    id: str | None = Field(None, max_length=36)
    alias: str = Field('', max_length=64, description='Vacío: se deriva del nombre de su caso')
    implementation_id: str = Field(..., max_length=36)
    environment_id: str | None = Field(None, max_length=36)
    enrich: list[dict] = []


class DrawIn(_Input):
    alias: str = Field(..., max_length=64)
    dataset_id: str | None = Field(None, max_length=36)
    dataset: str = Field('', max_length=255, description='El nombre del conjunto, si no se da su id')


class DrawOut(BaseModel):
    alias: str
    dataset_id: str
    dataset: str = Field(description='El nombre del conjunto')


class StepOut(BaseModel):
    id: str
    position: int
    alias: str
    implementation_id: str
    environment_id: str | None
    enrich: list[dict]


class WorkflowOut(BaseModel):
    id: str
    project_id: str
    title: str
    version: int
    environment_id: str | None
    specification_id: str | None
    specification_version: int | None
    standalone: bool
    on_failure: str
    retries: int
    retry_delay_s: float
    variables: dict
    seq_start: int | None
    draws: list[DrawOut]
    steps: list[StepOut]
    attributes: dict
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def _out(ctx: CapabilityContext, w: materialization.TestWorkflow, names: dict | None = None) -> WorkflowOut:
    if names is None:
        names = _dataset_names(ctx) if w.draws else {}
    return WorkflowOut(
        id=w.id, project_id=w.project_id, title=w.title, version=w.version, environment_id=w.environment_id,
        specification_id=w.specification_id, specification_version=w.specification_version, standalone=w.standalone,
        on_failure=w.on_failure.value, retries=w.retries, retry_delay_s=w.retry_delay_s, variables=w.variables,
        seq_start=w.seq_start, 
        draws=[DrawOut(alias=d.alias, dataset_id=d.dataset_id, dataset=names.get(d.dataset_id, '')) for d in w.draws],
        steps=[StepOut(**s.snapshot()) for s in w.steps], attributes=w.attributes, created_by=w.created_by,
        created_at=w.created_at, updated_by=w.updated_by, updated_at=w.updated_at)


def _dataset_names(ctx: CapabilityContext) -> dict[str, str]:
    return {d.id: d.name for d in execution.list_datasets(ctx.connection, ctx.project_id)}


def _workflow(ctx: CapabilityContext, workflow_id: str) -> materialization.TestWorkflow:
    found = materialization.get_workflow(ctx.connection, workflow_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Flujo inexistente', workflow_id=workflow_id)
    return found


def _check_steps(ctx: CapabilityContext, steps: list[StepIn]) -> None:
    """Each step runs a case of the project; a step without a name takes one from its case's title."""
    taken = [step.alias.strip() for step in steps if step.alias.strip()]
    for index, step in enumerate(steps, 1):
        found = materialization.get_implementation(ctx.connection, step.implementation_id)
        if found is None:
            raise InvalidValue(f'Paso {index}: caso inexistente')
        if found.project_id != ctx.project_id:
            raise InvalidValue(f'Paso {index}: el caso no pertenece al proyecto del flujo')
        if not step.alias.strip():
            step.alias = materialization.slugify_alias(found.title or 'paso', taken)
            taken.append(step.alias)
        if step.environment_id:
            _check_environment(ctx, step.environment_id, f'Paso {index}: ')


def _check_environment(ctx: CapabilityContext, environment_id: str | None, where: str = '') -> None:
    """The flow's environment (and a step's own one) exists and is of the flow's project."""
    found = execution.get_environment(ctx.connection, environment_id) if environment_id else None
    if found is None:
        raise InvalidValue(f'{where}ambiente inexistente' if where else 'Ambiente inexistente')
    if found.project_id != ctx.project_id:
        raise InvalidValue(f'{where}el ambiente no pertenece al proyecto del flujo' if where
                           else 'El ambiente no pertenece al proyecto activo')


def _check_draws(ctx: CapabilityContext, draws: list) -> None:
    """Each draw takes its rows from a dataset of the project: its id, or its name (ignoring capitalization)."""
    known = _dataset_names(ctx) if draws else {}
    for index, draw in enumerate(draws, 1):
        if not draw.dataset_id and draw.dataset.strip():
            found = execution.find_dataset(ctx.connection, ctx.project_id, draw.dataset)
            draw.dataset_id = found.id if found else draw.dataset
        if draw.dataset_id and draw.dataset_id not in known:
            raise InvalidValue(f'Sorteo {index} («{draw.alias}»): el conjunto de datos «{draw.dataset or draw.dataset_id}» '
                               'no existe en este proyecto')


def _check_feature(ctx: CapabilityContext, attributes: dict | None) -> None:
    """The Funcionalidad a flow validates (attributes.feature_id), if any, is of the project."""
    feature_id = (attributes or {}).get('feature_id')
    if not feature_id:
        return
    found = projects.get_feature(ctx.connection, feature_id)
    if found is None:
        raise InvalidValue('Funcionalidad inexistente')
    if found.project_id != ctx.project_id:
        raise InvalidValue('La funcionalidad no pertenece al proyecto activo')


def _check(ctx: CapabilityContext, data: BaseModel, given: set[str]) -> None:
    if 'environment_id' in given:
        _check_environment(ctx, data.environment_id)
    if 'steps' in given:
        _check_steps(ctx, data.steps or [])
    if 'draws' in given:
        _check_draws(ctx, data.draws or [])
    if 'attributes' in given:
        _check_feature(ctx, data.attributes)


def _specification(ctx: CapabilityContext, specification_id: str | None):
    if not specification_id:
        return None
    found = test_design.get_specification(ctx.connection, specification_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Caso de prueba inexistente', specification_id=specification_id)
    return found.id, found.version


def _first_version(ctx: CapabilityContext, workflow_id: str) -> int:
    history = traceability.artifact_history(ctx.connection, WORKFLOW, workflow_id)
    return history[-1].version + 1 if history else 1


def link_workflow_specification(ctx: CapabilityContext, workflow: materialization.TestWorkflow) -> None:
    targets = [(SPECIFICATION, workflow.specification_id, workflow.specification_version)] if workflow.specification_id else []
    traceability.set_outgoing_links(ctx.connection, project_id=workflow.project_id,
                                    link_type=traceability.LinkType.IMPLEMENTS, source_type=WORKFLOW,
                                    source_id=workflow.id, source_version=workflow.version, targets=targets,
                                    by=ctx.actor.id, at=utc_now())


def _versioned(ctx: CapabilityContext, before, after, summary: str) -> None:
    if before is not None and after.version == before.version:
        ctx.touch(WORKFLOW, after.id, after.version)
        return
    ctx.record_version(WORKFLOW, after.id, after.version, after.snapshot(), summary)
    link_workflow_specification(ctx, after)
    ctx.emit('test_workflow.saved', WORKFLOW, after.id, {'version': after.version})


class WriteInput(_Input):
    title: str = Field(..., max_length=250)
    steps: list[StepIn]
    environment_id: str | None = Field(None, max_length=36)
    specification_id: str | None = Field(None, max_length=36, description='El caso de prueba que implementa')
    on_failure: str = Field('CONTINUE', description='CONTINUE o STOP')
    retries: int = 0
    retry_delay_s: float = 0
    variables: dict = {}
    seq_start: int | None = None
    draws: list[DrawIn] = []
    attributes: dict = {}


class CreateInput(WriteInput):
    id: str | None = Field(None, max_length=36)


class UpdateInput(_Input):
    workflow_id: str = Field(..., max_length=36)
    title: str | None = Field(None, max_length=250)
    steps: list[StepIn] | None = None
    environment_id: str | None = Field(None, max_length=36)
    specification_id: str | None = Field(None, max_length=36)
    on_failure: str | None = None
    retries: int | None = None
    retry_delay_s: float | None = None
    variables: dict | None = None
    seq_start: int | None = None
    draws: list[DrawIn] | None = None
    attributes: dict | None = None


class WorkflowOutput(BaseModel):
    workflow: WorkflowOut


def _values(data: BaseModel, given: set[str]) -> dict:
    values = {k: getattr(data, k) for k in ('title', 'environment_id', 'on_failure', 'retries', 'retry_delay_s',
                                            'variables', 'seq_start', 'attributes') if k in given}
    if 'steps' in given:
        values['steps'] = [s.model_dump() for s in data.steps or []]
    if 'draws' in given:
        values['draws'] = [d.model_dump() for d in data.draws or []]
    return values


def _create(ctx: CapabilityContext, data: CreateInput) -> WorkflowOutput:
    given = set(type(data).model_fields) - {'id', 'specification_id'}
    _check(ctx, data, given)
    values = _values(data, given)
    values['specification'] = _specification(ctx, data.specification_id)
    workflow_id = data.id or str(uuid.uuid4())
    workflow = materialization.create_workflow(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id,
                                               at=utc_now(), id=workflow_id,
                                               version=_first_version(ctx, workflow_id), **values)
    _versioned(ctx, None, workflow, 'Flujo creado')
    return WorkflowOutput(workflow=_out(ctx, workflow))


def _update(ctx: CapabilityContext, data: UpdateInput) -> WorkflowOutput:
    current = _workflow(ctx, data.workflow_id)
    given = data.model_fields_set - {'workflow_id'}
    _check(ctx, data, given)
    values = _values(data, given)
    if 'specification_id' in given:
        values['specification'] = _specification(ctx, data.specification_id)
    elif current.specification_id and 'steps' in given:
        values['specification'] = _specification(ctx, current.specification_id)   # rewritten: implements the current one
    before, after = materialization.update_workflow(ctx.connection, current.id, by=ctx.actor.id, at=utc_now(), **values)
    _versioned(ctx, before, after, 'Flujo actualizado')
    return WorkflowOutput(workflow=_out(ctx, after))


class WorkflowRef(_Input):
    workflow_id: str = Field(..., max_length=36)


def _get(ctx: CapabilityContext, data: WorkflowRef) -> WorkflowOutput:
    found = _workflow(ctx, data.workflow_id)
    ctx.touch(WORKFLOW, found.id, found.version)
    return WorkflowOutput(workflow=_out(ctx, found))


class ListInput(_Input):
    specification_id: str | None = Field(None, max_length=36, description='Solo los que implementan este caso de prueba')


class ListOutput(BaseModel):
    workflows: list[WorkflowOut] = Field(description='Los más recientes primero')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = materialization.list_workflows(ctx.connection, ctx.project_id)
    if data.specification_id:
        found = [w for w in found if w.specification_id == data.specification_id]
    names = _dataset_names(ctx)
    return ListOutput(workflows=[_out(ctx, w, names) for w in found])


class DeleteOutput(BaseModel):
    id: str
    title: str


def _used_by(ctx: CapabilityContext) -> dict[str, str]:
    """{flow: what keeps it from being deleted} of the project's flows."""
    uses: dict[str, dict[str, int]] = {}
    for schedule in execution.list_schedules(ctx.connection, ctx.project_id):
        uses.setdefault(schedule.workflow_id, {}).setdefault('programación(es)', 0)
        uses[schedule.workflow_id]['programación(es)'] += 1
    for suite in test_design.list_suites(ctx.connection, ctx.project_id):
        for member_id in {m.member_id for m in suite.members if m.member_type.value == 'WORKFLOW'}:
            uses.setdefault(member_id, {}).setdefault('suite(s)', 0)
            uses[member_id]['suite(s)'] += 1
    return {i: ', '.join(f'{count} {label}' for label, count in found.items()) for i, found in uses.items()}


def _delete(ctx: CapabilityContext, data: WorkflowRef) -> DeleteOutput:
    found = _workflow(ctx, data.workflow_id)
    used = _used_by(ctx).get(found.id)
    if used:
        raise PreconditionFailed(f'No se puede eliminar «{found.title}»: lo usan {used}')
    materialization.delete_workflow(ctx.connection, found.id)
    traceability.remove_links_of(ctx.connection, WORKFLOW, found.id)
    ctx.touch(WORKFLOW, found.id, found.version)
    ctx.emit('test_workflow.deleted', WORKFLOW, found.id, {'title': found.title})
    return DeleteOutput(id=found.id, title=found.title)


# --------------------------------------------------------------------------- the list a person works from

class OverviewRow(BaseModel):
    id: str
    title: str
    aliases: list[str] = Field(description='Sus pasos, en orden')
    route: list[str] = Field(description='Los ambientes por los que pasa, en orden')
    enriched: int = Field(description='Pasos que toman datos de pasos anteriores')
    on_failure: str
    retries: int
    draws: int
    feature: str | None
    last_run: dict | None = Field(description='{id, status, started_at} de su última ejecución con resultado')
    used_by: str = Field(description='Lo que impide eliminarlo; vacío: nada')
    created_by: str


class OverviewOutput(BaseModel):
    workflows: list[OverviewRow] = Field(description='Los más recientes primero')


def _overview(ctx: CapabilityContext, data: ListInput) -> OverviewOutput:
    environments = {e.id: e.name for e in execution.list_environments(ctx.connection, ctx.project_id)}
    features = {f.id: f.name for f in projects.list_features(ctx.connection, ctx.project_id)}
    last = latest_decisive(runs_of(ctx.connection, ctx.project_id, execution.TargetType.WORKFLOW))
    used = _used_by(ctx)
    rows = []
    for w in materialization.list_workflows(ctx.connection, ctx.project_id):
        if data.specification_id and w.specification_id != data.specification_id:
            continue
        steps = sorted(w.steps, key=lambda s: s.position)
        route: list[str] = []
        for step in steps:
            name = environments.get(step.environment_id or w.environment_id, 'ambiente eliminado')
            if not route or route[-1] != name:
                route.append(name)
        rows.append(OverviewRow(
            id=w.id, title=w.title, aliases=[s.alias for s in steps], route=route,
            enriched=sum(bool(s.enrich) for s in steps), on_failure=w.on_failure.value, retries=w.retries,
            draws=len(w.draws), feature=features.get(w.attributes.get('feature_id')),
            last_run=last_run_data(last.get(w.id)), used_by=used.get(w.id, ''),
            created_by=w.attributes.get('created_by') or w.created_by))
    return OverviewOutput(workflows=rows)


# --------------------------------------------------------------------------- copies

MAX_VARIANTS = 500


def _new(ctx: CapabilityContext, values: dict) -> WorkflowOut:
    """A copy follows the same rules as any flow (what it refers to may be gone since the original was saved)."""
    return _create(ctx, CreateInput(**values)).workflow


class CloneInput(WorkflowRef):
    title: str | None = Field(None, max_length=250, description='Vacío: el del original con «(copia)»')


def _clone(ctx: CapabilityContext, data: CloneInput) -> WorkflowOutput:
    source = _workflow(ctx, data.workflow_id)
    title = data.title or materialization.workflow_copy_title(source.title, ' (copia)')
    return WorkflowOutput(workflow=_new(ctx, materialization.copied_workflow(source, title)))


class VariantsInput(WorkflowRef):
    count: int = Field(..., ge=1, le=MAX_VARIANTS)


class VariantsOutput(BaseModel):
    workflows: list[WorkflowOut]


def _variants(ctx: CapabilityContext, data: VariantsInput) -> VariantsOutput:
    """Copies of a flow, each with its draws already taken: the same data every time it runs. A `{{random:…}}` inside
    a test still draws on each send — it belongs to the test, not to the flow."""
    source = _workflow(ctx, data.workflow_id)
    made = []
    for number in range(1, data.count + 1):
        rows = {}
        for draw in source.draws:
            drawn = drawn_row(ctx, draw.dataset_id)
            if drawn is None:
                raise PreconditionFailed(f'El conjunto de datos del sorteo «{draw.alias}» ya no existe')
            rows[draw.alias] = drawn['values']
        values = materialization.copied_workflow(source, materialization.workflow_copy_title(source.title, f' #{number}'))
        made.append(_new(ctx, materialization.frozen_workflow(values, rows)))
    return VariantsOutput(workflows=made)


_REF = dict(requires_project=True)
_EVENTS = ('test_workflow.saved', 'test_workflow.deleted')
CAPABILITIES = [
    Capability('materialization.workflows.list', 'Lista los flujos del proyecto (o los que implementan un caso de '
               'prueba).', EffectClass.READ, ListInput, ListOutput, _list, **_REF),
    Capability('materialization.workflows.get', 'Devuelve un flujo con sus pasos.', EffectClass.READ, WorkflowRef,
               WorkflowOutput, _get, **_REF),
    Capability('materialization.workflows.create', 'Crea un flujo: implementaciones que corren en orden, con datos de '
               'un paso a otro.', EffectClass.WRITE, CreateInput, WorkflowOutput, _create, events=_EVENTS, **_REF),
    Capability('materialization.workflows.update', 'Cambia un flujo: nombre, pasos, política, variables, sorteos o el '
               'caso de prueba que implementa.', EffectClass.WRITE, UpdateInput, WorkflowOutput, _update,
               events=_EVENTS, **_REF),
    Capability('materialization.workflows.delete', 'Elimina un flujo que ninguna programación ni suite usa.',
               EffectClass.WRITE, WorkflowRef, DeleteOutput, _delete, events=_EVENTS, **_REF),
    Capability('materialization.workflows.overview', 'Los flujos del proyecto con lo que recorren, la funcionalidad que '
               'validan, su último resultado y lo que los usa.', EffectClass.READ, ListInput, OverviewOutput, _overview,
               **_REF),
    Capability('materialization.workflows.clone', 'Crea una copia de un flujo; no implementa el caso de prueba del '
               'original.', EffectClass.WRITE, CloneInput, WorkflowOutput, _clone, events=_EVENTS, **_REF),
    Capability('materialization.workflows.variants', 'Crea N copias de un flujo con sus sorteos ya resueltos a valores '
               'fijos.', EffectClass.WRITE, VariantsInput, VariantsOutput, _variants, events=_EVENTS, **_REF),
]
