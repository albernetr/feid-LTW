"""Running a flow or a suite (CR-3): a run starts, then advances one step per call until it is done, so each step
is its own unit of work and whoever drives it (the app's worker, an agent, the scheduler) can show its progress and
stop it between steps. While it goes, the run is RUNNING and keeps where it is (`attributes.orchestration`); each
step's execution enters the history as soon as it finishes. A run of a saved flow or suite always counts."""
from __future__ import annotations

import time
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .execution import RunModel, execution_from_model, run_model
from .requests import environment_record, run_once, run_saved

RUN = ArtifactType.TEST_RUN.value
STATE = 'orchestration'   # where a run in course keeps its state
MEMBER_KINDS = {'WORKFLOW': 'flow', 'IMPLEMENTATION': 'case'}


class _Model(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- plans and ports

def workflow_plan(found: materialization.TestWorkflow) -> execution.WorkflowPlan:
    return execution.WorkflowPlan(
        id=found.id, name=found.title, project_id=found.project_id, environment_id=found.environment_id,
        steps=tuple(execution.WorkflowStepPlan(alias=s.alias, implementation_id=s.implementation_id,
                                               environment_id=s.environment_id, enrich=tuple(s.enrich))
                    for s in sorted(found.steps, key=lambda s: s.position)),
        on_failure=found.on_failure.value.lower(), retries=found.retries, retry_delay_s=found.retry_delay_s,
        variables=dict(found.variables), draws=tuple((d.alias, d.dataset_id) for d in found.draws),
        seq_start=found.seq_start)


def suite_plan(found: test_design.TestSuite) -> execution.SuitePlan:
    return execution.SuitePlan(
        id=found.id, name=found.title, project_id=found.project_id, environment_id=found.environment_id,
        on_failure=found.on_failure.value.lower(),
        members=tuple(execution.SuiteMemberPlan(MEMBER_KINDS[m.member_type.value], m.member_id)
                      for m in sorted(found.members, key=lambda m: m.position)))


def drawn_row(ctx: CapabilityContext, dataset_id: str) -> dict | None:
    """One row of a dataset of the project, at random: {dataset, row, values}; None when it no longer exists."""
    found = next((d for d in execution.list_datasets(ctx.connection, ctx.project_id) if d.id == dataset_id), None)
    row = execution.random_dataset_row(ctx.connection, found)
    return {'dataset': found.name, 'row': row.position + 1, 'values': row.values} if row else None


class _Halt:
    """The orchestrator's cancel signal for one call: asked once, when the call starts."""

    def __init__(self, requested: bool) -> None:
        self._requested = requested

    def is_set(self) -> bool:
        return self._requested

    def wait(self, delay: float) -> bool:
        if delay and not self._requested:
            time.sleep(delay)
        return self._requested


def _ports(ctx: CapabilityContext, trigger: execution.RunTrigger) -> execution.OrchestratorPorts:
    """The orchestrator over the project: its tests, environments and datasets; each step's execution is recorded
    in its run as soon as it finishes."""
    conn, saved = ctx.connection, {}

    def implementation(implementation_id: str) -> dict | None:
        found = materialization.get_implementation(conn, implementation_id)
        if found is None or found.project_id != ctx.project_id:
            return None
        saved[found.id] = found
        return materialization.case_of(materialization.implementation_data(found))

    def environment(environment_id: str) -> dict | None:
        found = environment_record(conn, environment_id)
        return found if found is not None and found.get('project_id') == ctx.project_id else None

    def workflow(workflow_id: str) -> execution.WorkflowPlan | None:
        found = materialization.get_workflow(conn, workflow_id)
        return workflow_plan(found) if found is not None and found.project_id == ctx.project_id else None

    def run_step(case: dict, env: dict, variables: dict, context, enrich, meta: dict) -> dict:
        item, model = run_once(ctx, 'ui' if case.get('type') == 'ui' else 'api', case, env, case,
                               saved=saved[case['id']], project_id=ctx.project_id,
                               executed_by=meta.get('executed_by'), variables=variables, context=context,
                               enrich=enrich, meta=meta)
        run_id = meta.get('suite_run_id') or meta.get('suite_group_run_id')
        execution.record_execution(conn, execution_from_model(ctx, model.model_copy(update={'run_id': run_id})))
        return item

    def draw(dataset_id: str) -> dict | None:
        return drawn_row(ctx, dataset_id)

    def recorded_context(steps: list[dict]) -> dict:
        executions = execution.list_executions(conn, ctx.project_id)
        answers = {s['alias']: execution.recorded_answer(executions, s['case_id']) for s in steps}
        return {alias: answer for alias, answer in answers.items() if answer is not None}

    def record(summary: dict) -> dict:
        _record(ctx, summary, trigger)
        return summary

    return execution.OrchestratorPorts(
        implementation=implementation, environment=environment, workflow=workflow, run_step=run_step, draw=draw,
        recorded_context=recorded_context, record=record, new_id=lambda: str(uuid.uuid4()),
        now=lambda: utc_now().isoformat(), log=execution.log_event)


def _record(ctx: CapabilityContext, summary: dict, trigger: execution.RunTrigger,
            state: dict | None = None) -> execution.TestRun:
    fields = execution.run_fields(summary)
    if state is not None:
        fields['attributes'] = {**fields['attributes'], STATE: state}
    model = RunModel(trigger=trigger, **fields)
    return execution.record_run(ctx.connection, execution.TestRun(project_id=ctx.project_id, **model.model_dump()))


# --------------------------------------------------------------------------- what a flow step would send

class PreviewStep(_Model):
    implementation_id: str = Field(..., max_length=36)
    alias: str = Field(..., max_length=200)
    enrich: list[dict] = []


class PreviewInput(_Model):
    steps: list[PreviewStep] = Field(..., min_length=1, description='Los pasos del flujo, como están en el editor')
    index: int = Field(..., ge=0, description='El paso a previsualizar')


class PreviewOutput(BaseModel):
    problems: list[str] = Field(description='Lo que está mal en sus reglas; si hay, no se previsualiza')
    method: str | None = None
    request: dict | None = Field(None, description='{path, headers, query, body} tal como saldría (sin secretos)')
    applied: list[str] = []
    failed: list[str] = Field([], description='Reglas que no se pudieron aplicar con los datos registrados')
    without_history: list[str] = Field([], description='Pasos anteriores sin una respuesta registrada')


def _preview_step(ctx: CapabilityContext, data: PreviewInput) -> PreviewOutput:
    """What a step would send after its enrichment, fed by the latest recorded answer of each earlier step; nothing
    is called."""
    if data.index >= len(data.steps):
        raise InvalidValue('index', 'no hay un paso en esa posición')
    step, earlier = data.steps[data.index], data.steps[:data.index]
    problems = materialization.enrichment_problems(step.enrich, [s.alias for s in earlier])
    if problems:
        return PreviewOutput(problems=problems)
    found = materialization.get_implementation(ctx.connection, step.implementation_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('implementación', step.implementation_id)
    case = materialization.case_of(materialization.implementation_data(found))
    executions = execution.list_executions(ctx.connection, ctx.project_id)
    context = {}
    for previous in earlier:
        answer = execution.recorded_answer(executions, previous.implementation_id)
        if answer is not None:
            context[previous.alias] = answer
    request = {'path': case.get('path', ''), 'headers': dict(case.get('headers') or {}),
               'query': dict(case.get('query') or {}), 'body': case.get('body')}
    applied, failed = execution.apply_enrichment(request, step.enrich, context, dict(case.get('variables') or {}),
                                                 strict=False)
    request['headers'] = execution.redact_headers(request['headers'])   # tokens are never displayed
    return PreviewOutput(problems=[], method=case.get('method'), request=request, applied=applied, failed=failed,
                         without_history=[s.alias for s in earlier if s.alias not in context])


# --------------------------------------------------------------------------- the capabilities

class StartInput(_Model):
    target_type: Literal['WORKFLOW', 'SUITE']
    target_id: str = Field(..., max_length=36)
    only_aliases: list[str] | None = Field(None, description='Solo estos pasos del flujo (los demás se omiten, '
                                                             'pero su última respuesta registrada los alimenta)')
    trigger: execution.RunTrigger = execution.RunTrigger.MANUAL


class RunTestInput(_Model):
    implementation_id: str = Field(..., max_length=36, description='Una prueba guardada')
    environment_id: str | None = Field(None, max_length=36, description='Vacío: el suyo')
    trigger: execution.RunTrigger = execution.RunTrigger.MANUAL


class RunTestOutput(BaseModel):
    execution_id: str
    outcome: str | None


def _run_test(ctx: CapabilityContext, data: RunTestInput) -> RunTestOutput:
    found = materialization.get_implementation(ctx.connection, data.implementation_id)
    if found is None or found.project_id != ctx.project_id or materialization.is_own(found):
        raise NotFound('La prueba guardada ya no existe en el proyecto', implementation_id=data.implementation_id)
    environment = environment_record(ctx.connection, data.environment_id or found.environment_id)
    if environment is None or environment.get('project_id') != ctx.project_id:
        raise InvalidValue(f'La prueba «{found.title}» no tiene ambiente: elige dónde ejecutarla')
    done = run_saved(ctx, found, environment, data.trigger)
    ctx.touch(ArtifactType.TEST_EXECUTION.value, done.id)
    return RunTestOutput(execution_id=done.id, outcome=done.outcome.value if done.outcome else None)


class RunRef(_Model):
    run_id: str = Field(..., max_length=36)


class ProgressOutput(BaseModel):
    run: RunModel = Field(description='La corrida; su summary trae case_runs (flujo) o item_runs (suite)')
    done: bool
    progress: list[dict] = Field(description='Lo que terminó en esta llamada (pasos o miembros)')


def _own_run(ctx: CapabilityContext, run_id: str) -> execution.TestRun:
    found = execution.get_run(ctx.connection, run_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Corrida inexistente', run_id=run_id)
    return found


def _start(ctx: CapabilityContext, data: StartInput) -> ProgressOutput:
    ports = _ports(ctx, data.trigger)
    try:
        if data.target_type == 'WORKFLOW':
            found = materialization.get_workflow(ctx.connection, data.target_id)
            if found is None or found.project_id != ctx.project_id:
                raise NotFound('El flujo ya no existe', workflow_id=data.target_id)
            state = execution.start_workflow(workflow_plan(found), ports, only_aliases=data.only_aliases,
                                             executed_by=ctx.actor.id)
        else:
            if data.only_aliases is not None:
                raise InvalidValue('Solo un flujo se vuelve a probar por pasos')
            found = test_design.get_suite(ctx.connection, data.target_id)
            if found is None or found.project_id != ctx.project_id:
                raise NotFound('La suite ya no existe', suite_id=data.target_id)
            state = execution.start_suite(suite_plan(found), ports, executed_by=ctx.actor.id)
    except ValueError as exc:   # the orchestrator's: a workflow without environment
        raise InvalidValue(str(exc)) from exc
    run = _record(ctx, {**state['summary'], 'status': execution.RUNNING}, data.trigger, state)
    ctx.touch(RUN, run.id)
    return ProgressOutput(run=run_model(run), done=False, progress=[])


def _step(ctx: CapabilityContext, run_id: str, cancel: bool) -> ProgressOutput:
    found = _own_run(ctx, run_id)
    state = found.attributes.get(STATE)
    if found.execution_status is not execution.ExecutionStatus.RUNNING or state is None:
        raise InvalidValue('La corrida ya terminó')
    state = execution.advance(state, _ports(ctx, found.trigger), cancel=_Halt(cancel))
    summary = state['summary'] if state['done'] else {**state['summary'], 'status': execution.RUNNING}
    run = _record(ctx, summary, found.trigger, None if state['done'] else state)
    ctx.touch(RUN, run.id)
    if state['done']:
        ctx.emit('test_run.finished', RUN, run.id, {'outcome': run.outcome.value if run.outcome else None})
    return ProgressOutput(run=run_model(run), done=state['done'], progress=state['progress'])


def _advance(ctx: CapabilityContext, data: RunRef) -> ProgressOutput:
    return _step(ctx, data.run_id, False)


def _cancel(ctx: CapabilityContext, data: RunRef) -> ProgressOutput:
    """What is left is not run: each remaining step (or member) is closed as cancelled."""
    found = _own_run(ctx, data.run_id)
    if found.execution_status is not execution.ExecutionStatus.RUNNING:
        return ProgressOutput(run=run_model(found), done=True, progress=[])
    progress, out = [], None
    while out is None or not out.done:
        out = _step(ctx, data.run_id, True)
        progress += out.progress
    return ProgressOutput(run=out.run, done=True, progress=progress)


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('execution.tests.run', 'Ejecuta una prueba guardada, suelta (cuenta).', EffectClass.EXECUTE, RunTestInput,
               RunTestOutput, _run_test, **_REF),
    Capability('execution.runs.start', 'Empieza la corrida de un flujo o una suite guardados (cuenta): toma sus '
               'sorteos y la deja en curso, sin ejecutar ningún paso todavía.', EffectClass.EXECUTE, StartInput,
               ProgressOutput, _start, **_REF),
    Capability('execution.runs.advance', 'Ejecuta el siguiente paso de una corrida en curso y registra su ejecución; '
               'el último la termina.', EffectClass.EXECUTE, RunRef, ProgressOutput, _advance,
               events=('test_run.finished',), **_REF),
    Capability('execution.runs.cancel', 'Cancela una corrida en curso: lo que falta queda cancelado sin ejecutarse.',
               EffectClass.WRITE, RunRef, ProgressOutput, _cancel, events=('test_run.finished',), **_REF),
    Capability('materialization.workflows.preview_step', 'Lo que enviaría un paso de un flujo tras sus reglas de '
               'enriquecimiento, con la última respuesta registrada de cada paso anterior. No envía nada.',
               EffectClass.READ, PreviewInput, PreviewOutput, _preview_step, **_REF),
]
