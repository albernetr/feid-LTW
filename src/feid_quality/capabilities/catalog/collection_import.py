"""Importing a collection of another API client (WB-10, Q-024): Postman, Bruno, Insomnia or HAR, into a collection
of the bench — never into tests. Its destinations become environments of the project (the one with that base URL
is reused); no component is ever created. All or nothing; no credential value enters (they are secrets to create)."""
from __future__ import annotations

import base64
import binascii

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue

from ..context import CapabilityContext
from ..descriptor import Capability
from . import environments as _environments
from .exploration import COLLECTION

MAX_FILE = 20 * 1024 * 1024


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FileInput(_Input):
    content_base64: str = Field(..., description='El archivo en base64: .json (Postman, Insomnia v4, HAR) o .zip '
                                                 '(Bruno, o Postman con sus ambientes)')


class DestinationOut(BaseModel):
    key: str
    base_url: str
    name: str
    source: str
    requests: int
    environment_id: str | None
    environment_name: str | None
    action: str = Field(description='reuse: el ambiente que ya tiene esa URL · create: uno nuevo · none: sin ambiente '
                                    '(la petición guarda su dirección completa)')


class PreviewOutput(BaseModel):
    format: str
    title: str
    requests: int
    folders: int
    environments: list[str] = Field(description='Los ambientes que trae el archivo')
    methods: dict
    destinations: list[DestinationOut]
    secrets: dict = Field(description='Los secretos a crear (nombre → dónde está su valor en el original): ningún valor '
                                      'se importa')
    warnings: list[str] = Field(description='Lo que no se tradujo o cambió')
    in_project: bool


def _read(data: FileInput) -> exploration.ImportedCollection:
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidValue('El archivo no viene en base64 válido') from exc
    if len(content) > MAX_FILE:
        raise InvalidValue('El archivo pasa de 20 MB')
    try:
        return exploration.read_import(content, execution.SENSITIVE_HEADERS)
    except exploration.ImportError_ as exc:
        raise InvalidValue(str(exc)) from exc


def _known(ctx: CapabilityContext) -> list[dict]:
    if not ctx.project_id:
        return []
    return [{'id': e.id, 'name': e.name, 'base_url': e.base_url}
            for e in execution.list_environments(ctx.connection, ctx.project_id)]


def _preview(ctx: CapabilityContext, data: FileInput) -> PreviewOutput:
    imported = _read(data)
    found = exploration.import_destinations(imported, _known(ctx), bool(ctx.project_id))
    secrets = exploration.import_plan(imported, found, {}).secrets
    return PreviewOutput(**exploration.import_summary(imported), destinations=[d.as_dict() for d in found],
                         secrets=secrets, in_project=bool(ctx.project_id))


class Choice(_Input):
    key: str = Field(..., max_length=2000, description='El destino (su URL base, o {{variable}} si no tenía valor)')
    action: str = Field(..., pattern='^(reuse|create|none)$')
    environment_id: str | None = Field(None, max_length=36, description='reuse: el ambiente del proyecto al que va')
    base_url: str | None = Field(None, max_length=2000, description='create: la URL base, si se corrige')
    name: str | None = Field(None, max_length=255, description='create: el nombre del ambiente nuevo')


class ImportInput(FileInput):
    title: str | None = Field(None, max_length=255, description='El nombre de la colección; vacío: el del archivo')
    shared: bool = Field(True, description='Compartida con el proyecto (sin proyecto, siempre personal)')
    destinations: list[Choice] = Field([], description='Lo que se hace con cada destino; uno que no venga queda '
                                                       'como se propuso')


class ImportOutput(BaseModel):
    collection_id: str
    title: str
    items: int
    created_environments: list[str]
    reused_environments: list[str]
    secrets: dict
    warnings: list[str]


def _free_title(ctx: CapabilityContext, wanted: str) -> str:
    taken = {c.title.casefold() for c, _ in exploration.collections(ctx.connection, actor_id=ctx.actor.id,
                                                                    project_id=ctx.project_id, include_loose=True)}
    title, n = wanted, 2
    while title.casefold() in taken:
        title, n = f'{wanted} ({n})', n + 1
    return title[:255]


def _free_name(wanted: str, taken: set[str]) -> str:
    name, n = (wanted or 'Importado').strip()[:240], 2
    while name.casefold() in taken:
        name, n = f'{wanted} ({n})', n + 1
    taken.add(name.casefold())
    return name


def _import(ctx: CapabilityContext, data: ImportInput) -> ImportOutput:
    imported = _read(data)
    known = _known(ctx)
    proposed = exploration.import_destinations(imported, known, bool(ctx.project_id))
    choices = {c.key: c for c in data.destinations}
    owned = {e['id']: e for e in known}
    for destination in proposed:
        choice = choices.get(destination.key)
        if choice is None:
            continue
        if not ctx.project_id and choice.action != exploration.NONE:
            raise InvalidValue('Sin proyecto no hay ambientes: las peticiones guardan su dirección completa')
        destination.action = choice.action
        if choice.action == exploration.REUSE:
            if choice.environment_id not in owned:
                raise InvalidValue(f'«{destination.key}»: el ambiente elegido no es del proyecto')
            destination.environment_id = choice.environment_id
        if choice.base_url is not None and choice.base_url.strip():
            destination.base_url = choice.base_url.strip().rstrip('/')
        if choice.name:
            destination.name = choice.name.strip()
        if choice.action == exploration.CREATE and not destination.base_url.startswith(('http://', 'https://')):
            raise InvalidValue(f'«{destination.key}»: escribe la URL base del ambiente nuevo (http:// o https://)')
    at, taken = utc_now(), {e['name'].casefold() for e in known}
    ids, created, reused = {}, [], []
    for destination in proposed:
        if destination.action == exploration.REUSE and destination.environment_id:
            ids[destination.key] = destination.environment_id
            reused.append(owned[destination.environment_id]['name'])
    for key, wanted in exploration.import_plan(imported, proposed, {}).environments.items():
        made = _environments._create(ctx, _environments.CreateInput(
            name=_free_name(wanted['name'], taken), base_url=wanted['base_url'], variables=wanted['variables']))
        ids[key] = made.environment.id
        created.append(made.environment.name)
    plan = exploration.import_plan(imported, proposed, ids)
    for environment_id, variables in plan.merge.items():      # a reused one only gains what it lacks
        current = execution.get_environment(ctx.connection, environment_id)
        missing = {k: v for k, v in variables.items() if k not in current.variables}
        if missing:
            execution.update_environment(ctx.connection, environment_id, by=ctx.actor.id, at=at,
                                         variables={**current.variables, **missing})
    collection = exploration.create_collection(
        ctx.connection, owner_id=ctx.actor.id, project_id=ctx.project_id,
        title=_free_title(ctx, (data.title or imported.title).strip() or 'Colección importada'),
        shared=data.shared and bool(ctx.project_id), at=at,
        description=imported.description or f'Importada de {imported.format}.')
    if plan.variables:
        collection = exploration.update_collection(ctx.connection, collection.id, actor_id=ctx.actor.id,
                                                   project_id=ctx.project_id, at=at, variables=plan.variables)
    for item in plan.items:
        exploration.add_item(ctx.connection, collection_id=collection.id, actor_id=ctx.actor.id,
                             project_id=ctx.project_id, kind='HTTP', title=item['title'][:255] or 'Sin nombre',
                             request=item['request'], note=item['note'] or '', folder=item['folder'][:1000], at=at)
    for path, docs in imported.folder_docs.items():     # the documentation of its folders (WB-18)
        folder = exploration.clean_folder(path)
        if folder not in exploration.folders_of(exploration.get_collection(
                ctx.connection, collection.id, ctx.actor.id, ctx.project_id), []) and not any(
                i['folder'] == folder or i['folder'].startswith(folder + ' / ') for i in plan.items):
            exploration.create_folder(ctx.connection, collection.id, actor_id=ctx.actor.id, project_id=ctx.project_id,
                                      at=at, path=folder)
        exploration.document_folder(ctx.connection, collection.id, actor_id=ctx.actor.id, project_id=ctx.project_id,
                                    at=at, path=folder, docs=docs)
    ctx.touch(COLLECTION, collection.id)
    return ImportOutput(collection_id=collection.id, title=collection.title, items=len(plan.items),
                        created_environments=created, reused_environments=sorted(set(reused)), secrets=plan.secrets,
                        warnings=list(imported.warnings))


CAPABILITIES = [
    Capability('exploration.collections.import_preview', 'Lo que traería importar una colección de Postman, Bruno, '
               'Insomnia o un HAR: peticiones, carpetas, a qué ambientes irían, secretos a crear y lo que no se '
               'traduce. No cambia nada.', EffectClass.READ, FileInput, PreviewOutput, _preview),
    Capability('exploration.collections.import', 'Importa una colección de Postman, Bruno, Insomnia o un HAR como '
               'colección del banco (nunca como pruebas): sus destinos van a ambientes del proyecto (reusa el de la '
               'misma URL base) y ningún valor de credencial entra. Todo o nada.', EffectClass.WRITE, ImportInput,
               ImportOutput, _import),
]
