"""Import / export between installations, and what is done with a whole installation (CR-23): its diagnostics and
starting it from zero."""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import io
import json
import zipfile
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.platform.observability.installation import versions
from feid_quality.platform.persistence.maintenance import row_counts, wipe
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue

from ..context import CapabilityContext
from ..descriptor import Capability
from .environments import forget_on_this_machine
from .portable_contents import BY_ID, KINDS, in_order, of_installation, of_project, selection
from .portable_import import KEPT, MERGE, NEW, REPLACED, SKIPPED, PackageImport

MAX_PACKAGE_BYTES = 50_000_000
IMPORTED, RESET = 'workspace.imported', 'workspace.reset'
WORKSPACE = 'WORKSPACE'
class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FileOutput(BaseModel):
    filename: str
    media_type: str = 'application/zip'
    content_base64: str


def _file(stem: str, content: bytes) -> FileOutput:
    return FileOutput(filename=f'{stem}-{utc_now().astimezone():%Y%m%d-%H%M%S}.zip',
                      content_base64=base64.b64encode(content).decode('ascii'))


# --------------------------------------------------------------------------- export

class ExportInput(_Input):
    scope: Literal['workspace', 'project', 'selection'] = Field(
        'project', description='Todo; el proyecto; o solo unos flujos y casos con lo que necesitan')
    workflow_ids: list[str] = Field([], description='Con «selection»')
    implementation_ids: list[str] = Field([], description='Con «selection»')
    history: bool = Field(False, description='Con las ejecuciones, sin lo que se envió ni lo que se recibió')


def export(ctx: CapabilityContext, data: ExportInput) -> FileOutput:
    if data.scope == 'workspace':
        found = of_installation(ctx.connection, history=data.history)
    else:
        if ctx.project_id is None or projects.get_project(ctx.connection, ctx.project_id) is None:
            raise InvalidValue('Elige el proyecto que se exporta')
        if data.scope == 'project':
            found = of_project(ctx.connection, ctx.project_id, history=data.history)
        else:
            if not data.workflow_ids and not data.implementation_ids:
                raise InvalidValue('Elige al menos un flujo o un caso')
            found = selection(ctx.connection, ctx.project_id, [*data.workflow_ids, *data.implementation_ids])
            missing = {*data.workflow_ids, *data.implementation_ids} - {*found['workflows'], *found['implementations']}
            if missing:
                raise InvalidValue('Un flujo o caso elegido ya no existe en el proyecto')
    content = governance.package.write({'scope': data.scope, 'created_at': utc_now().isoformat()}, in_order(found))
    return _file({'workspace': 'workspace', 'project': 'proyecto', 'selection': 'seleccion'}[data.scope], content)


# --------------------------------------------------------------------------- import

class ImportInput(_Input):
    content_base64: str = Field(..., max_length=MAX_PACKAGE_BYTES * 4 // 3 + 4, repr=False, description='El paquete (.zip)')
    strategy: Literal['merge', 'replace', 'copy'] = Field(MERGE, description=(
        'merge: agrega lo que no está y deja lo que sí; replace: además cambia lo que está por lo del paquete; '
        'copy: todo con identificadores nuevos'))


class KindOut(BaseModel):
    kind: str
    label: str
    total: int
    new: int
    replaced: int = Field(description='Ya estaban y quedan como en el paquete')
    kept: int = Field(description='Ya estaban y quedan como están')
    skipped: int = Field(description='No se pueden traer; las advertencias dicen por qué')


class ImportOutput(BaseModel):
    scope: str
    created_at: dt.datetime | None = Field(description='Cuándo se exportó')
    projects: list[str]
    kinds: list[KindOut] = Field(description='Solo los que trae')
    warnings: list[str]


def _read(data: ImportInput) -> tuple[dict, dict[str, list[dict]]]:
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise InvalidValue('El contenido del paquete no es base64')
    return governance.package.read(content, BY_ID)


def _imported(ctx: CapabilityContext, data: ImportInput) -> tuple[PackageImport, ImportOutput]:
    manifest, records = _read(data)
    done = PackageImport(ctx, manifest, records, data.strategy).run()
    try:
        created_at = dt.datetime.fromisoformat(str(manifest.get('created_at')))
    except ValueError:
        created_at = None
    kinds = [KindOut(kind=k.id, label=k.label, total=sum(c.values()), new=c[NEW], replaced=c[REPLACED], kept=c[KEPT],
                     skipped=c[SKIPPED]) for k in KINDS if (c := done.counts[k.id])]
    return done, ImportOutput(scope=str(manifest.get('scope') or ''), created_at=created_at,
                              projects=[p.name for p in done.projects.values()], kinds=kinds, warnings=done.warnings)


def preview(ctx: CapabilityContext, data: ImportInput) -> ImportOutput:
    return _imported(ctx, data)[1]      # a READ is rolled back: it says exactly what importing would do


def bring_in(ctx: CapabilityContext, data: ImportInput) -> ImportOutput:
    done, output = _imported(ctx, data)
    for kind, artifact_id, version, snapshot in done.versions:
        ctx.record_version(kind, artifact_id, version, snapshot, 'Importado')
    for project in done.projects.values():
        ctx.touch('PROJECT', project.id, project.version)
        ctx.emit(IMPORTED, 'PROJECT', project.id, {'strategy': data.strategy})
    return output


# --------------------------------------------------------------------------- the installation

def _diagnostics(ctx: CapabilityContext, data: _Input) -> FileOutput:
    """What helps to see a problem, without secrets: versions, how much there is, its environments and its log."""
    info = {'created_at': utc_now().isoformat(), **versions(), 'data_folder': str(execution.data_folder()),
            'counts': row_counts(ctx.connection)}
    environments = [{'id': e.id, 'name': e.name, 'base_url': e.base_url, 'auth_type': e.auth.get('type')}
                    for e in execution.list_environments(ctx.connection)]
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('info.json', json.dumps(info, indent=2, ensure_ascii=False))
        archive.writestr('environments.json', json.dumps(environments, indent=2, ensure_ascii=False))
        for name, lines in execution.recent_log(2000).items():
            archive.writestr(f'logs/{name}', '\n'.join(json.dumps(line, ensure_ascii=False) for line in lines))
    return _file('diagnostico', out.getvalue())


class ResetInput(_Input):
    confirmation: Literal['REINICIAR'] = Field(description='Que se sabe lo que se hace')
    keep_evidence: bool = Field(False, description='Deja los archivos de evidencia (capturas, trazas y videos)')


class ResetOutput(BaseModel):
    removed: int = Field(description='Cuántos registros se borraron')


def _reset(ctx: CapabilityContext, data: ResetInput) -> ResetOutput:
    for environment in execution.list_environments(ctx.connection):
        forget_on_this_machine(ctx, environment.id)
    removed = wipe(ctx.connection)
    representation.ensure_builtin_schemas(ctx.connection)
    representation.ensure_builtin_documents(ctx.connection)
    ctx.emit(RESET, WORKSPACE, WORKSPACE, {'keep_evidence': data.keep_evidence})
    return ResetOutput(removed=removed)


CAPABILITIES = [
    Capability('portable.export', 'Un paquete (.zip) para llevar a otra instalación: todo, el proyecto, o unos flujos y '
               'casos con lo que necesitan. Nunca lleva secretos ni lo que se recibió al ejecutar.', EffectClass.READ,
               ExportInput, FileOutput, export),
    Capability('portable.preview', 'Lo que haría importar un paquete, sin cambiar nada.', EffectClass.READ, ImportInput,
               ImportOutput, preview),
    Capability('portable.import', 'Importa un paquete: todo o nada.', EffectClass.WRITE, ImportInput, ImportOutput, bring_in,
               events=(IMPORTED,)),
    Capability('workspace.diagnostics', 'Un .zip con versiones, cuánto hay, los ambientes y el registro reciente, sin '
               'secretos, para reportar un problema.', EffectClass.READ, _Input, FileOutput, _diagnostics),
    Capability(RESET, 'Borra todo lo de la base que usa la instalación (proyectos, historial, usuarios y configuración) y '
               'empieza de cero; si es la base compartida del equipo, para todos. Irreversible. Los secretos guardados en '
               'el sistema no se tocan.', EffectClass.DESTRUCTIVE, ResetInput,
               ResetOutput, _reset, events=(RESET,)),
]
