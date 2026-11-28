"""Defect capabilities (E6.4a, capability-registry.md): a defect is reported from an execution that failed, from an
exploration in the workbench or by hand, with its `ltw.failure/1` brief frozen; it moves along its lifecycle and is
verified by running the test that detected it again. Every change is a version. Dispatching it to an external
tracker (DefectDispatch) is E6.4b.

Links: DETECTED_IN from the defect to the execution and to the test that detected it; DERIVED_FROM to the
exploration record it came from."""
from __future__ import annotations

import datetime as dt
import json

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
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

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


def _out(d: defects.Defect) -> DefectOut:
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


def _versioned(ctx: CapabilityContext, before, after: defects.Defect, summary: str) -> None:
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


def _report(ctx: CapabilityContext, data: ReportInput) -> DefectOutput:
    if projects.get_project(ctx.connection, ctx.project_id) is None:
        raise NotFound('Proyecto inexistente', project_id=ctx.project_id)
    detection = data.detection
    if detection.implementation_id:
        found = materialization.get_implementation(ctx.connection, detection.implementation_id)
        if found is None or found.project_id != ctx.project_id:
            raise NotFound('La prueba que lo detectó no existe en el proyecto',
                           implementation_id=detection.implementation_id)
    if detection.execution_id and execution.get_execution(ctx.connection, detection.execution_id) is None:
        raise NotFound('La ejecución en que falló no existe', execution_id=detection.execution_id)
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
    _versioned(ctx, None, reported, 'Defecto reportado')
    return DefectOutput(defect=_out(reported))


# --------------------------------------------------------------------------- reads

class DefectRef(_Input):
    defect_id: str = Field(..., max_length=36)


def _get(ctx: CapabilityContext, data: DefectRef) -> DefectOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    ctx.touch(DEFECT, found.id, found.version)
    return DefectOutput(defect=_out(found))


class ListInput(_Input):
    statuses: list[defects.DefectStatus] | None = Field(None, description='Solo esos estados')
    open_only: bool = Field(False, description='Solo los abiertos (detectados, confirmados, entregados, corregidos)')
    implementation_id: str | None = Field(None, max_length=36, description='Solo los que detectó esa prueba')


class ListOutput(BaseModel):
    defects: list[DefectOut] = Field(description='Los más recientes primero')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    statuses = defects.OPEN if data.open_only else data.statuses
    found = defects.find(ctx.connection, ctx.project_id, statuses=statuses, implementation_id=data.implementation_id)
    return ListOutput(defects=[_out(d) for d in found])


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
    _versioned(ctx, before, after, 'Defecto actualizado')
    return DefectOutput(defect=_out(after))


class MoveInput(DefectRef):
    note: str = Field('', description='Por qué (obligatorio al rechazar)')


_MOVE_SUMMARIES = {'confirm': 'Defecto confirmado', 'reject': 'Defecto rechazado', 'resolve': 'Defecto corregido',
                   'reopen': 'Defecto reabierto'}


def _mover(move: str):
    def handler(ctx: CapabilityContext, data: MoveInput) -> DefectOutput:
        before, after = defects.move(ctx.connection, data.defect_id, move, project_id=ctx.project_id,
                                     by=ctx.actor.id, at=utc_now(), note=data.note)
        _versioned(ctx, before, after, _MOVE_SUMMARIES[move])
        return DefectOutput(defect=_out(after))
    return handler


class DuplicateInput(DefectRef):
    original_id: str = Field(..., max_length=36, description='El defecto del que es duplicado')
    note: str = ''


def _duplicate(ctx: CapabilityContext, data: DuplicateInput) -> DefectOutput:
    before, after = defects.mark_duplicate(ctx.connection, data.defect_id, data.original_id,
                                           project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(), note=data.note)
    _versioned(ctx, before, after, 'Marcado como duplicado')
    return DefectOutput(defect=_out(after))


class VerificationInput(DefectRef):
    execution_id: str = Field(..., max_length=36, description='La ejecución de la prueba que lo detectó')
    note: str = ''


def _verify(ctx: CapabilityContext, data: VerificationInput) -> DefectOutput:
    """The fix is verified by an execution of the detecting test: its outcome decides (passed closes)."""
    current = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    run = execution.get_execution(ctx.connection, data.execution_id)
    if run is None:
        raise NotFound('Ejecución inexistente', execution_id=data.execution_id)
    if run.implementation_id != current.detection.implementation_id:
        raise InvalidValue('La verificación tiene que ser una ejecución de la prueba que detectó el defecto')
    passed = run.outcome is not None and run.outcome.value == 'PASSED'
    before, after = defects.record_verification(ctx.connection, current.id, project_id=ctx.project_id,
                                                execution_id=run.id, passed=passed, by=ctx.actor.id, at=utc_now(),
                                                note=data.note)
    traceability.set_outgoing_links(ctx.connection, project_id=after.project_id,
                                    link_type=traceability.LinkType.DETECTED_IN, source_type=DEFECT,
                                    source_id=after.id, source_version=after.version,
                                    targets=[t for t in [(EXECUTION, after.detection.execution_id, None),
                                                         (IMPLEMENTATION, after.detection.implementation_id, None)]
                                             if t[1]], by=ctx.actor.id, at=utc_now())
    _versioned(ctx, before, after, 'Verificación: pasó' if passed else 'Verificación: falló')
    return DefectOutput(defect=_out(after))


# --------------------------------------------------------------------------- export

class ExportInput(DefectRef):
    format: str = Field('json', pattern='^(json|md)$', description='json: el ltw.failure/1; md: su brief')


class ExportOutput(BaseModel):
    filename: str
    media_type: str
    content: str


def _export(ctx: CapabilityContext, data: ExportInput) -> ExportOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    stem = found.code or found.id[:8]
    if data.format == 'md':
        brief = found.failure_brief.get('brief_markdown') or ''
        header = f'# {found.code or ""} {found.title}'.strip()
        body = f'{header}\n\nEstado: {found.status.value} · Severidad: {found.severity.value}\n\n' \
               f'{found.description}\n\n{brief}'.rstrip() + '\n'
        return ExportOutput(filename=f'{stem}.md', media_type='text/markdown', content=body)
    payload = {'format': 'ltw.defect/1', 'code': found.code, 'title': found.title, 'status': found.status.value,
               'severity': found.severity.value, 'priority': found.priority.value, 'description': found.description,
               'attributes': found.attributes, 'failure': found.failure_brief}
    return ExportOutput(filename=f'{stem}.ltw.json', media_type='application/json',
                        content=json.dumps(payload, indent=2, ensure_ascii=False, default=str))


_REF = dict(requires_project=True)
_EVENTS = ('defect.reported', 'defect.changed')
CAPABILITIES = [
    Capability('defects.report', 'Reporta un defecto: desde una ejecución que falló, desde una exploración del banco '
               'o a mano, con su informe ltw.failure/1 congelado y dónde se detectó.', EffectClass.WRITE, ReportInput,
               DefectOutput, _report, events=_EVENTS, **_REF),
    Capability('defects.get', 'Devuelve un defecto con su evidencia, su ciclo y sus verificaciones.', EffectClass.READ,
               DefectRef, DefectOutput, _get, **_REF),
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
    Capability('defects.record_verification', 'Registra la verificación de la corrección: una ejecución de la prueba '
               'que lo detectó; si pasó, el defecto se cierra, si no, sigue abierto.', EffectClass.WRITE,
               VerificationInput, DefectOutput, _verify, events=_EVENTS, **_REF),
    Capability('defects.export', 'Exporta un defecto como ltw.failure/1 (JSON) o como brief en Markdown.',
               EffectClass.READ, ExportInput, ExportOutput, _export, **_REF),
]
