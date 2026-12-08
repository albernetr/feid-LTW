"""Reading one entry of the history (CR-1, CR-21): an execution or the run of a flow or a suite, with the labels a
person reads (what each check and each UI step is, who ran it) already resolved."""
from __future__ import annotations

import base64
import datetime as dt
import re
import uuid
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.test_items import api as test_items
from feid_quality.platform import trackers
from feid_quality.platform.files import evidence_folder
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound, PreconditionFailed

from ..context import CapabilityContext
from .execution import ExecutionModel, execution_from_model
from .connectors import tracker_client, usable_connection
from ..descriptor import Capability

EXECUTION, RUN = ArtifactType.TEST_EXECUTION.value, ArtifactType.TEST_RUN.value


class RecordRef(BaseModel):
    """An entry of the history, or a run that was never saved (a try in the bench, a conversation turn): one of the
    two. Everything about a run (its detail, its evidence, the verdict, the failure brief) reads either the same way."""
    model_config = ConfigDict(extra='forbid')
    record_id: str | None = Field(None, max_length=36, description='Una ejecución, o la corrida de un flujo o una suite')
    unsaved: ExecutionModel | None = Field(None, description='Una corrida que nunca se guardó, tal como se ejecutó')

    @model_validator(mode='after')
    def _one_of(self):
        if (self.record_id is None) == (self.unsaved is None):
            raise ValueError('Indica record_id o unsaved (uno de los dos)')
        return self


class RecordOut(BaseModel):
    id: str
    project_id: str
    run_id: str
    kind: str = Field(description='api | ui | screenshot | video | suite (flujo) | suite_group (suite)')
    name: str
    status: str | None
    started_at: str
    finished_at: str | None
    executed_by: str | None
    executed_by_name: str = ''
    error: str = ''
    implementation_id: str | None
    environment_id: str | None
    workflow_id: str | None
    workflow_name: str | None
    alias: str | None
    http_status: int | None
    network_error: bool = False
    duration_ms: float | None
    request: dict | None
    response: dict | None
    enriched: list[str]
    extracted: dict
    assertions: list[dict] = Field(description='{rule, passed, actual, label}')
    steps: list[dict] = Field(description='Pasos UI: {index, action, passed, screenshot?, label}')
    evidence: dict = Field(description='{screenshot?, trace?, video?}: nombres de archivo en la carpeta de evidencias')
    children: list[dict] = Field(description='Lo que corrió un flujo o una suite, con `recorded` si su detalle existe')
    draws: list[dict] = Field([], description='Los sorteos de un flujo: {alias, dataset, row} (qué fila usó)')
    snapshot: dict
    saved: bool = Field(description='Si es una entrada del historial (no un intento sin guardar)')


def user_name(connection, user_id: str | None) -> str:
    return governance.actor_names(connection).of(user_id)


def record_view(connection, project_id: str, record_id: str) -> dict:
    """The entry with its labels; NotFound when it is not an entry of the project's history."""
    found = execution.get_execution(connection, record_id)
    if found is not None and found.project_id == project_id:
        view = execution.execution_view(found)
    else:
        run = execution.get_run(connection, record_id)
        if run is None or run.project_id != project_id or run.target_type.value not in execution.HISTORY_RUN_TYPES:
            raise NotFound('Esa ejecución ya no está en el historial', record_id=record_id)
        view = execution.run_view(run)
    return _labeled(connection, view, saved=True)


def source_view(ctx: CapabilityContext, data: RecordRef) -> dict:
    """The view of what `data` points to: an entry of the history or a run that was never saved."""
    if data.record_id is not None:
        return record_view(ctx.connection, ctx.project_id, data.record_id)
    return _labeled(ctx.connection, execution.execution_view(execution_from_model(ctx, data.unsaved)), saved=False)


def _labeled(connection, view: dict, *, saved: bool) -> dict:
    view['saved'] = saved
    for item in view['assertions']:
        item['label'] = materialization.ASSERTION_TYPES.get(item['rule'].get('type'), {}).get('label') \
            or item['rule'].get('type', '')
    for step in view['steps']:
        step['label'] = materialization.STEP_ACTIONS.get(step.get('action'), {}).get('label', step.get('action', ''))
    for child in view['children']:
        child_id = child.get('run_id')
        child['recorded'] = bool(child_id) and (execution.get_execution(connection, child_id) is not None
                                                or execution.get_run(connection, child_id) is not None)
    view['executed_by_name'] = user_name(connection, view['executed_by'])
    return view


def _get(ctx: CapabilityContext, data: RecordRef) -> RecordOut:
    view = source_view(ctx, data)
    if view['saved']:
        ctx.touch(RUN if view['kind'] in ('suite', 'suite_group') else EXECUTION, view['id'])
    return RecordOut(**view)


# --------------------------------------------------------------------------- its evidence, as a document (ltw.evidence/1)

MEDIA = {'html': 'text/html', 'pdf': 'application/pdf', 'md': 'text/markdown',
         'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
TEAM_FOLDER_SETTING = 'evidence_folder'   # chosen in Configuraciones → Base de datos


class VerdictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    passed: bool
    reasoning: str = Field('', max_length=20000)


class EvidenceInput(RecordRef):
    format: str = Field('html', pattern='^(html|pdf|docx|md)$')
    verdict: VerdictIn | None = Field(None, description='El veredicto del modelo para esta entrada, si se pidió')


class EvidenceOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str


def evidence_path(ref: dict) -> str | None:
    """Where an evidence file of an entry of the history is ({id, filename}: a capture, a UI step's screenshot); None
    when it was purged."""
    try:
        return str(evidence_folder.resolve(execution.evidence_dir(), str(ref['id']), ref['filename']))
    except (ValueError, FileNotFoundError, KeyError, TypeError):
        return None


def entries(ctx: CapabilityContext):
    """Finds the view of an entry a flow or a suite ran; None when it is not there any more."""
    def lookup(record_id: str) -> dict | None:
        try:
            return record_view(ctx.connection, ctx.project_id, record_id)
        except NotFound:
            return None
    return lookup


def evidence_meta(report: dict) -> str:
    started = f' · inicio {representation.local_time(report["started_at"])}' if report.get('started_at') else ''
    return f'Corrida {report["run_id"]} · generada {representation.local_time(report["generated_at"])}{started}'


def _evidence(ctx: CapabilityContext, data: EvidenceInput) -> tuple[str, bytes]:
    view = source_view(ctx, data)

    verdict = {'pass': data.verdict.passed, 'reasoning': data.verdict.reasoning} if data.verdict else None
    generated = utc_now().isoformat()
    report = execution.evidence_report(view, entries(ctx), generated, verdict)
    meta = evidence_meta(report)
    content = representation.export_document(report['title'], {'body': representation.evidence_document.blocks(report, evidence_path=evidence_path)}, data.format, meta=meta)
    stem = re.sub(r'[\\/:*?"<>|]+', '_', report['title'] or view['id']).replace(' ', '_')
    return f'{stem}.{data.format}', content


def _export(ctx: CapabilityContext, data: EvidenceInput) -> EvidenceOutput:
    filename, content = _evidence(ctx, data)
    return EvidenceOutput(filename=filename, media_type=MEDIA[data.format],
                          content_base64=base64.b64encode(content).decode('ascii'))


class SavedOutput(BaseModel):
    path: str


class ViewOutput(BaseModel):
    record_id: str
    file: str = Field(description='Abrirlo en /evidence/<record_id>/<file>')


def _view(ctx: CapabilityContext, data: EvidenceInput) -> ViewOutput:
    """The HTML evidence kept next to the entry's own files, to open it in a new tab."""
    record_id = data.record_id or data.unsaved.id
    _, content = _evidence(ctx, data.model_copy(update={'format': 'html'}))
    return ViewOutput(record_id=record_id, file=execution.write_evidence_view(record_id, content.decode('utf-8')))


class ConversationEvidenceInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field('Conversación', max_length=250)
    executions: list[ExecutionModel] = Field(..., min_length=1, description='Los turnos elegidos (no guardados)')
    format: str = Field('html', pattern='^(html|pdf|docx|md)$')
    verdict: VerdictIn | None = Field(None, description='El veredicto del modelo sobre la conversación, si se pidió')
    action: str = Field('export', pattern='^(export|view|save)$',
                        description='export: el archivo; view: dejarlo para abrir en una pestaña; save: a la carpeta '
                                    'del equipo')


class ConversationEvidenceOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str | None = None
    view_id: str | None = Field(None, description='view: abrirlo en /evidence/<view_id>/<file>')
    file: str | None = None
    path: str | None = Field(None, description='save: dónde quedó')


def _conversation_evidence(ctx: CapabilityContext, data: ConversationEvidenceInput) -> ConversationEvidenceOutput:
    """The evidence of a whole conversation: the turns chosen, each as a step, and the verdict if there is one."""
    fmt = 'html' if data.action == 'view' else data.format
    views = [source_view(ctx, RecordRef(unsaved=e)) for e in data.executions]
    verdict = {'pass': data.verdict.passed, 'reasoning': data.verdict.reasoning} if data.verdict else None
    generated = utc_now().isoformat()
    report = execution.evidence_report_of_many(data.title.strip() or 'Conversación', views, generated, verdict)
    content = representation.export_document(report['title'], {'body': representation.evidence_document.blocks(report, evidence_path=evidence_path)}, fmt,
                                             meta=f'Conversación · generada {representation.local_time(generated)}')
    filename = f'{re.sub(r"[\\/:*?<>|]+", "_", report["title"]).replace(" ", "_")}.{fmt}'
    out = ConversationEvidenceOutput(filename=filename, media_type=MEDIA[fmt])
    if data.action == 'export':
        out.content_base64 = base64.b64encode(content).decode('ascii')
    elif data.action == 'view':
        out.view_id = str(uuid.uuid4())
        out.file = execution.write_evidence_view(out.view_id, content.decode('utf-8'))
    else:
        local = dt.datetime.now().astimezone()
        stamped = f'{Path(filename).stem}-{local.strftime("%Y%m%d-%H%M%S")}{Path(filename).suffix}'
        try:
            out.path = str(evidence_folder.save_unique(team_folder(ctx.connection), stamped, content))
        except ValueError as exc:
            raise PreconditionFailed(str(exc)) from exc
    return out


def team_folder(connection) -> Path:
    folder = governance.get_setting(connection, TEAM_FOLDER_SETTING) or ''
    if not folder:
        raise PreconditionFailed('Todavía no configuraste una carpeta de evidencia (Configuraciones → Base de datos)')
    return Path(folder)


def _save(ctx: CapabilityContext, data: EvidenceInput) -> SavedOutput:
    """The evidence (as html by default) into the team's evidence folder; never over an existing file."""
    filename, content = _evidence(ctx, data)
    local = dt.datetime.now().astimezone()   # the person reads the file name: their own clock
    stamped = f'{Path(filename).stem}-{local.strftime("%Y%m%d-%H%M%S")}{Path(filename).suffix}'
    try:
        return SavedOutput(path=str(evidence_folder.save_unique(team_folder(ctx.connection), stamped, content)))
    except ValueError as exc:
        raise PreconditionFailed(str(exc)) from exc


class TeamFileInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    filename: str = Field(..., max_length=255)
    content_base64: str = Field(..., max_length=200_000_000)


def _save_team_file(ctx: CapabilityContext, data: TeamFileInput) -> SavedOutput:
    """A file the person keeps (an execution's video, a capture) into the team's evidence folder."""
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except ValueError as exc:
        raise PreconditionFailed('El contenido del archivo no es base64 válido') from exc
    try:
        return SavedOutput(path=str(evidence_folder.save_unique(team_folder(ctx.connection), data.filename, content)))
    except ValueError as exc:
        raise PreconditionFailed(str(exc)) from exc


# --------------------------------------------------------------------------- the AI's verdict on a case run

NO_CRITERION = 'inferido del caso y sus aserciones (sin Funcionalidad ligada)'


class CriterionOutput(BaseModel):
    text: str = Field(description='Contra qué se evalúa (vacío: el modelo lo infiere)')
    source: str = Field(description='De dónde sale el criterio, para decírselo a la persona')


def criterion(connection, view: dict) -> CriterionOutput:
    """Today the only explicit criterion of an API/UI case run is the Funcionalidad of the flow it was a step of."""
    workflow = materialization.get_workflow(connection, view['workflow_id']) if view['workflow_id'] else None
    feature_id = (workflow.attributes.get('feature_id') if workflow else None)
    feature = projects.get_feature(connection, feature_id) if feature_id else None
    description = feature.description if feature else ''
    if feature and description:
        return CriterionOutput(text=description, source=f'Funcionalidad «{feature.name}»')
    return CriterionOutput(text='', source=NO_CRITERION)


def _criterion(ctx: CapabilityContext, data: RecordRef) -> CriterionOutput:
    return criterion(ctx.connection, source_view(ctx, data))


class VerdictOutput(BaseModel):
    passed: bool
    reasoning: str
    criterion_source: str


def _verdict(ctx: CapabilityContext, data: RecordRef) -> VerdictOutput:
    """Asks the connected model; nothing is stored (the verdict can go into the evidence when it is exported)."""
    view = source_view(ctx, data)
    if view['kind'] not in ('api', 'ui'):
        raise PreconditionFailed('El veredicto del modelo es para la corrida de un Caso API o UI')
    found = criterion(ctx.connection, view)
    system, user = execution.verdict_messages(view, found.text)
    try:
        raw = governance.ask_model(ctx.connection, system, governance.redact_secrets(ctx.connection, user))
        answer = execution.read_verdict(raw)
    except (governance.ModelUnavailable, execution.UnusableVerdict) as exc:
        raise PreconditionFailed(str(exc)) from exc
    return VerdictOutput(passed=answer['pass'], reasoning=answer['reasoning'], criterion_source=found.source)


# --------------------------------------------------------------------------- why a run failed (ltw.failure/1)

class FailureReportPorts:
    """What a failure report reads from other modules: the environment, the contract operations of the project's
    components and the drift the Observer saw in that interface's traffic."""

    def __init__(self, connection) -> None:
        self._connection = connection

    def rule_label(self, rule_type):
        return materialization.ASSERTION_TYPES.get(rule_type, {}).get('label', rule_type)

    def environment(self, environment_id):
        found = execution.get_environment(self._connection, environment_id) if environment_id else None
        return {'name': found.name, 'base_url': found.base_url} if found else {}

    def operations(self, project_id):
        return [({'name': c.name}, operation)
                for c in test_items.list_items(self._connection, project_id, test_items.TestItemKind.COMPONENT)
                for operation in c.definition.get('operations', [])]

    def path_matches(self, template, path):
        return bool(exploration.template_regex(template).match(path))

    def response_schema(self, operation, status):
        return test_items.operation_response_schema(operation, status)

    def sample_request(self, operation):
        return materialization.sample_request_for_operation(operation)

    def observed_drift(self, project_id, environment_name, method, path):
        template = exploration.normalize_path(path)
        found = exploration.get_interface(self._connection,
                                          exploration.interface_id(project_id, environment_name, method, template))
        return list((found.learnt.get('drift') if found else None) or [])


class FailureOutput(BaseModel):
    failure: dict = Field(description='ltw.failure/1, con brief_markdown listo para pegar')


class FailureInput(RecordRef):
    within_flow: bool = Field(True, description='Incluir su lugar dentro del flujo que la corrió (y los pasos previos)')
    rerun_command: str | None = Field(None, max_length=2000, description='Con qué se vuelve a ejecutar, para «Cómo reproducir»')


def failure_of(connection, project_id: str, record_id: str, within_flow: bool = True) -> dict:
    return failure_of_view(connection, record_view(connection, project_id, record_id), within_flow)


def failure_of_view(connection, view: dict, within_flow: bool = True, rerun_command: str | None = None) -> dict:
    if view['kind'] not in ('api', 'ui'):
        raise PreconditionFailed('Ejecución inexistente o sin detalle de petición')
    flow_run = None
    if within_flow and view['workflow_id'] and view['run_id'] != view['id']:
        parent = execution.get_run(connection, view['run_id'])
        if parent is not None and parent.target_type.value == 'WORKFLOW':
            flow_run = execution.run_view(parent)
    return execution.failure_report(view, FailureReportPorts(connection), flow_run, rerun_command)


def _failure(ctx: CapabilityContext, data: FailureInput) -> FailureOutput:
    return FailureOutput(failure=failure_of_view(ctx.connection, source_view(ctx, data), data.within_flow,
                                                 data.rerun_command))


class ExplainInput(RecordRef):
    send: bool = Field(False, description='false: solo lo que se enviaría (para mostrarlo antes); true: preguntarle')
    documentation: str = Field('', max_length=20000, description='Lo que se escribió de la prueba tal como la ve quien '
                               'pregunta (puede tener cambios sin guardar); vacío: la de la prueba guardada, si la hay')
    collection_item_id: str | None = Field(None, max_length=36, description='El elemento de colección que se probó: '
                                           'aporta la documentación de su colección y de sus carpetas')


class ExplainOutput(BaseModel):
    system: str
    user: str = Field(description='Lo que sale de esta máquina, con los secretos ya quitados')
    answer: str | None = Field(description='La explicación del modelo (Markdown), si se le preguntó')


def _documentation(ctx: CapabilityContext, data: ExplainInput, view: dict) -> list[tuple[str, str]]:
    """What the team wrote about the test and where it lives: its collection and folders, then the test itself."""
    found: list[tuple[str, str]] = []
    if data.collection_item_id:
        try:
            found += exploration.item_documentation(ctx.connection, data.collection_item_id, ctx.actor.id,
                                                    ctx.project_id)
        except NotFound:
            pass                                      # an item that is no longer there only means less context
    text = data.documentation
    if not text.strip() and view.get('implementation_id'):
        saved = materialization.get_implementation(ctx.connection, view['implementation_id'])
        text = ((saved.attributes if saved else {}) or {}).get('docs') or ''
    return found + [('La prueba', text)]


def _ask_about_failure(ctx: CapabilityContext, system: str, user: str, send: bool) -> ExplainOutput:
    user = governance.redact_secrets(ctx.connection, user)
    answer = None
    if send:
        try:
            answer = governance.ask_model(ctx.connection, system, user)
        except governance.ModelUnavailable as exc:
            raise PreconditionFailed(str(exc)) from exc
    return ExplainOutput(system=system, user=user, answer=answer)


def _explain(ctx: CapabilityContext, data: ExplainInput) -> ExplainOutput:
    """The model's explanation of why a run failed, from its ltw.failure/1 brief; first, what would be sent."""
    view = source_view(ctx, data)
    brief = failure_of_view(ctx.connection, view, within_flow=False)
    system, user = execution.explanation_messages(brief, _documentation(ctx, data, view))
    return _ask_about_failure(ctx, system, user, data.send)


class FollowUpTurn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    who: str = Field(description='user o assistant')
    text: str = Field(max_length=20000)


class FollowUpInput(ExplainInput):
    turns: list[FollowUpTurn] = Field([], max_length=100, description='Lo hablado hasta ahora sobre este fallo; se '
                                      'guarda en quien pregunta, no aquí: cada pregunta reenvía el informe y lo último dicho')
    question: str = Field(..., min_length=1, max_length=20000)


def _follow_up(ctx: CapabilityContext, data: FollowUpInput) -> ExplainOutput:
    """One more question about the same failure; first, what would be sent. Nothing is kept on this side."""
    view = source_view(ctx, data)
    brief = failure_of_view(ctx.connection, view, within_flow=False)
    system, user = execution.follow_up_messages(brief, _documentation(ctx, data, view),
                                                [t.model_dump() for t in data.turns], data.question)
    return _ask_about_failure(ctx, system, user, data.send)


# --------------------------------------------------------------------------- its evidence, into a ticket

class DestinationOut(BaseModel):
    id: str = Field(description='La conexión del proyecto con un gestor')
    name: str
    platform: str


class DestinationsOutput(BaseModel):
    destinations: list[DestinationOut]


def _destinations(ctx: CapabilityContext, data: BaseModel) -> DestinationsOutput:
    return DestinationsOutput(destinations=[
        DestinationOut(id=policy.id, name=connector.name + (f' · {policy.target}' if policy.target else ''),
                       platform=governance.PROVIDER_LABELS.get(connector.provider, connector.provider))
        for connector, policy in governance.connections(ctx.connection, ctx.project_id)])


class AttachInput(EvidenceInput):
    destination_id: str = Field(..., max_length=36)
    ticket: str = Field(..., min_length=1, max_length=64, description='La clave de Jira (PROJ-123) o el número del '
                                                                      'work item de Azure DevOps')


class AttachOutput(BaseModel):
    filename: str
    ticket: str


def _attach(ctx: CapabilityContext, data: AttachInput) -> AttachOutput:
    """Sends the evidence to a ticket of the project's tracker, only if the installation lets evidence go there."""
    connector, policy, access = usable_connection(ctx, data.destination_id)
    if governance.EVIDENCE not in access.data_policy.allowed_data:
        raise PreconditionFailed(f'No se deja salir evidencia hacia «{connector.name}» (Integraciones).')
    filename, content = _evidence(ctx, data)
    ticket = data.ticket.strip()
    try:
        tracker_client(connector).attach(policy.target, ticket, filename, content, MEDIA[data.format])
    except trackers.TrackerError as exc:
        raise PreconditionFailed(str(exc)) from exc
    return AttachOutput(filename=filename, ticket=ticket)


class _NoInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


CAPABILITIES = [
    Capability('execution.records.get', 'Una entrada del historial lista para leer: lo enviado y recibido, lo '
               'verificado, sus pasos, su evidencia y, si es un flujo o una suite, lo que corrió.', EffectClass.READ,
               RecordRef, RecordOut, _get, requires_project=True),
    Capability('execution.evidence_report.export', 'La evidencia de una entrada del historial como archivo (html, pdf, '
               'docx o md), paso a paso.', EffectClass.READ, EvidenceInput, EvidenceOutput, _export,
               requires_project=True),
    Capability('execution.evidence_report.save', 'Guarda la evidencia de una entrada en la carpeta de evidencia del '
               'equipo, sin pisar archivos.', EffectClass.WRITE, EvidenceInput, SavedOutput, _save,
               requires_project=True),
    Capability('execution.evidence_report.view', 'Deja la evidencia en HTML junto a los archivos de la entrada, para '
               'abrirla en una pestaña.', EffectClass.WRITE, EvidenceInput, ViewOutput, _view, requires_project=True),
    Capability('execution.evidence_report.of_conversation', 'La evidencia de una conversación (los turnos elegidos, '
               'cada uno como paso, y el veredicto si se pidió): el archivo, para abrirlo en una pestaña o en la '
               'carpeta del equipo.', EffectClass.WRITE, ConversationEvidenceInput, ConversationEvidenceOutput,
               _conversation_evidence, requires_project=True),
    Capability('execution.team_folder.save', 'Guarda un archivo (un video, una captura) en la carpeta de evidencia del '
               'equipo, sin pisar archivos.', EffectClass.WRITE, TeamFileInput, SavedOutput, _save_team_file),
    Capability('execution.verdict.criterion', 'Contra qué evaluaría el modelo una corrida (y de dónde sale ese '
               'criterio).', EffectClass.READ, RecordRef, CriterionOutput, _criterion, requires_project=True),
    Capability('execution.verdict.ask', 'Pide al modelo de IA conectado un veredicto razonado sobre la corrida de un '
               'Caso API o UI. No guarda nada.', EffectClass.SUGGEST, RecordRef, VerdictOutput, _verdict,
               requires_project=True),
    Capability('execution.failure.explain', 'Lo que el modelo de IA conectado explica de una corrida que falló (qué '
               'pasó, causa probable, dónde corregir); sin `send`, solo lo que se le enviaría. No guarda nada.',
               EffectClass.SUGGEST, ExplainInput, ExplainOutput, _explain, requires_project=True),
    Capability('execution.failure.follow_up', 'Una pregunta más al modelo de IA conectado sobre el mismo fallo, con lo '
               'hablado hasta ahora; sin `send`, solo lo que se le enviaría. No guarda nada.', EffectClass.SUGGEST,
               FollowUpInput, ExplainOutput, _follow_up, requires_project=True),
    Capability('execution.failure.get', 'Por qué falló una corrida (ltw.failure/1): lo enviado, lo esperado, lo '
               'recibido, un diagnóstico heurístico, dónde mirar y cómo reproducirlo.', EffectClass.READ, FailureInput,
               FailureOutput, _failure, requires_project=True),
    Capability('execution.evidence_report.destinations', 'A qué gestores (Jira, Azure DevOps) puede enviar evidencia el '
               'proyecto.', EffectClass.READ, _NoInput, DestinationsOutput, _destinations, requires_project=True),
    Capability('execution.evidence_report.attach', 'Adjunta la evidencia de una entrada a un ticket o work item del '
               'gestor, si la instalación deja salir evidencia hacia él.', EffectClass.EXECUTE, AttachInput,
               AttachOutput, _attach, requires_project=True),
]
