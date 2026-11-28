"""Defect capabilities (E6.4a, capability-registry.md): a defect is reported from an execution that failed, from an
exploration in the workbench or by hand, with its `ltw.failure/1` brief frozen; it moves along its lifecycle and is
verified by running the test that detected it again. Every change is a version. Dispatching it to an external
tracker (DefectDispatch) is E6.4b, at the end of this module.

Links: DETECTED_IN from the defect to the execution and to the test that detected it; DERIVED_FROM to the
exploration record it came from."""
from __future__ import annotations

import dataclasses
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


# --------------------------------------------------------------------------- dispatch (E6.4b)
# A defect goes to the project's defect destination (governance): a work item of Azure DevOps or an issue of Jira.
# Its evidence leaves only if the installation and the project both allow it (P12). The tracker's state is read back
# on demand; «fixed there» moves the defect to RESOLVED, and verifying in LTW can close or reactivate it there.

import base64  # noqa: E402
import uuid  # noqa: E402

from feid_quality.modules.governance import api as governance  # noqa: E402
from feid_quality.platform import trackers  # noqa: E402
from feid_quality.shared_kernel.errors import PreconditionFailed  # noqa: E402

from .governance import tracker_client  # noqa: E402


class DispatchOut(BaseModel):
    id: str
    connector_id: str
    connector_name: str
    provider: str
    target: str
    status: str
    external_id: str | None
    external_url: str | None
    external_status: str
    external_category: str
    fixed_outside: bool
    linked: bool
    error: str
    dispatched_by: str
    dispatched_at: dt.datetime
    last_synced_at: dt.datetime | None


def _dispatch_out(ctx: CapabilityContext, x: defects.DefectDispatch) -> DispatchOut:
    connector = governance.find_connector(ctx.connection, x.connector_id)
    return DispatchOut(id=x.id, connector_id=x.connector_id, connector_name=connector.name if connector else '(eliminado)',
                       provider=connector.provider if connector else '', target=x.target, status=x.status.value,
                       external_id=x.external_id, external_url=x.external_url, external_status=x.external_status,
                       external_category=x.external_category, fixed_outside=x.fixed_outside, linked=x.linked,
                       error=x.error, dispatched_by=x.dispatched_by, dispatched_at=x.dispatched_at,
                       last_synced_at=x.last_synced_at)


class DispatchesOutput(BaseModel):
    dispatches: list[DispatchOut] = Field(description='La más reciente al final: es la entrega vigente')


def _dispatches(ctx: CapabilityContext, data: DefectRef) -> DispatchesOutput:
    return DispatchesOutput(dispatches=[_dispatch_out(ctx, x) for x in
                                        defects.dispatches(ctx.connection, data.defect_id, ctx.project_id)])


def _destination(ctx: CapabilityContext):
    found = governance.defect_destination(ctx.connection, ctx.project_id)
    if found is None:
        raise PreconditionFailed('Este proyecto no tiene a dónde entregar sus defectos: elige un gestor en '
                                 '«Integraciones» (destino de defectos del proyecto)')
    connector, policy, access = found
    if not access.allowed:
        raise PreconditionFailed(access.reason)
    return connector, policy, governance.EVIDENCE in access.data_policy.allowed_data


def _labels(ctx: CapabilityContext, d: defects.Defect) -> dict[str, str]:
    schema = representation.resolve_schema(ctx.connection, ctx.project_id, d.schema_ref, d.schema_version)
    return {f.key: f.label for f in schema.fields}


class PreviewOutput(BaseModel):
    connector_name: str
    provider: str
    target: str
    work_item_type: str
    evidence_allowed: bool = Field(description='La instalación y el proyecto dejan salir la evidencia')
    title: str
    text: str = Field(description='Lo que se envía como descripción o pasos para reproducir')


def _preview(ctx: CapabilityContext, data: DefectRef) -> PreviewOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    connector, policy, evidence = _destination(ctx)
    sent = defects.dispatch_content(found, _labels(ctx, found))
    return PreviewOutput(connector_name=connector.name, provider=connector.provider,
                         target=policy.settings.get('target') or '',
                         work_item_type=policy.settings.get('work_item_type') or 'Bug', evidence_allowed=evidence,
                         title=sent['title'], text=sent['text'])


class AttachmentIn(_Input):
    filename: str = Field(..., max_length=200)
    media_type: str = Field('application/octet-stream', max_length=100)
    content_base64: str


class DispatchInput(DefectRef):
    existing_id: str | None = Field(None, max_length=64, description='Vincular a un work item o issue que ya existe')
    include_evidence: bool = Field(True, description='Adjuntar la evidencia (solo si la política lo permite)')
    attachments: list[AttachmentIn] = Field([], description='Otros adjuntos de la evidencia (p. ej. el PDF)')


class DispatchOutput(BaseModel):
    ok: bool
    message: str
    defect: DefectOut
    dispatch: DispatchOut | None


def _dispatch(ctx: CapabilityContext, data: DispatchInput) -> DispatchOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    if found.status not in (defects.DefectStatus.DETECTED, defects.DefectStatus.CONFIRMED):
        raise PreconditionFailed('Solo se entrega un defecto detectado o confirmado')
    connector, policy, evidence = _destination(ctx)
    target, item_type = policy.settings.get('target') or '', policy.settings.get('work_item_type') or 'Bug'
    client = tracker_client(connector)
    sent = defects.dispatch_content(found, _labels(ctx, found))
    at = utc_now()
    base = dict(id=str(uuid.uuid4()), defect_id=found.id, connector_id=connector.id, target=target,
                dispatched_by=ctx.actor.id, dispatched_at=at)
    try:
        if data.existing_id:
            state = client.state(target, data.existing_id.strip())
            item = {'id': data.existing_id.strip(), 'url': client.url(target, data.existing_id.strip()),
                    'state': state['name']}
            client.comment(target, item['id'], f'<p>{sent["html"]}</p>', sent['text'])
            category = state['category']
        else:
            item = client.create(target, item_type, sent['title'], sent['html'], sent['text'], found.severity.value,
                                 found.priority.value, ['LTW'])
            category = 'open'
        attached = 0
        if data.include_evidence and evidence and found.failure_brief:
            client.attach(target, item['id'], f'{found.code or found.id[:8]}.ltw.json',
                          json.dumps(found.failure_brief, indent=2, ensure_ascii=False, default=str).encode('utf-8'),
                          'application/json')
            attached += 1
            for extra in data.attachments:
                client.attach(target, item['id'], extra.filename, base64.b64decode(extra.content_base64),
                              extra.media_type)
                attached += 1
    except trackers.TrackerError as exc:
        failed = defects.DefectDispatch(status=defects.DispatchStatus.FAILED, error=str(exc), **base)
        defects.record_dispatch(ctx.connection, found.id, project_id=ctx.project_id, dispatch=failed,
                                by=ctx.actor.id, at=at)
        ctx.touch(DEFECT, found.id, found.version)
        return DispatchOutput(ok=False, message=str(exc), defect=_out(found), dispatch=_dispatch_out(ctx, failed))
    dispatch = defects.DefectDispatch(status=defects.DispatchStatus.SENT, external_id=item['id'],
                                      external_url=item['url'], external_status=item.get('state') or '',
                                      external_category=category, linked=bool(data.existing_id), **base)
    before, after = defects.record_dispatch(ctx.connection, found.id, project_id=ctx.project_id, dispatch=dispatch,
                                            by=ctx.actor.id, at=at)
    _versioned(ctx, before, after, f'Entregado a {connector.name}: {item["id"]}')
    note = f'{"Vinculado a" if data.existing_id else "Creado"} {item["id"]} en {connector.name}' + \
        (f' con {attached} adjunto(s)' if attached else ('; sin evidencia (la política no la deja salir)'
                                                         if data.include_evidence and not evidence else ''))
    return DispatchOutput(ok=True, message=note, defect=_out(after), dispatch=_dispatch_out(ctx, dispatch))


def _current(ctx: CapabilityContext, found: defects.Defect):
    dispatch = defects.current_dispatch(ctx.connection, found.id)
    if dispatch is None:
        raise PreconditionFailed('El defecto no se ha entregado a ningún gestor')
    connector = governance.find_connector(ctx.connection, dispatch.connector_id)
    if connector is None:
        raise PreconditionFailed('El conector con que se entregó ya no existe')
    return dispatch, connector


class SyncOutput(BaseModel):
    ok: bool
    message: str
    changed: bool = Field(description='El defecto cambió de estado por lo que dice el gestor')
    defect: DefectOut
    dispatch: DispatchOut | None


def _sync(ctx: CapabilityContext, data: DefectRef) -> SyncOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    dispatch, connector = _current(ctx, found)
    try:
        state = tracker_client(connector).state(dispatch.target, dispatch.external_id)
    except (trackers.TrackerError, PreconditionFailed) as exc:
        ctx.touch(DEFECT, found.id, found.version)
        return SyncOutput(ok=False, message=str(exc), changed=False, defect=_out(found),
                          dispatch=_dispatch_out(ctx, dispatch))
    synced = dataclasses.replace(dispatch, status=defects.DispatchStatus.SYNCED, external_status=state['name'],
                                 external_category=state['category'], last_synced_at=utc_now(), error='')
    before, after = defects.record_sync(ctx.connection, found.id, project_id=ctx.project_id, dispatch=synced,
                                        by=ctx.actor.id, at=utc_now())
    _versioned(ctx, before, after, f'Corregido según {connector.name}')
    return SyncOutput(ok=True, message=f'{dispatch.external_id}: {state["name"]}', changed=after.version != before.version,
                      defect=_out(after), dispatch=_dispatch_out(ctx, synced))


class NotifyInput(DefectRef):
    action: str = Field(..., pattern='^(close|reactivate)$', description='close: verificado; reactivate: sigue fallando')
    note: str = ''


def _notify(ctx: CapabilityContext, data: NotifyInput) -> SyncOutput:
    """After a verification in LTW: closes the item there (it passed) or reactivates it with a comment (it did not)."""
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    dispatch, connector = _current(ctx, found)
    client = tracker_client(connector)
    last = found.verifications[-1] if found.verifications else None
    passed = data.action == 'close'
    text = (f'Verificado en LTW: la prueba que detectó {found.code or "el defecto"} pasó.' if passed else
            f'Verificado en LTW: la prueba que detectó {found.code or "el defecto"} sigue fallando.') + \
        (f' Ejecución {last.execution_id}.' if last else '') + (f' {data.note}' if data.note else '')
    try:
        client.comment(dispatch.target, dispatch.external_id, f'<p>{text}</p>', text)
        name = client.move(dispatch.target, dispatch.external_id, 'done' if passed else 'open')
    except trackers.TrackerError as exc:
        ctx.touch(DEFECT, found.id, found.version)
        return SyncOutput(ok=False, message=str(exc), changed=False, defect=_out(found),
                          dispatch=_dispatch_out(ctx, dispatch))
    synced = dataclasses.replace(dispatch, status=defects.DispatchStatus.SYNCED, external_status=name,
                                 external_category='done' if passed else 'open', last_synced_at=utc_now())
    defects.record_sync(ctx.connection, found.id, project_id=ctx.project_id, dispatch=synced, by=ctx.actor.id,
                        at=utc_now())
    ctx.touch(DEFECT, found.id, found.version)
    return SyncOutput(ok=True, message=f'{dispatch.external_id}: {name}', changed=False, defect=_out(found),
                      dispatch=_dispatch_out(ctx, synced))


CAPABILITIES += [
    Capability('defects.dispatches', 'Lista las entregas de un defecto a gestores externos.', EffectClass.READ,
               DefectRef, DispatchesOutput, _dispatches, **_REF),
    Capability('defects.dispatch_preview', 'Muestra lo que saldría hacia el gestor del proyecto, y si la evidencia '
               'puede salir.', EffectClass.READ, DefectRef, PreviewOutput, _preview, **_REF),
    Capability('defects.dispatch', 'Entrega el defecto al gestor del proyecto: crea el work item o el issue (o lo '
               'vincula a uno existente) y adjunta la evidencia si la política lo permite.', EffectClass.EXECUTE,
               DispatchInput, DispatchOutput, _dispatch, events=_EVENTS, **_REF),
    Capability('defects.sync', 'Lee el estado del work item o issue; si el gestor lo da por corregido, el defecto '
               'queda corregido esperando la verificación.', EffectClass.EXECUTE, DefectRef, SyncOutput, _sync,
               events=_EVENTS, **_REF),
    Capability('defects.notify_tracker', 'Tras verificar en LTW: cierra el work item (pasó) o lo reactiva con un '
               'comentario (sigue fallando).', EffectClass.EXECUTE, NotifyInput, SyncOutput, _notify,
               events=_EVENTS, **_REF),
]
