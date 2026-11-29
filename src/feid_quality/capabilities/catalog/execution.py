"""Execution capabilities (E6.3a): keeping and reading what was executed.

The engine runs and stores nothing (decision B of E6.3); whoever asked for the run records the result here:
an implementation run on its own, a flow or a suite, a hand capture. What is tried without saving stays out of
this history (it belongs to the workbench's exploration)."""
from __future__ import annotations

import base64
import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

RUN, EXECUTION = ArtifactType.TEST_RUN.value, ArtifactType.TEST_EXECUTION.value


class _Model(BaseModel):
    model_config = ConfigDict(extra='forbid')


class StepModel(_Model):
    id: str = Field(..., max_length=36)
    position: int
    outcome: execution.Outcome | None = None
    implementation_step_id: str | None = Field(None, max_length=36)
    request: dict | None = None
    response: dict | None = None
    extracted: dict = {}
    duration_ms: float | None = None
    attributes: dict = {}


class EvaluationModel(_Model):
    id: str = Field(..., max_length=36)
    position: int
    rule: dict
    passed: bool
    actual: object = None
    kind: execution.EvaluationKind = execution.EvaluationKind.DETERMINISTIC
    step_position: int | None = None
    message: str = ''
    evaluator: str | None = None


class EvidenceModel(_Model):
    id: str = Field(..., max_length=36)
    kind: execution.EvidenceKind
    storage_path: str = Field(..., max_length=512)
    media_type: str = Field(..., max_length=128)
    step_position: int | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    created_at: dt.datetime | None = None


class RunModel(_Model):
    id: str = Field(..., max_length=36)
    trigger: execution.RunTrigger
    target_type: execution.TargetType
    execution_status: execution.ExecutionStatus
    started_at: dt.datetime
    correlation_id: str = Field(..., max_length=36)
    target_id: str | None = Field(None, max_length=36)
    parent_run_id: str | None = Field(None, max_length=36)
    requested_by: str | None = Field(None, max_length=36)
    environment_id: str | None = Field(None, max_length=36)
    outcome: execution.Outcome | None = None
    summary: dict = {}
    attributes: dict = {}
    finished_at: dt.datetime | None = None
    duration_ms: float | None = None


class ExecutionModel(_Model):
    id: str = Field(..., max_length=36)
    run_id: str = Field(..., max_length=36)
    execution_status: execution.ExecutionStatus
    outcome: execution.Outcome | None
    started_at: dt.datetime
    implementation_id: str | None = Field(None, max_length=36)
    implementation_version: int | None = None
    specification_id: str | None = Field(None, max_length=36)
    specification_version: int | None = None
    environment_id: str | None = Field(None, max_length=36)
    executed_by: str | None = Field(None, max_length=36)
    position: int | None = None
    effective_configuration: dict = {}
    error_message: str = ''
    metrics: dict = {}
    attributes: dict = {}
    finished_at: dt.datetime | None = None
    duration_ms: float | None = None
    steps: list[StepModel] = []
    evaluations: list[EvaluationModel] = []
    evidence: list[EvidenceModel] = []


def _run(ctx: CapabilityContext, data: RunModel) -> execution.TestRun:
    return execution.TestRun(project_id=ctx.project_id, **data.model_dump())


def execution_from_model(ctx: CapabilityContext, data: ExecutionModel) -> execution.TestExecution:
    fields = data.model_dump(exclude={'steps', 'evaluations', 'evidence'})
    return execution.TestExecution(
        project_id=ctx.project_id, **fields,
        steps=tuple(execution.StepExecution(**s.model_dump()) for s in data.steps),
        evaluations=tuple(execution.Evaluation(**e.model_dump()) for e in data.evaluations),
        evidence=tuple(execution.Evidence(**e.model_dump()) for e in data.evidence))


def run_model(run: execution.TestRun) -> RunModel:
    return RunModel(**{k: getattr(run, k) for k in RunModel.model_fields})


def execution_model(found: execution.TestExecution) -> ExecutionModel:
    fields = {k: getattr(found, k) for k in ExecutionModel.model_fields if k not in ('steps', 'evaluations', 'evidence')}
    return ExecutionModel(
        **fields, steps=[StepModel(**{k: getattr(s, k) for k in StepModel.model_fields}) for s in found.steps],
        evaluations=[EvaluationModel(**{k: getattr(e, k) for k in EvaluationModel.model_fields})
                     for e in found.evaluations],
        evidence=[EvidenceModel(**{k: getattr(e, k) for k in EvidenceModel.model_fields}) for e in found.evidence])


# --------------------------------------------------------------------------- writes

class RecordRunOutput(BaseModel):
    run: RunModel


def _record_run(ctx: CapabilityContext, data: RunModel) -> RecordRunOutput:
    run = execution.record_run(ctx.connection, _run(ctx, data))
    ctx.touch(RUN, run.id)
    if run.execution_status is execution.ExecutionStatus.FINISHED:
        ctx.emit('test_run.finished', RUN, run.id, {'outcome': run.outcome.value if run.outcome else None})
    return RecordRunOutput(run=run_model(run))


class RecordExecutionInput(_Model):
    execution: ExecutionModel
    run: RunModel | None = Field(None, description='Su corrida, cuando se registra junto con ella (p. ej. una '
                                                   'ejecución suelta tiene su propia corrida con el mismo id)')


class RecordExecutionOutput(BaseModel):
    execution: ExecutionModel


def _record_execution(ctx: CapabilityContext, data: RecordExecutionInput) -> RecordExecutionOutput:
    found = execution.record_execution(ctx.connection, execution_from_model(ctx, data.execution),
                                       _run(ctx, data.run) if data.run else None)
    ctx.touch(EXECUTION, found.id)
    if found.execution_status is execution.ExecutionStatus.FINISHED:
        ctx.emit('test_execution.finished', EXECUTION, found.id,
                 {'outcome': found.outcome.value if found.outcome else None, 'run_id': found.run_id,
                  'implementation_id': found.implementation_id})
    return RecordExecutionOutput(execution=execution_model(found))


# --------------------------------------------------------------------------- a capture of the screen

CAPTURE_FILES = {'screenshot': '.png', 'video': '.webm'}


class CaptureInput(_Model):
    kind: str = Field(..., pattern='^(screenshot|video)$')
    name: str = Field('', max_length=255, description='De qué es la captura (la pestaña, la conversación)')
    content_base64: str = Field(..., max_length=200_000_000)


class CaptureOutput(BaseModel):
    execution: ExecutionModel
    file: str = Field(description='El archivo de evidencia, servido en /evidence/<id>/<archivo>')


def _record_capture(ctx: CapabilityContext, data: CaptureInput) -> CaptureOutput:
    """A capture of the screen kept as evidence: its file and an execution of its own (a CAPTURE run)."""
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except ValueError as exc:
        raise InvalidValue('La captura no llegó bien (base64 inválido)') from exc
    capture_id = str(uuid.uuid4())
    name = f'{capture_id}{CAPTURE_FILES[data.kind]}'
    (execution.evidence_dir() / name).write_bytes(content)
    now = utc_now().isoformat()
    payload = execution.execution_payload({'id': capture_id, 'type': data.kind, 'case_name': data.name,
                                           'project_id': ctx.project_id, 'status': 'passed', 'started_at': now,
                                           'finished_at': now, 'executed_by': ctx.actor.id, data.kind: name})
    found = execution_from_model(ctx, ExecutionModel(**payload))
    found = execution.record_execution(ctx.connection, found, execution.standalone_run(found, execution.RunTrigger.MANUAL))
    ctx.touch(EXECUTION, found.id)
    ctx.emit('test_execution.finished', EXECUTION, found.id,
             {'outcome': found.outcome.value if found.outcome else None, 'run_id': found.run_id, 'implementation_id': None})
    return CaptureOutput(execution=execution_model(found), file=name)


class RunRef(_Model):
    run_id: str = Field(..., max_length=36)


class ExecutionRef(_Model):
    execution_id: str = Field(..., max_length=36)


class DeletedOutput(BaseModel):
    id: str


def _own_run(ctx: CapabilityContext, run_id: str) -> execution.TestRun:
    found = execution.get_run(ctx.connection, run_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Corrida inexistente', run_id=run_id)
    return found


def _own_execution(ctx: CapabilityContext, execution_id: str) -> execution.TestExecution:
    found = execution.get_execution(ctx.connection, execution_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Ejecución inexistente', execution_id=execution_id)
    return found


def _delete_run(ctx: CapabilityContext, data: RunRef) -> DeletedOutput:
    found = _own_run(ctx, data.run_id)
    execution.delete_run(ctx.connection, found.id)
    ctx.touch(RUN, found.id)
    return DeletedOutput(id=found.id)


def _delete_execution(ctx: CapabilityContext, data: ExecutionRef) -> DeletedOutput:
    found = _own_execution(ctx, data.execution_id)
    execution.delete_execution(ctx.connection, found.id)
    ctx.touch(EXECUTION, found.id)
    return DeletedOutput(id=found.id)


# --------------------------------------------------------------------------- reads

class ListInput(_Model):
    implementation_id: str | None = Field(None, max_length=36, description='Solo las de esta implementación')
    run_id: str | None = Field(None, max_length=36, description='Solo las de esta corrida')
    limit: int = Field(100, ge=1, le=1000)


class ListOutput(BaseModel):
    executions: list[ExecutionModel] = Field(description='Las más recientes primero')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = execution.list_executions(ctx.connection, ctx.project_id, data.run_id)
    if data.implementation_id:
        found = [e for e in found if e.implementation_id == data.implementation_id]
    return ListOutput(executions=[execution_model(e) for e in found[:data.limit]])


class GetRunOutput(BaseModel):
    run: RunModel
    executions: list[ExecutionModel]


def _get_run(ctx: CapabilityContext, data: RunRef) -> GetRunOutput:
    found = _own_run(ctx, data.run_id)
    return GetRunOutput(run=run_model(found), executions=[
        execution_model(e) for e in execution.list_executions(ctx.connection, ctx.project_id, found.id)])


# --------------------------------------------------------------------------- datasets

DATASET = ArtifactType.DATASET.value


class DatasetFileInput(_Model):
    filename: str = Field(..., max_length=255)
    content_base64: str = Field(..., max_length=20_000_000)


class DatasetRowsOutput(BaseModel):
    columns: list[str]
    rows: list[dict]
    max_bytes: int = Field(description='El tamaño máximo de un archivo de datos')


def _read_dataset_file(ctx: CapabilityContext, data: DatasetFileInput) -> DatasetRowsOutput:
    """The columns and rows of an uploaded .txt / .csv / .json (nothing is saved)."""
    try:
        columns, rows = execution.parse_dataset_file(data.filename, base64.b64decode(data.content_base64))
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    return DatasetRowsOutput(columns=columns, rows=rows, max_bytes=execution.MAX_DATASET_BYTES)


class DatasetSaveInput(_Model):
    name: str = Field(..., max_length=255)
    columns: list[str]
    rows: list[dict]
    dataset_id: str | None = Field(None, max_length=36, description='El que se reemplaza, si es una actualización')


class DatasetOutput(BaseModel):
    id: str
    name: str


def _save_dataset(ctx: CapabilityContext, data: DatasetSaveInput) -> DatasetOutput:
    """A dataset of the project: a name of its own in the project, and at least one column and one row."""
    name = data.name.strip()
    if not name:
        raise InvalidValue('El nombre del conjunto de datos es obligatorio')
    if not data.columns or not data.rows:
        raise InvalidValue('El conjunto de datos necesita al menos una columna y una fila')
    if any(d.name.strip().lower() == name.lower() and d.id != data.dataset_id
           for d in execution.list_datasets(ctx.connection, ctx.project_id)):
        raise InvalidValue(f'Ya existe un conjunto de datos llamado «{name}» en este proyecto')
    attributes = {'columns': list(data.columns), 'rows': data.rows}
    if data.dataset_id:
        found = execution.update_dataset(ctx.connection, data.dataset_id, by=ctx.actor.id, at=utc_now(), name=name,
                                         attributes=attributes)
    else:
        found = execution.create_dataset(ctx.connection, by=ctx.actor.id, at=utc_now(), id=None, name=name,
                                         attributes=attributes, project_id=ctx.project_id)
    ctx.touch(DATASET, found.id, found.revision)
    return DatasetOutput(id=found.id, name=found.name)


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('execution.runs.record', 'Registra o completa una corrida (una implementación, un flujo, una suite '
               'o una captura).', EffectClass.WRITE, RunModel, RecordRunOutput, _record_run,
               events=('test_run.finished',), **_REF),
    Capability('execution.executions.record', 'Registra una ejecución terminada con sus pasos, evaluaciones y '
               'evidencia; con su corrida, si es suelta.', EffectClass.WRITE, RecordExecutionInput,
               RecordExecutionOutput, _record_execution, events=('test_execution.finished',), **_REF),
    Capability('execution.captures.record', 'Guarda una captura de la pantalla (imagen o video) como evidencia, con '
               'su propia ejecución en el historial.', EffectClass.WRITE, CaptureInput, CaptureOutput, _record_capture,
               events=('test_execution.finished',), **_REF),
    Capability('execution.datasets.read_file', 'Lee las columnas y filas de un archivo de datos (.txt, .csv, .json) '
               'sin guardarlo.', EffectClass.READ, DatasetFileInput, DatasetRowsOutput, _read_dataset_file),
    Capability('execution.datasets.save', 'Guarda un conjunto de datos del proyecto (nombre propio en el proyecto, al '
               'menos una columna y una fila).', EffectClass.WRITE, DatasetSaveInput, DatasetOutput, _save_dataset,
               **_REF),
    Capability('execution.runs.get', 'Devuelve una corrida y sus ejecuciones.', EffectClass.READ, RunRef,
               GetRunOutput, _get_run, **_REF),
    Capability('execution.executions.list', 'Lista las ejecuciones del proyecto, las más recientes primero (de una '
               'implementación o de una corrida).', EffectClass.READ, ListInput, ListOutput, _list, **_REF),
    Capability('execution.runs.delete', 'Quita una corrida del historial, con sus ejecuciones. Irreversible.',
               EffectClass.DESTRUCTIVE, RunRef, DeletedOutput, _delete_run, **_REF),
    Capability('execution.executions.delete', 'Quita una ejecución del historial (y su corrida, si era suelta). '
               'Irreversible.', EffectClass.DESTRUCTIVE, ExecutionRef, DeletedOutput, _delete_execution, **_REF),
]
