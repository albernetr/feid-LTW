"""Exporting to another API client (WB-11): a collection of the bench, or the API tests of a project, as a Postman
collection (with its environments) or a Bruno folder. What runs in the other client is the same request, its
environment as a {{baseUrl}} and its rules as tests; no credential value leaves."""
from __future__ import annotations

import base64

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.test_items import api as test_items
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue

from ..context import CapabilityContext
from ..descriptor import Capability
from .requests import environment_record


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FileOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str
    requests: int
    warnings: list[str] = Field(description='Lo que no se exportó o cambió (reglas sin equivalente, archivos…)')


_FORMAT = Field(..., pattern='^(postman|bruno)$', description='postman: la colección v2.1 (.zip con sus ambientes, '
                                                               'si los usa) · bruno: la carpeta en .zip')


def _file(exporting: exploration.Exporting, fmt: str) -> FileOutput:
    if not exporting.collection.requests:
        raise InvalidValue('No hay peticiones API que exportar')
    filename, media_type, content = exporting.write(fmt)
    return FileOutput(filename=filename, media_type=media_type, content_base64=base64.b64encode(content).decode('ascii'),
                      requests=len(exporting.collection.requests), warnings=list(exporting.collection.warnings))


class CollectionInput(_Input):
    collection_id: str = Field(..., max_length=36)
    format: str = _FORMAT


def _collection(ctx: CapabilityContext, data: CollectionInput) -> FileOutput:
    found = exploration.get_collection(ctx.connection, data.collection_id, ctx.actor.id, ctx.project_id)
    items = next((items for c, items in exploration.collections(ctx.connection, actor_id=ctx.actor.id,
                                                                project_id=ctx.project_id, include_loose=True)
                  if c.id == found.id), [])
    exporting = exploration.Exporting(found.title, (found.attributes or {}).get('variables'), found.description,
                                      (found.attributes or {}).get('folder_docs'))
    skipped = 0
    for item in sorted(items, key=lambda i: (i.folder, i.position)):
        if item.kind.value != 'HTTP':
            skipped += 1
            continue
        exporting.add_draft(item.title, item.folder, item.request,
                            environment_record(ctx.connection, item.request.get('env_id') or None), docs=item.note)
    if skipped:
        exporting.collection.warn(f'{skipped} elemento(s) de UI o conversación no se exportan: el otro cliente solo '
                                  'tiene peticiones')
    return _file(exporting, data.format)


class TestsInput(_Input):
    __test__ = False
    format: str = _FORMAT
    implementation_ids: list[str] = Field([], description='Las pruebas a exportar; vacío: todas las pruebas API del '
                                                         'proyecto')
    title: str = Field('', max_length=255, description='El nombre de la colección; vacío: el del proyecto')


def _tests(ctx: CapabilityContext, data: TestsInput) -> FileOutput:
    wanted = set(data.implementation_ids)
    components = {c.id: c.name for c in test_items.list_items(ctx.connection, ctx.project_id,
                                                              test_items.TestItemKind.COMPONENT)}
    project = projects.get_project(ctx.connection, ctx.project_id)
    exporting = exploration.Exporting((data.title or '').strip() or f'{project.name if project else "Proyecto"} · pruebas')
    found = [i for i in materialization.list_implementations(ctx.connection, ctx.project_id)
             if (not wanted or i.id in wanted)]
    skipped = 0
    for implementation in sorted(found, key=lambda i: (components.get(i.attributes.get('module_id'), ''), i.title)):
        steps = implementation.steps
        if len(steps) != 1 or steps[0].kind is not materialization.StepKind.HTTP or steps[0].technical.get('chat'):
            skipped += 1
            continue
        title = implementation.title
        if not title and implementation.specification_id:
            specification = test_design.get_specification(ctx.connection, implementation.specification_id)
            title = specification.title if specification else ''
        exporting.add_technical(title or 'Sin nombre', components.get(implementation.attributes.get('module_id'), ''),
                                steps[0].technical,
                                environment_record(ctx.connection, implementation.environment_id),
                                docs=implementation.attributes.get('docs') or '')
    if skipped:
        exporting.collection.warn(f'{skipped} prueba(s) de UI, conversación o de varios pasos no se exportan')
    return _file(exporting, data.format)


CAPABILITIES = [
    Capability('exploration.collections.export_client', 'Una colección del banco como colección de Postman (v2.1, con '
               'sus ambientes) o carpeta de Bruno: sus peticiones, carpetas, variables, autenticación y reglas como '
               'tests; ningún valor de credencial.', EffectClass.READ, CollectionInput, FileOutput, _collection),
    Capability('materialization.implementations.export_client', 'Las pruebas API del proyecto (todas o algunas) como '
               'colección de Postman o carpeta de Bruno, una carpeta por componente; ningún valor de credencial.',
               EffectClass.READ, TestsInput, FileOutput, _tests, requires_project=True),
]
