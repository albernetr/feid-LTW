"""Defect capabilities (E6.4a, capability-registry.md): a defect is reported from an execution that failed, from an
exploration in the workbench or by hand, with its `ltw.failure/1` brief frozen; it moves along its lifecycle and is
verified by running the test that detected it again —inside its flow, if it was a step of one. Every change is a version.
Delivering it to a tracker is in `defect_dispatch`; taking it as a file, in `defect_documents`.

Links: DETECTED_IN from the defect to the execution and to the test that detected it; DERIVED_FROM to the
exploration record it came from."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.defects import api as defects
from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType, Priority
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .requests import environment_record, run_saved

DEFECT = ArtifactType.DEFECT.value
EXECUTION = ArtifactType.TEST_EXECUTION.value
IMPLEMENTATION = ArtifactType.TEST_IMPLEMENTATION.value
RECORD = ArtifactType.EXPLORATION_RECORD.value
DEFAULT_SCHEMA = 'defect'
DEFAULT_PREFIX = 'DEF'


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class DetectionIn(_Input):
    kind: defects.DetectionKind = defects.DetectionKind.MANUAL
    execution_id: str | None = Field(None, max_length=36, description='La ejecución en que falló (si contó)')
    record_id: str | None = Field(None, max_length=36, description='El registro de exploración (si no contó)')
    implementation_id: str | None = Field(None, max_length=36, description='La prueba que lo detectó')
    workflow_id: str | None = Field(None, max_length=36)
    environment_id: str | None = Field(None, max_length=36)


class VerificationOut(BaseModel):
    execution_id: str
    passed: bool
    at: dt.datetime
    by: str
    note: str


class DefectOut(BaseModel):
    id: str
    project_id: str
    code: str | None
    title: str
    status: str
    open: bool
    severity: str
    priority: str
    description: str
    status_note: str
    failure_brief: dict = Field(description='El informe ltw.failure/1 congelado al reportarlo')
    detection: dict
    duplicate_of_id: str | None
    verifications: list[VerificationOut]
    schema_ref: str
    schema_version: int
    attributes: dict
    tags: list[str]
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def out(d: defects.Defect) -> DefectOut:
    return DefectOut(id=d.id, project_id=d.project_id, code=d.code, title=d.title, status=d.status.value,
                     open=d.is_open, severity=d.severity.value, priority=d.priority.value, description=d.description,
                     status_note=d.status_note, failure_brief=d.failure_brief, detection=d.detection.snapshot(),
                     duplicate_of_id=d.duplicate_of_id,
                     verifications=[VerificationOut(**v.snapshot()) for v in d.verifications],
                     schema_ref=d.schema_ref, schema_version=d.schema_version, attributes=d.attributes,
                     tags=list(d.tags), version=d.version, created_by=d.created_by, created_at=d.created_at,
                     updated_by=d.updated_by, updated_at=d.updated_at)


class DefectOutput(BaseModel):
    defect: DefectOut


def _code(ctx: CapabilityContext) -> str:
    """A defect always has a code: the project's prefix, or DEF the first time."""
    codes = projects.next_codes(ctx.connection, ctx.project_id, ArtifactType.DEFECT)
    if not codes:
        _, codes = projects.configure_codes(ctx.connection, ctx.project_id, ArtifactType.DEFECT, DEFAULT_PREFIX,
                                            reserve=1)
    return codes[0]


def _links(ctx: CapabilityContext, d: defects.Defect) -> None:
    detection = d.detection
    detected_in = [(EXECUTION, detection.execution_id, None)] if detection.execution_id else []
    if detection.implementation_id:
        implementation = materialization.get_implementation(ctx.connection, detection.implementation_id)
        detected_in.append((IMPLEMENTATION, detection.implementation_id,
                            implementation.version if implementation else None))
    for link_type, targets in ((traceability.LinkType.DETECTED_IN, detected_in),
                               (traceability.LinkType.DERIVED_FROM,
                                [(RECORD, detection.record_id, None)] if detection.record_id else [])):
        traceability.set_outgoing_links(ctx.connection, project_id=d.project_id, link_type=link_type,
                                        source_type=DEFECT, source_id=d.id, source_version=d.version,
                                        targets=targets, by=ctx.actor.id, at=utc_now())


def versioned(ctx: CapabilityContext, before, after: defects.Defect, summary: str) -> None:
    if before is None or after.version != before.version:
        ctx.record_version(DEFECT, after.id, after.version, after.snapshot(), summary)
        ctx.emit('defect.changed' if before else 'defect.reported', DEFECT, after.id,
                 {'code': after.code, 'status': after.status.value, 'version': after.version})
    else:
        ctx.touch(DEFECT, after.id, after.version)


# --------------------------------------------------------------------------- report

class ReportInput(_Input):
    title: str = Field(..., max_length=250)
    severity: defects.Severity = defects.Severity.MEDIUM
    priority: Priority = Priority.MEDIUM
    description: str = ''
    failure_brief: dict = Field({}, description='Un informe ltw.failure/1 (vacío si se reporta a mano)')
    detection: DetectionIn = Field(default_factory=DetectionIn)
    schema_ref: str = Field(DEFAULT_SCHEMA, max_length=128)
    attributes: dict = {}
    tags: list[str] = []


def _execution(ctx: CapabilityContext, execution_id: str) -> execution.TestExecution:
    found = execution.get_execution(ctx.connection, execution_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Esa ejecución no existe en el proyecto', execution_id=execution_id)
    return found


def _report(ctx: CapabilityContext, data: ReportInput) -> DefectOutput:
    if projects.get_project(ctx.connection, ctx.project_id) is None:
        raise NotFound('Proyecto inexistente', project_id=ctx.project_id)
    detection = data.detection
    if detection.implementation_id:
        found = materialization.get_implementation(ctx.connection, detection.implementation_id)
        if found is None or found.project_id != ctx.project_id:
            raise NotFound('La prueba que lo detectó no existe en el proyecto',
                           implementation_id=detection.implementation_id)
    if detection.execution_id:
        _execution(ctx, detection.execution_id)
    if detection.kind is defects.DetectionKind.EXECUTION and not detection.execution_id:
        raise InvalidValue('Un defecto detectado en una ejecución necesita esa ejecución')
    reported = defects.report(
        ctx.connection, project_id=ctx.project_id, code=_code(ctx), title=data.title, by=ctx.actor.id, at=utc_now(),
        schema=representation.resolve_schema(ctx.connection, ctx.project_id, data.schema_ref),
        severity=data.severity, priority=data.priority, description=data.description,
        failure_brief=data.failure_brief,
        detection=defects.Detection(kind=detection.kind, execution_id=detection.execution_id,
                                    record_id=detection.record_id, implementation_id=detection.implementation_id,
                                    workflow_id=detection.workflow_id, environment_id=detection.environment_id,
                                    at=utc_now()),
        attributes=data.attributes, tags=data.tags)
    _links(ctx, reported)
    versioned(ctx, None, reported, 'Defecto reportado')
    return DefectOutput(defect=out(reported))


# --------------------------------------------------------------------------- reads

class DefectRef(_Input):
    defect_id: str = Field(..., max_length=36)


class OriginalOut(BaseModel):
    id: str
    code: str | None
    title: str


class GetOutput(DefectOutput):
    test: str = Field(description='La prueba que lo detectó, si todavía existe')
    workflow: str = Field(description='El flujo del que era un paso, si todavía existe')
    environment: str = Field(description='El ambiente donde se detectó, si todavía existe')
    duplicate_of: OriginalOut | None


def _get(ctx: CapabilityContext, data: DefectRef) -> GetOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    ctx.touch(DEFECT, found.id, found.version)
    detection, conn = found.detection, ctx.connection
    test = materialization.get_implementation(conn, detection.implementation_id) if detection.implementation_id else None
    workflow = materialization.get_workflow(conn, detection.workflow_id) if detection.workflow_id else None
    environment = execution.get_environment(conn, detection.environment_id) if detection.environment_id else None
    original = defects.get(conn, found.duplicate_of_id, ctx.project_id) if found.duplicate_of_id else None
    return GetOutput(defect=out(found), test=test.title if test else '', workflow=workflow.title if workflow else '',
                     environment=environment.name if environment else '',
                     duplicate_of=OriginalOut(id=original.id, code=original.code, title=original.title) if original else None)


class ListInput(_Input):
    statuses: list[defects.DefectStatus] | None = Field(None, description='Solo esos estados')
    open_only: bool = Field(False, description='Solo los abiertos (detectados, confirmados, entregados, corregidos)')
    implementation_id: str | None = Field(None, max_length=36, description='Solo los que detectó esa prueba')
    severity: defects.Severity | None = None
    text: str = Field('', max_length=255, description='Parte del código o del título')


class RowOut(BaseModel):
    id: str
    code: str | None
    title: str
    status: str
    open: bool
    severity: str
    priority: str
    detected: str
    test: str = Field(description='La prueba que lo detectó, si todavía existe')
    created_at: dt.datetime


class ListOutput(BaseModel):
    defects: list[RowOut] = Field(description='Los más recientes primero, sin su evidencia')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    statuses = defects.OPEN if data.open_only else data.statuses
    found = defects.find(ctx.connection, ctx.project_id, statuses=statuses, implementation_id=data.implementation_id)
    wanted = data.text.strip().casefold()
    tests = {i.id: i.title for i in materialization.list_implementations(ctx.connection, ctx.project_id)} if found else {}
    return ListOutput(defects=[
        RowOut(id=d.id, code=d.code, title=d.title, status=d.status.value, open=d.is_open, severity=d.severity.value,
               priority=d.priority.value, detected=d.detection.kind.value,
               test=tests.get(d.detection.implementation_id, ''), created_at=d.created_at)
        for d in found if data.severity in (None, d.severity) and wanted in f'{d.code or ""} {d.title}'.casefold()])


class VersionOut(BaseModel):
    version: int
    change_summary: str | None
    origin: str
    created_by: str
    created_at: dt.datetime
    status: str | None = Field(None, description='El estado en que quedó en esa versión')


class HistoryOutput(BaseModel):
    versions: list[VersionOut] = Field(description='La más reciente primero')


def _history(ctx: CapabilityContext, data: DefectRef) -> HistoryOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    ctx.touch(DEFECT, found.id, found.version)
    versions = traceability.artifact_history(ctx.connection, DEFECT, found.id)
    return HistoryOutput(versions=[VersionOut(version=v.version, change_summary=v.change_summary,
                                              origin=v.origin.value, created_by=v.created_by, created_at=v.created_at,
                                              status=(v.snapshot or {}).get('status'))
                                   for v in sorted(versions, key=lambda v: -v.version)])


# --------------------------------------------------------------------------- changes

class UpdateInput(DefectRef):
    title: str | None = Field(None, max_length=250)
    severity: defects.Severity | None = None
    priority: Priority | None = None
    description: str | None = None
    attributes: dict | None = None
    tags: list[str] | None = None


def _update(ctx: CapabilityContext, data: UpdateInput) -> DefectOutput:
    current = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    fields = data.model_dump(exclude_unset=True, exclude={'defect_id'})
    schema = representation.resolve_schema(ctx.connection, ctx.project_id, current.schema_ref,
                                           current.schema_version) if 'attributes' in fields else None
    before, after = defects.update(ctx.connection, current.id, project_id=ctx.project_id, by=ctx.actor.id,
                                   at=utc_now(), schema=schema, **fields)
    versioned(ctx, before, after, 'Defecto actualizado')
    return DefectOutput(defect=out(after))


class MoveInput(DefectRef):
    note: str = Field('', description='Por qué (obligatorio al rechazar)')


_MOVE_SUMMARIES = {'confirm': 'Defecto confirmado', 'reject': 'Defecto rechazado', 'resolve': 'Defecto corregido',
                   'reopen': 'Defecto reabierto', 'close': 'Defecto cerrado a mano'}


def _verifiable(ctx: CapabilityContext, defect_id: str) -> bool:
    """Whether the test that detected it is still there."""
    test_id = defects.get(ctx.connection, defect_id, ctx.project_id).detection.implementation_id
    return bool(test_id) and materialization.get_implementation(ctx.connection, test_id) is not None


def _mover(move: str):
    def handler(ctx: CapabilityContext, data: MoveInput) -> DefectOutput:
        before, after = defects.move(ctx.connection, data.defect_id, move, project_id=ctx.project_id, by=ctx.actor.id,
                                     at=utc_now(), note=data.note, verifiable=_verifiable(ctx, data.defect_id))
        versioned(ctx, before, after, _MOVE_SUMMARIES[move])
        return DefectOutput(defect=out(after))
    return handler


class DuplicateInput(DefectRef):
    original_id: str = Field(..., max_length=36, description='El defecto del que es duplicado')
    note: str = ''


def _duplicate(ctx: CapabilityContext, data: DuplicateInput) -> DefectOutput:
    before, after = defects.mark_duplicate(ctx.connection, data.defect_id, data.original_id,
                                           project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(), note=data.note)
    versioned(ctx, before, after, 'Marcado como duplicado')
    return DefectOutput(defect=out(after))


# --------------------------------------------------------------------------- verifying the fix

class PlanOutput(BaseModel):
    target_type: str = Field(description='WORKFLOW: el flujo del que era un paso; IMPLEMENTATION: la prueba sola')
    target_id: str
    name: str


def _plan(ctx: CapabilityContext, data: DefectRef) -> PlanOutput:
    """What verifying runs: the detecting test — inside its flow, whose earlier steps give it what it needs, while the
    flow exists and still runs it."""
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    test = _detecting_test(ctx, found)
    flow = materialization.get_workflow(ctx.connection, found.detection.workflow_id) if found.detection.workflow_id else None
    if flow is not None and flow.project_id == ctx.project_id and any(s.implementation_id == test.id for s in flow.steps):
        return PlanOutput(target_type='WORKFLOW', target_id=flow.id, name=flow.title)
    return PlanOutput(target_type='IMPLEMENTATION', target_id=test.id, name=test.title)


def _detecting_test(ctx: CapabilityContext, found: defects.Defect) -> materialization.TestImplementation:
    test = materialization.get_implementation(ctx.connection, defects.detecting_test(found))
    if test is None or test.project_id != ctx.project_id:
        raise NotFound('La prueba que detectó el defecto ya no existe')
    return test


class VerifyInput(DefectRef):
    note: str = ''


class VerifyOutput(DefectOutput):
    execution_id: str
    verified: bool = Field(description='false: la prueba no se pudo ejecutar, que no dice si está corregido')
    message: str


def _verified(ctx: CapabilityContext, current: defects.Defect, run: execution.TestExecution, note: str) -> VerifyOutput:
    """An execution of the detecting test decides: passing closes the defect. One that could not be carried out says
    nothing about the fix, so the defect stays as it is."""
    if run.outcome not in (execution.Outcome.PASSED, execution.Outcome.FAILED):
        ctx.touch(DEFECT, current.id, current.version)
        reason = run.error_message or 'no llegó a ejecutarse'
        return VerifyOutput(defect=out(current), execution_id=run.id, verified=False,
                            message=f'La prueba no se pudo ejecutar, así que no dice si está corregido: {reason}')
    passed = run.outcome is execution.Outcome.PASSED
    before, after = defects.record_verification(ctx.connection, current.id, project_id=ctx.project_id,
                                                execution_id=run.id, passed=passed, by=ctx.actor.id, at=utc_now(),
                                                note=note)
    _links(ctx, after)
    versioned(ctx, before, after, 'Verificación: pasó' if passed else 'Verificación: falló')
    return VerifyOutput(defect=out(after), execution_id=run.id, verified=True, message=after.status_note)


def _verify(ctx: CapabilityContext, data: VerifyInput) -> VerifyOutput:
    """Runs the detecting test again, on its own, where it was detected."""
    current = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    if not current.is_open:
        raise PreconditionFailed('Solo se verifica un defecto abierto')
    test = _detecting_test(ctx, current)
    environment = next((e for e in (environment_record(ctx.connection, i) for i in (
        current.detection.environment_id, test.environment_id)) if e and e['project_id'] == ctx.project_id), None)
    if environment is None:
        raise PreconditionFailed('La prueba no tiene un ambiente donde ejecutarse')
    return _verified(ctx, current, run_saved(ctx, test, environment, execution.RunTrigger.RETEST), data.note)


class VerificationInput(DefectRef):
    execution_id: str | None = Field(None, max_length=36, description='Una ejecución de la prueba que lo detectó')
    run_id: str | None = Field(None, max_length=36, description='O la corrida del flujo en que se ejecutó')
    note: str = ''


def _in_run(ctx: CapabilityContext, current: defects.Defect, run_id: str) -> execution.TestExecution:
    """The execution of the detecting test inside a flow's run: its same step if the test is in several, else one that
    did not pass, if any."""
    found = [e for e in execution.list_executions(ctx.connection, ctx.project_id, run_id)
             if e.implementation_id == current.detection.implementation_id]
    if not found:
        raise PreconditionFailed('El flujo no llegó a ejecutar la prueba que detectó el defecto')
    first = execution.get_execution(ctx.connection, current.detection.execution_id) if current.detection.execution_id else None
    alias = first.attributes.get('alias') if first else None
    return next((e for e in found if alias and e.attributes.get('alias') == alias), None) or next(
        (e for e in found if e.outcome is not execution.Outcome.PASSED), found[0])


def _record_verification(ctx: CapabilityContext, data: VerificationInput) -> VerifyOutput:
    current = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    defects.detecting_test(current)
    if bool(data.execution_id) == bool(data.run_id):
        raise InvalidValue('Indica la ejecución de la prueba o la corrida del flujo')
    run = _execution(ctx, data.execution_id) if data.execution_id else _in_run(ctx, current, data.run_id)
    if run.implementation_id != current.detection.implementation_id:
        raise InvalidValue('La verificación tiene que ser una ejecución de la prueba que detectó el defecto')
    if run.started_at < current.created_at:
        raise InvalidValue('La verificación tiene que ser posterior al reporte del defecto')
    return _verified(ctx, current, run, data.note)


_REF = dict(requires_project=True)
_EVENTS = ('defect.reported', 'defect.changed')
CAPABILITIES = [
    Capability('defects.report', 'Reporta un defecto: desde una ejecución que falló, desde una exploración del banco '
               'o a mano, con su informe ltw.failure/1 congelado y dónde se detectó.', EffectClass.WRITE, ReportInput,
               DefectOutput, _report, events=_EVENTS, **_REF),
    Capability('defects.get', 'Devuelve un defecto con su evidencia, su ciclo y sus verificaciones.', EffectClass.READ,
               DefectRef, GetOutput, _get, **_REF),
    Capability('defects.list', 'Lista los defectos del proyecto (todos, por estado, abiertos o de una prueba).',
               EffectClass.READ, ListInput, ListOutput, _list, **_REF),
    Capability('defects.history', 'Devuelve las versiones de un defecto: cada cambio y cada transición.',
               EffectClass.READ, DefectRef, HistoryOutput, _history, **_REF),
    Capability('defects.update', 'Cambia título, severidad, prioridad, descripción, atributos o etiquetas.',
               EffectClass.WRITE, UpdateInput, DefectOutput, _update, events=_EVENTS, **_REF),
    Capability('defects.confirm', 'Confirma un defecto detectado.', EffectClass.APPROVE, MoveInput, DefectOutput,
               _mover('confirm'), events=_EVENTS, **_REF),
    Capability('defects.reject', 'Rechaza un defecto (no lo es), diciendo por qué.', EffectClass.APPROVE, MoveInput,
               DefectOutput, _mover('reject'), events=_EVENTS, **_REF),
    Capability('defects.mark_duplicate', 'Marca un defecto como duplicado de otro del proyecto.', EffectClass.APPROVE,
               DuplicateInput, DefectOutput, _duplicate, events=_EVENTS, **_REF),
    Capability('defects.resolve', 'Marca un defecto como corregido: queda esperando la verificación.',
               EffectClass.WRITE, MoveInput, DefectOutput, _mover('resolve'), events=_EVENTS, **_REF),
    Capability('defects.reopen', 'Reabre un defecto cerrado, rechazado, duplicado o corregido.', EffectClass.WRITE,
               MoveInput, DefectOutput, _mover('reopen'), events=_EVENTS, **_REF),
    Capability('defects.close', 'Cierra a mano un defecto corregido que no tiene prueba con que verificarlo, diciendo '
               'cómo se comprobó.', EffectClass.APPROVE, MoveInput, DefectOutput, _mover('close'), events=_EVENTS, **_REF),
    Capability('defects.verification_plan', 'Qué ejecuta verificar la corrección: la prueba que lo detectó, sola o '
               'dentro de su flujo.', EffectClass.READ, DefectRef, PlanOutput, _plan, **_REF),
    Capability('defects.verify', 'Verifica la corrección ejecutando otra vez la prueba que lo detectó: si pasa, el '
               'defecto se cierra; si falla, sigue abierto.', EffectClass.EXECUTE, VerifyInput, VerifyOutput, _verify,
               events=_EVENTS, **_REF),
    Capability('defects.record_verification', 'Registra la verificación de la corrección con una ejecución de la prueba '
               'que lo detectó, o con la corrida del flujo en que se ejecutó.', EffectClass.WRITE, VerificationInput,
               VerifyOutput, _record_verification, events=_EVENTS, **_REF),
]
