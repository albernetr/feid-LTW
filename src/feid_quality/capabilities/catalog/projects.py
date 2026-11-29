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


class ListOutput(BaseModel):
    projects: list[ProjectOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = projects.list_projects(ctx.connection)
    if not data.include_archived:
        found = [p for p in found if p.is_active]
    return ListOutput(projects=[_out(ctx, p) for p in found])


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
    include_requirements: bool = Field(False, description='Borrar también sus requisitos, casos de prueba e '
                                                          'implementaciones (borrado en cascada)')


def _delete(ctx: CapabilityContext, data: DeleteInput) -> DeleteOutput:
    owned = requirements.list_requirements(ctx.connection, ctx.project_id)
    specifications = test_design.list_specifications(ctx.connection, ctx.project_id)
    implementations = materialization.list_implementations(ctx.connection, ctx.project_id)
    implementations += materialization.list_workflows(ctx.connection, ctx.project_id)   # a workflow is one too
    found_defects = defects.find(ctx.connection, ctx.project_id)
    if (owned or specifications or implementations or found_defects) and not data.include_requirements:
        raise PreconditionFailed(f'No se puede eliminar: tiene {len(owned)} requisito(s), {len(specifications)} '
                                 f'caso(s) de prueba, {len(implementations)} implementación(es) y '
                                 f'{len(found_defects)} defecto(s). Bórralos o muévelos a otro proyecto primero.')
    for defect in found_defects:
        traceability.remove_links_of(ctx.connection, ArtifactType.DEFECT.value, defect.id)
    defects.delete_for_project(ctx.connection, ctx.project_id)
    governance.delete_policies_for_project(ctx.connection, ctx.project_id)   # where its defects went, and its narrowing
    execution.delete_for_project(ctx.connection, ctx.project_id)   # its history goes with it, never blocks
    execution.delete_schedules_for_project(ctx.connection, ctx.project_id)
    execution.delete_environments_for_project(ctx.connection, ctx.project_id)   # its configuration (CR-7)
    test_items.delete_for_project(ctx.connection, ctx.project_id)   # its modules and components (CR-5/CR-6)
    projects.delete_features_for_project(ctx.connection, ctx.project_id)   # records moved from the v1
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
    project = projects.delete_project(ctx.connection, ctx.project_id)
    ctx.touch(PROJECT, project.id, project.version)
    ctx.emit('project.deleted', PROJECT, project.id, {'name': project.name})
    return DeleteOutput(id=project.id, name=project.name)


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
    Capability('projects.delete', 'Elimina un proyecto y sus contadores de código (y sus requisitos, si se pide). Irreversible.',
               EffectClass.DESTRUCTIVE, DeleteInput, DeleteOutput, _delete, events=('project.deleted',),
               requires_project=True),
    Capability('projects.codes.configure', 'Fija el prefijo de código de un tipo de artefacto mientras no se '
               'haya usado; puede entregar de una vez los códigos para numerar lo existente.', EffectClass.WRITE,
               CodesConfigureInput, CodesOutput, _configure_codes, requires_project=True),
    Capability('projects.codes.next', 'Entrega los siguientes códigos de un tipo (vacío si el proyecto no tiene '
               'prefijo para ese tipo).', EffectClass.WRITE, CodesNextInput, CodesOutput, _next_codes,
               requires_project=True),
]
