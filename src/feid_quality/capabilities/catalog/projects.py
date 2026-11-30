"""Projects capabilities. The project an operation works on travels as the pipeline's `project_id`, not in the
payload, so audit and authorization see it the same way for every capability."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.defects import api as defects
from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.test_items import api as test_items
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .environments import forget_on_this_machine

PROJECT = ArtifactType.PROJECT.value
CodedType = ArtifactType   # validated against projects.CODED_TYPES by the use case


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class CodeCounterOut(BaseModel):
    artifact_type: str
    prefix: str
    next_value: int


class ProjectOut(BaseModel):
    id: str
    name: str
    description: str
    lifecycle_status: str
    settings: dict
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    codes: list[CodeCounterOut]


def _out(ctx: CapabilityContext, project: projects.Project) -> ProjectOut:
    return ProjectOut(
        id=project.id, name=project.name, description=project.description,
        lifecycle_status=project.lifecycle_status.value, settings=project.settings, version=project.version,
        created_by=project.created_by, created_at=project.created_at, updated_by=project.updated_by,
        updated_at=project.updated_at,
        codes=[CodeCounterOut(artifact_type=c.artifact_type.value, prefix=c.prefix, next_value=c.next_value)
               for c in projects.code_counters(ctx.connection, project.id)])


def _versioned(ctx: CapabilityContext, before: projects.Project | None, after: projects.Project,
               summary: str) -> None:
    if before is None or after.version != before.version:
        ctx.record_version(PROJECT, after.id, after.version, after.snapshot(), summary)
    else:
        ctx.touch(PROJECT, after.id, after.version)


# --------------------------------------------------------------------------- reads

class ListInput(_Input):
    include_archived: bool = Field(True, description='Incluir los proyectos archivados')
    include_contents: bool = Field(False, description='Agregar a cada proyecto cuánto tiene de cada tipo')


class ContentCountOut(BaseModel):
    kind: str
    label: str
    count: int


class ListedProjectOut(ProjectOut):
    contents: list[ContentCountOut] = Field(default_factory=list, description='Solo con include_contents')


class ListOutput(BaseModel):
    projects: list[ListedProjectOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = projects.list_projects(ctx.connection)
    if not data.include_archived:
        found = [p for p in found if p.is_active]
    listed = []
    for project in found:
        contents = [ContentCountOut(kind=k.kind, label=k.label, count=k.count)
                    for k in _contents_out(ctx.connection, project.id).kinds] if data.include_contents else []
        listed.append(ListedProjectOut(**_out(ctx, project).model_dump(), contents=contents))
    return ListOutput(projects=listed)


def _get(ctx: CapabilityContext, data: _Input) -> ProjectOut:
    project = projects.get_project(ctx.connection, ctx.project_id)
    if project is None:
        raise NotFound('Proyecto inexistente', project_id=ctx.project_id)
    ctx.touch(PROJECT, project.id, project.version)
    return _out(ctx, project)


# --------------------------------------------------------------------------- writes

class CreateInput(_Input):
    name: str = Field(..., max_length=255)
    description: str = ''
    settings: dict = Field(default_factory=dict, description='Preferencias del proyecto (esquemas por defecto…)')
    id: str | None = Field(None, max_length=36, description='Solo al importar: conserva el id de origen')


def _create(ctx: CapabilityContext, data: CreateInput) -> ProjectOut:
    history = traceability.artifact_history(ctx.connection, PROJECT, data.id) if data.id else []
    project = projects.create_project(ctx.connection, name=data.name, description=data.description,
                                      settings=data.settings, by=ctx.actor.id, at=utc_now(), project_id=data.id,
                                      version=history[-1].version + 1 if history else 1)
    _versioned(ctx, None, project, 'Proyecto creado')
    ctx.emit('project.created', PROJECT, project.id, {'name': project.name})
    return _out(ctx, project)


class UpdateInput(_Input):
    name: str | None = Field(None, max_length=255)
    description: str | None = None
    settings: dict | None = Field(None, description='Se combina clave por clave; una clave en null se quita')


def _update(ctx: CapabilityContext, data: UpdateInput) -> ProjectOut:
    before = projects.get_project(ctx.connection, ctx.project_id)
    after = projects.update_project(ctx.connection, ctx.project_id, by=ctx.actor.id, at=utc_now(),
                                    name=data.name, description=data.description, settings=data.settings)
    _versioned(ctx, before, after, 'Proyecto actualizado')
    return _out(ctx, after)


def _archive(ctx: CapabilityContext, data: _Input) -> ProjectOut:
    before = projects.get_project(ctx.connection, ctx.project_id)
    after = projects.archive_project(ctx.connection, ctx.project_id, by=ctx.actor.id, at=utc_now())
    _forget_if_active(ctx, after.id)   # an archived project cannot stay the one people work on
    _versioned(ctx, before, after, 'Proyecto archivado')
    ctx.emit('project.archived', PROJECT, after.id)
    return _out(ctx, after)


def _restore(ctx: CapabilityContext, data: _Input) -> ProjectOut:
    before = projects.get_project(ctx.connection, ctx.project_id)
    after = projects.restore_project(ctx.connection, ctx.project_id, by=ctx.actor.id, at=utc_now())
    _versioned(ctx, before, after, 'Proyecto restaurado')
    return _out(ctx, after)


class DeleteOutput(BaseModel):
    id: str
    name: str


class DeleteInput(_Input):
    cascade: bool = Field(False, description='Borrar también todo su contenido (ver projects.contents). Sin esto, '
                                             'el borrado se niega mientras el proyecto tenga contenido')


def _delete(ctx: CapabilityContext, data: DeleteInput) -> DeleteOutput:
    contents = _contents(ctx.connection, ctx.project_id)
    if any(contents.values()) and not data.cascade:
        detail = ', '.join(f'{len(found)} {label}' for (kind, label), found in zip(CONTENT_KINDS, contents.values())
                           if found)
        raise PreconditionFailed(f'No se puede eliminar: tiene {detail}. Bórralos o muévelos a otro proyecto primero.')
    owned = requirements.list_requirements(ctx.connection, ctx.project_id)
    specifications = test_design.list_specifications(ctx.connection, ctx.project_id)
    found_defects = defects.find(ctx.connection, ctx.project_id)
    evidence = [e.storage_path for found in execution.list_executions(ctx.connection, ctx.project_id)
                for e in found.evidence if e.storage_path]
    for defect in found_defects:
        traceability.remove_links_of(ctx.connection, ArtifactType.DEFECT.value, defect.id)
    defects.delete_for_project(ctx.connection, ctx.project_id)
    governance.delete_policies_for_project(ctx.connection, ctx.project_id)   # where its defects went, and its narrowing
    execution.delete_for_project(ctx.connection, ctx.project_id)   # its history goes with it, never blocks
    execution.delete_schedules_for_project(ctx.connection, ctx.project_id)
    for environment in execution.list_environments(ctx.connection, ctx.project_id):
        forget_on_this_machine(ctx, environment.id)
    execution.delete_environments_for_project(ctx.connection, ctx.project_id)   # its configuration (CR-7)
    test_items.delete_for_project(ctx.connection, ctx.project_id)   # its modules and components (CR-5/CR-6)
    projects.delete_features_for_project(ctx.connection, ctx.project_id)
    projects.delete_sequences_for_project(ctx.connection, ctx.project_id)
    execution.delete_datasets_for_project(ctx.connection, ctx.project_id)
    exploration.delete_taps_for_project(ctx.connection, ctx.project_id)
    exploration.delete_interfaces_for_project(ctx.connection, ctx.project_id)
    exploration.delete_conversations_for_project(ctx.connection, ctx.project_id)
    exploration.delete_for_project(ctx.connection, ctx.project_id)   # the project's history goes too
    test_design.delete_suites_for_project(ctx.connection, ctx.project_id)
    for workflow in materialization.delete_workflows_for_project(ctx.connection, ctx.project_id):
        traceability.remove_links_of(ctx.connection, ArtifactType.TEST_WORKFLOW.value, workflow.id)
    for implementation in materialization.delete_for_project(ctx.connection, ctx.project_id):
        traceability.remove_links_of(ctx.connection, ArtifactType.TEST_IMPLEMENTATION.value, implementation.id)
    for specification in specifications:
        test_design.delete_specification(ctx.connection, specification.id)
        traceability.remove_links_of(ctx.connection, ArtifactType.TEST_SPECIFICATION.value, specification.id)
    remaining = {r.id: r for r in owned}
    while remaining:   # leaves first, so no parent is deleted before its children
        parents = {r.parent_id for r in remaining.values()}
        for requirement_id in [i for i in remaining if i not in parents]:
            requirements.delete_requirement(ctx.connection, requirement_id)
            traceability.remove_links_of(ctx.connection, ArtifactType.REQUIREMENT.value, requirement_id)
            del remaining[requirement_id]
    representation.delete_for_project(ctx.connection, ctx.project_id)
    project = projects.delete_project(ctx.connection, ctx.project_id)
    _forget_if_active(ctx, project.id)
    ctx.touch(PROJECT, project.id, project.version)
    ctx.emit('project.deleted', PROJECT, project.id, {'name': project.name})
    if evidence:   # the files go once the rows are gone (whoever keeps the evidence folder subscribes)
        ctx.emit(EVIDENCE_DISCARDED, PROJECT, project.id, {'storage_paths': evidence})
    return DeleteOutput(id=project.id, name=project.name)


# --------------------------------------------------------------------------- what a project holds

EVIDENCE_DISCARDED = 'execution.evidence_discarded'
RECENT = 5
CONTENT_KINDS = (
    ('modules', 'módulo(s)'), ('components', 'componente(s)'), ('environments', 'ambiente(s)'),
    ('cases', 'caso(s)'), ('features', 'funcionalidad(es)'), ('workflows', 'flujo(s)'), ('suites', 'suite(s)'),
    ('schedules', 'programación(es)'), ('taps', 'tap(s) de observación'), ('datasets', 'conjunto(s) de datos'),
    ('integrations', 'integración(es)'), ('requirements', 'historia(s) de usuario'),
    ('specifications', 'caso(s) de prueba'), ('defects', 'defecto(s)'))


class ContentItemOut(BaseModel):
    id: str
    name: str
    detail: str = ''


class ContentKindOut(BaseModel):
    kind: str
    label: str
    count: int
    recent: list[ContentItemOut] = Field(description=f'Los {RECENT} más recientes')


class ContentsOutput(BaseModel):
    kinds: list[ContentKindOut] = Field(description='Todos los tipos, en orden fijo, también los que están en cero')
    empty: bool


def _schedule_detail(schedule, workflows: dict) -> tuple[str, str]:
    frequency = schedule.frequency.value
    if frequency == 'interval':
        when = f'Cada {schedule.interval_minutes} min'
    elif frequency == 'once':
        when = f'Una vez: {schedule.run_at} ({schedule.timezone})'
    else:
        when = f'{execution.FREQUENCY_LABELS.get(frequency, frequency)} {schedule.time} ({schedule.timezone})'
    return workflows.get(schedule.workflow_id, 'Flujo eliminado'), when


def _case_detail(implementation) -> str:
    if implementation.kind is materialization.StepKind.UI:
        return 'UI'
    technical = next((s.technical for s in implementation.steps if s.technical), {})
    return technical.get('method') or 'API'


def _contents(connection, project_id: str) -> dict[str, list[ContentItemOut]]:
    """Everything the project owns, kind by kind, newest first. Its execution history and audit are not content:
    they never block a delete and go with the project."""
    item = ContentItemOut
    workflows = materialization.list_workflows(connection, project_id)
    titles = {w.id: w.title for w in workflows}
    kind = test_items.TestItemKind
    found = {
        'modules': [item(id=m.id, name=m.name, detail=m.description)
                    for m in test_items.list_items(connection, project_id, kind.SYSTEM)],
        'components': [item(id=c.id, name=c.name,
                            detail=f'{len(c.definition["operations"])} operaciones' if c.definition.get('operations')
                            else f'{test_items.component_kind_label(c.definition)} manual')
                       for c in test_items.list_items(connection, project_id, kind.COMPONENT)],
        'environments': [item(id=e.id, name=e.name, detail=e.base_url)
                         for e in execution.list_environments(connection, project_id)],
        'cases': [item(id=i.id, name=i.title, detail=_case_detail(i))
                  for i in materialization.list_implementations(connection, project_id) if not materialization.is_own(i)],
        'features': [item(id=f.id, name=f.name, detail=f.external_ref)
                     for f in projects.list_features(connection, project_id)],
        'workflows': [item(id=w.id, name=w.title, detail=f'{len(w.steps)} paso(s)') for w in workflows],
        'suites': [item(id=s.id, name=s.title) for s in test_design.list_suites(connection, project_id)],
        'schedules': [item(id=s.id, name=name, detail=when) for s in execution.list_schedules(connection, project_id)
                      for name, when in [_schedule_detail(s, titles)]],
        'taps': [item(id=t.id, name=t.name) for t in exploration.list_taps(connection, project_id)],
        'datasets': [item(id=d.id, name=d.name) for d in execution.list_datasets(connection, project_id)],
        'integrations': [item(id=p.id, name=c.name, detail=p.target) for c, p in governance.connections(connection, project_id)],
        'requirements': [item(id=r.id, name=r.title) for r in requirements.list_requirements(connection, project_id)],
        'specifications': [item(id=s.id, name=s.title)
                           for s in test_design.list_specifications(connection, project_id)],
        'defects': [item(id=d.id, name=d.title) for d in defects.find(connection, project_id)],
    }
    return {name: found[name] for name, _ in CONTENT_KINDS}


def _contents_out(connection, project_id: str) -> ContentsOutput:
    found = _contents(connection, project_id)
    kinds = [ContentKindOut(kind=name, label=label, count=len(found[name]), recent=found[name][:RECENT])
             for name, label in CONTENT_KINDS]
    return ContentsOutput(kinds=kinds, empty=not any(k.count for k in kinds))


def _contents_capability(ctx: CapabilityContext, data: _Input) -> ContentsOutput:
    if projects.get_project(ctx.connection, ctx.project_id) is None:
        raise NotFound('Proyecto inexistente', project_id=ctx.project_id)
    return _contents_out(ctx.connection, ctx.project_id)


# --------------------------------------------------------------------------- the active project
# The project a person works on. While the installation has a single shared choice it is a setting; it only
# ever points to an existing project that is not archived.

ACTIVE_SETTING = 'active_project_id'


class ActiveOutput(BaseModel):
    project_id: str | None


class ActiveInput(_Input):
    project_id: str | None = Field(None, max_length=36, description='Ninguno: no queda proyecto activo')


def _stored_active(connection) -> str | None:
    setting = governance.get_setting(connection, ACTIVE_SETTING)
    return (setting.attributes.get('value') if setting else None) or None


def _active(ctx: CapabilityContext, data: _Input) -> ActiveOutput:
    project_id = _stored_active(ctx.connection)
    project = projects.get_project(ctx.connection, project_id) if project_id else None
    return ActiveOutput(project_id=project.id if project and project.is_active else None)


def _store_active(ctx: CapabilityContext, project_id: str | None) -> None:
    at, attributes = utc_now(), {'value': project_id}
    if governance.get_setting(ctx.connection, ACTIVE_SETTING) is None:
        governance.create_setting(ctx.connection, id=ACTIVE_SETTING, attributes=attributes, by=ctx.actor.id, at=at)
    else:
        governance.update_setting(ctx.connection, ACTIVE_SETTING, attributes=attributes, by=ctx.actor.id, at=at)


def _activate(ctx: CapabilityContext, data: ActiveInput) -> ActiveOutput:
    if data.project_id is not None:
        project = projects.get_project(ctx.connection, data.project_id)
        if project is None:
            raise NotFound('Proyecto inexistente', project_id=data.project_id)
        if not project.is_active:
            raise PreconditionFailed('Este proyecto está deshabilitado; habilítalo primero para seleccionarlo.')
        ctx.touch(PROJECT, project.id, project.version)
    _store_active(ctx, data.project_id)
    return ActiveOutput(project_id=data.project_id)


def _forget_if_active(ctx: CapabilityContext, project_id: str) -> None:
    if _stored_active(ctx.connection) == project_id:
        _store_active(ctx, None)


class CodesConfigureInput(_Input):
    artifact_type: CodedType
    prefix: str = Field(..., max_length=10)
    reserve: int = Field(0, ge=0, le=100_000, description='Códigos a entregar ya, para numerar lo existente')


class CodesNextInput(_Input):
    artifact_type: CodedType
    count: int = Field(1, ge=1, le=100_000)


class CodesOutput(BaseModel):
    artifact_type: str
    prefix: str | None
    codes: list[str]


def _configure_codes(ctx: CapabilityContext, data: CodesConfigureInput) -> CodesOutput:
    counter, codes = projects.configure_codes(ctx.connection, ctx.project_id, data.artifact_type, data.prefix,
                                              reserve=data.reserve)
    ctx.touch(PROJECT, ctx.project_id)
    return CodesOutput(artifact_type=counter.artifact_type.value, prefix=counter.prefix, codes=codes)


def _next_codes(ctx: CapabilityContext, data: CodesNextInput) -> CodesOutput:
    codes = projects.next_codes(ctx.connection, ctx.project_id, data.artifact_type, data.count)
    ctx.touch(PROJECT, ctx.project_id)
    prefix = codes[0].rsplit('-', 1)[0] if codes else None
    return CodesOutput(artifact_type=data.artifact_type.value, prefix=prefix, codes=codes)


CAPABILITIES = [
    Capability('projects.list', 'Lista los proyectos, del más reciente al más antiguo.', EffectClass.READ,
               ListInput, ListOutput, _list),
    Capability('projects.get', 'Devuelve un proyecto con sus prefijos de código.', EffectClass.READ,
               _Input, ProjectOut, _get, requires_project=True),
    Capability('projects.create', 'Crea un proyecto (nombre único, sin distinguir mayúsculas).', EffectClass.WRITE,
               CreateInput, ProjectOut, _create, events=('project.created',)),
    Capability('projects.update', 'Cambia nombre, descripción o preferencias de un proyecto.', EffectClass.WRITE,
               UpdateInput, ProjectOut, _update, requires_project=True),
    Capability('projects.archive', 'Archiva un proyecto: deja de poder seleccionarse, sin perder nada.',
               EffectClass.DESTRUCTIVE, _Input, ProjectOut, _archive, events=('project.archived',),
               requires_project=True),
    Capability('projects.restore', 'Devuelve un proyecto archivado al estado activo.', EffectClass.WRITE,
               _Input, ProjectOut, _restore, requires_project=True),
    Capability('projects.contents', 'Lo que tiene un proyecto, tipo por tipo: cuántos y los más recientes.',
               EffectClass.READ, _Input, ContentsOutput, _contents_capability, requires_project=True),
    Capability('projects.active.get', 'El proyecto en el que se trabaja (ninguno si no hay o quedó archivado).',
               EffectClass.READ, _Input, ActiveOutput, _active),
    Capability('projects.active.set', 'Elige el proyecto en el que se trabaja (o ninguno).', EffectClass.WRITE,
               ActiveInput, ActiveOutput, _activate),
    Capability('projects.delete', 'Elimina un proyecto vacío; con cascade, también todo su contenido y su historial. '
               'Irreversible.',
               EffectClass.DESTRUCTIVE, DeleteInput, DeleteOutput, _delete, events=('project.deleted', EVIDENCE_DISCARDED),
               requires_project=True),
    Capability('projects.codes.configure', 'Fija el prefijo de código de un tipo de artefacto mientras no se '
               'haya usado; puede entregar de una vez los códigos para numerar lo existente.', EffectClass.WRITE,
               CodesConfigureInput, CodesOutput, _configure_codes, requires_project=True),
    Capability('projects.codes.next', 'Entrega los siguientes códigos de un tipo (vacío si el proyecto no tiene '
               'prefijo para ese tipo).', EffectClass.WRITE, CodesNextInput, CodesOutput, _next_codes,
               requires_project=True),
]
