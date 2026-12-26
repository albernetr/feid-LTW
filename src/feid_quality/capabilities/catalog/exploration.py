"""Exploration capabilities (E6.2b-2a, E6.2b-2f): the workbench history and the collections. Every record belongs to the acting person's own
session, in the given project or in the loose one (no project); nobody else sees it (scope USER)."""
from __future__ import annotations

import base64
import datetime as dt
import json
import re

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.representation import api as representation
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

RECORD = ArtifactType.EXPLORATION_RECORD.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RecordOut(BaseModel):
    id: str
    session_id: str
    project_id: str | None
    kind: str = Field(description='HTTP, UI o CONVERSATION: de qué sesión es')
    position: int
    occurred_at: dt.datetime
    request: dict
    response: dict
    summary: dict
    starred: bool
    note: str


def _out(item: exploration.ExplorationRecord, session: exploration.ExplorationSession) -> RecordOut:
    return RecordOut(id=item.id, session_id=item.session_id, project_id=session.project_id, kind=session.kind.value,
                     position=item.position,
                     occurred_at=item.occurred_at, request=item.request, response=item.response,
                     summary=item.summary, starred=item.starred, note=item.note)


class AddInput(_Input):
    id: str | None = Field(None, max_length=36)
    kind: str = Field('HTTP', description='HTTP, UI o CONVERSATION')
    request: dict = Field(..., description='Lo enviado, tal como se escribió ({{secret:...}} sigue siendo referencia)')
    response: dict = {}
    summary: dict = Field({}, description='key, name, status, http_status, duration_ms, error')


class RecordOutput(BaseModel):
    record: RecordOut


def _add(ctx: CapabilityContext, data: AddInput) -> RecordOutput:
    item = exploration.record(ctx.connection, owner_id=ctx.actor.id, project_id=ctx.project_id, kind=data.kind,
                              request=data.request, response=data.response, summary=data.summary, at=utc_now(),
                              id=data.id)
    ctx.touch(RECORD, item.id)
    return RecordOutput(record=_out(item, exploration.get_session(ctx.connection, item.session_id)))


class ListInput(_Input):
    query: str = Field('', max_length=255, description='Busca en la petición (método y URL) y en el nombre')
    limit: int = Field(200, ge=1, le=1000)
    include_loose: bool = Field(True, description='También lo probado sin proyecto')
    kind: exploration.SessionKind | None = Field(None, description='Solo de un tipo de sesión; vacío, todos')


class ListOutput(BaseModel):
    records: list[RecordOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = exploration.history(ctx.connection, owner_id=ctx.actor.id, project_id=ctx.project_id,
                                include_loose=data.include_loose, query=data.query, limit=data.limit, kind=data.kind)
    return ListOutput(records=[_out(item, session) for item, session in found])


class StarInput(_Input):
    record_id: str = Field(..., max_length=36)
    starred: bool


def _star(ctx: CapabilityContext, data: StarInput) -> RecordOutput:
    item = exploration.set_star(ctx.connection, data.record_id, owner_id=ctx.actor.id, starred=data.starred)
    ctx.touch(RECORD, item.id)
    return RecordOutput(record=_out(item, exploration.get_session(ctx.connection, item.session_id)))


class RecordRef(_Input):
    record_id: str = Field(..., max_length=36)


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: RecordRef) -> DeleteOutput:
    item = exploration.delete_record(ctx.connection, data.record_id, owner_id=ctx.actor.id)
    ctx.touch(RECORD, item.id)
    return DeleteOutput(id=item.id)


class ClearInput(_Input):
    include_loose: bool = True
    kind: exploration.SessionKind | None = None


class ClearOutput(BaseModel):
    removed: int


def _clear(ctx: CapabilityContext, data: ClearInput) -> ClearOutput:
    return ClearOutput(removed=exploration.clear_history(ctx.connection, owner_id=ctx.actor.id,
                                                         project_id=ctx.project_id, include_loose=data.include_loose,
                                                         kind=data.kind))


# --------------------------------------------------------------------------- a collection as a document

ITEM_KIND_LABELS = {'HTTP': 'Petición API', 'UI': 'Prueba UI', 'CONVERSATION': 'Conversación'}
EXPORT_MEDIA = {'html': 'text/html', 'pdf': 'application/pdf', 'md': 'text/markdown',
                'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
BRIEF_INTRO = ('Contexto para otro agente: estas peticiones y pruebas se guardaron a mano desde el banco de trabajo de '
               'Local Test Workspace (no son pruebas del proyecto). Cada una trae lo que se envió y, si se fijó, lo que '
               'respondió.')


class CollectionItemDoc(BaseModel):
    model_config = ConfigDict(extra='allow')
    title: str
    kind: str = 'HTTP'
    request: dict = {}
    response: dict | None = None
    summary: dict | None = None
    note: str = ''
    pinned: bool = False
    converted_to: str | None = None
    folder: str = ''


class CollectionDoc(_Input):
    title: str = Field(..., min_length=1, max_length=500)
    description: str = ''
    shared: bool = False
    items: list[CollectionItemDoc] = []
    folder_docs: dict = Field({}, description='La documentación (Markdown) de sus carpetas: ruta → texto')


class ExportInput(_Input):
    collection: CollectionDoc = Field(description='La colección (o una página: una colección de un elemento) tal '
                                                  'como la ve la persona')
    format: str = Field('html', pattern='^(html|pdf|docx|md)$')


class ExportOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str


class BriefInput(_Input):
    collection: CollectionDoc


class BriefOutput(BaseModel):
    markdown: str


def _pretty(text) -> str:
    try:
        return json.dumps(json.loads(text), indent=2, ensure_ascii=False)
    except (TypeError, ValueError):
        return text or ''


def _enabled(rows) -> dict:
    """{key: value} of the rows a draft keeps for headers or query (the ones switched on)."""
    if isinstance(rows, dict):
        return {str(k): str(v) for k, v in rows.items()}
    return {r['key'].strip(): str(r.get('value', '')) for r in rows or []
            if isinstance(r, dict) and r.get('on', True) and (r.get('key') or '').strip()}


def _rule_label(rule_type) -> str:
    return materialization.ASSERTION_TYPES.get(rule_type, {}).get('label', rule_type)


class _Labels:
    rule_label = staticmethod(_rule_label)


def _request_view(kind: str, request: dict) -> tuple[list, str, str]:
    """What the item runs, readable: (kv rows, code text, code language)."""
    if kind == 'UI':
        actions = {k: v['label'] for k, v in materialization.STEP_ACTIONS.items()}
        steps = []
        for number, step in enumerate(request.get('steps') or [], 1):
            locator = step.get('locator') or {}
            target = locator.get('name') or locator.get('value') or step.get('url') or ''
            value = step.get('value') or step.get('expected') or ''
            steps.append(f'{number}. {actions.get(step.get("action"), step.get("action"))} {target} {value}'.strip())
        return [('Pasos', str(len(steps)))], '\n'.join(steps), ''
    rows = [('Petición', f'{request.get("method", "GET")} {request.get("url", "")}')]
    if kind == 'CONVERSATION' and request.get('turn'):
        rows.append(('Mensaje', str(request['turn'].get('message', ''))))
    headers, query, parts = _enabled(request.get('headers')), _enabled(request.get('query')), []
    if headers:
        parts.append('Headers: ' + json.dumps(headers, indent=2, ensure_ascii=False))
    if query:
        parts.append('Query: ' + json.dumps(query, indent=2, ensure_ascii=False))
    if (request.get('body') or '').strip():
        parts.append(_pretty(request['body']))
    if request.get('assertions'):
        rows.append(('Pruebas', '; '.join(execution.describe_rule(r, _Labels) for r in request['assertions'])))
    return rows, '\n\n'.join(parts), 'json'


def collection_blocks(collection: CollectionDoc) -> list:
    rd = representation.blocks
    blocks = rd.from_markdown(collection.description, level=2) if collection.description else []
    foldered = any(i.folder for i in collection.items)
    current = None
    for item in sorted(collection.items, key=lambda i: i.folder) if foldered else collection.items:
        if foldered and item.folder != current:     # each folder, with its documentation (WB-18)
            current = item.folder
            blocks.append(rd.heading(f'Carpeta: {current}' if current else 'Sin carpeta', 2))
            if collection.folder_docs.get(current):
                blocks += rd.from_markdown(collection.folder_docs[current], level=3)
        blocks.append(rd.heading(item.title, 3 if foldered else 2))
        rows, code, language = _request_view(item.kind, item.request)
        rows.insert(0, ('Tipo', ITEM_KIND_LABELS.get(item.kind, item.kind)))
        if item.converted_to:
            rows.append(('Prueba del proyecto', 'sí, se convirtió en una'))
        blocks.append(rd.kv(rows))
        if code:
            blocks.append(rd.code(code, language))
        if item.note:      # its documentation, in Markdown (WB-18)
            blocks.append(rd.heading('Documentación', 4 if foldered else 3))
            blocks += rd.from_markdown(item.note, level=5 if foldered else 4)
        response, summary = item.response or {}, item.summary or {}
        if item.pinned or response:
            status = summary.get('http_status') or summary.get('status') or '—'
            blocks.append(rd.heading('Respuesta fijada', 3))
            blocks.append(rd.kv([('Resultado', str(status)), ('Duración', f'{summary.get("duration_ms", "—")} ms')]
                                + ([('Error', str(summary['error']))] if summary.get('error') else [])))
            if item.kind == 'UI':
                blocks.append(rd.bullet_list([f'Paso {s.get("index", 0) + 1}: {"pasó" if s.get("passed") else "falló"}'
                                              for s in response.get('steps') or []]))
            elif response.get('body'):
                blocks.append(rd.code(_pretty(response['body'])[:20000], 'json'))
            elif response.get('reply'):
                blocks.append(rd.text(f'Respuesta del bot: {response["reply"]}'))
    return blocks


def _collection_meta(collection: CollectionDoc) -> str:
    return (f'{"Colección compartida" if collection.shared else "Colección"} · {len(collection.items)} elemento(s) · '
            f'generado {dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")}')


def _export(ctx: CapabilityContext, data: ExportInput) -> ExportOutput:
    collection = data.collection
    content = representation.export_document(collection.title, {'body': collection_blocks(collection)}, data.format,
                                             meta=_collection_meta(collection))
    stem = re.sub(r'[^\w-]', '_', collection.title).strip('_') or 'coleccion'
    return ExportOutput(filename=f'{stem}.{data.format}', media_type=EXPORT_MEDIA[data.format],
                        content_base64=base64.b64encode(content).decode('ascii'))


def _brief(ctx: CapabilityContext, data: BriefInput) -> BriefOutput:
    collection = data.collection
    markdown = representation.export_document(collection.title, {'body': collection_blocks(collection)}, 'md',
                                              meta=_collection_meta(collection)).decode('utf-8')
    return BriefOutput(markdown=f'{BRIEF_INTRO}\n\n{markdown}')


CAPABILITIES = [
    Capability('exploration.records.list', 'Lista el historial propio del banco de trabajo (lo más reciente '
               'primero), en el proyecto y lo suelto.', EffectClass.READ, ListInput, ListOutput, _list),
    Capability('exploration.records.add', 'Guarda un envío sin guardar como registro de exploración; conserva los '
               'últimos 300 sin estrella.', EffectClass.WRITE, AddInput, RecordOutput, _add),
    Capability('exploration.records.star', 'Marca o desmarca un registro: los marcados no se descartan.',
               EffectClass.WRITE, StarInput, RecordOutput, _star),
    Capability('exploration.records.delete', 'Elimina un registro del historial propio.', EffectClass.WRITE,
               RecordRef, DeleteOutput, _delete),
    Capability('exploration.records.clear', 'Vacía el historial propio, salvo lo marcado con estrella.',
               EffectClass.WRITE, ClearInput, ClearOutput, _clear),
]


# --------------------------------------------------------------------------- collections (E6.2b-2f)
# The second level of permanence: what someone keeps at hand without it being a test of the project. A personal
# collection is only its owner's (in a project or loose); a shared one belongs to its project.

COLLECTION = ArtifactType.EXPLORATION_COLLECTION.value


class ItemOut(BaseModel):
    id: str
    collection_id: str
    position: int
    kind: str
    title: str
    request: dict
    response: dict = Field(description='La respuesta fijada (vacía si no se fijó ninguna)')
    summary: dict
    note: str
    pinned: bool
    source_record_id: str | None
    converted_to: str | None = Field(description='La prueba del proyecto en que se convirtió, si se convirtió')
    folder: str = Field('', description="Su carpeta dentro de la colección ('Usuarios / Admin')")
    method: str | None = Field(None, description='El método HTTP de lo que ejecuta, también en la lista liviana')
    created_by: str
    created_at: dt.datetime
    updated_at: dt.datetime


class CollectionOut(BaseModel):
    id: str
    title: str
    description: str
    shared: bool
    project_id: str | None
    owner_id: str
    mine: bool
    variables: dict = Field({}, description='Sus variables: valen para todos sus elementos (ambiente < colección < '
                                            'petición)')
    folders: list[str] = Field([], description="Sus carpetas, también las vacías, en orden ('A', 'A / B')")
    folder_docs: dict = Field({}, description='La documentación (Markdown) de sus carpetas: ruta → texto')
    created_at: dt.datetime
    updated_at: dt.datetime
    items: list[ItemOut]


def _item_out(item: exploration.CollectionItem, full: bool = True) -> ItemOut:
    return ItemOut(id=item.id, collection_id=item.collection_id, position=item.position, kind=item.kind.value,
                   title=item.title, request=item.request if full else {}, response=item.response if full else {},
                   summary=item.summary, note=item.note, pinned=item.pinned, source_record_id=item.source_record_id,
                   converted_to=item.converted_to, folder=item.folder, method=item.request.get('method'),
                   created_by=item.created_by,
                   created_at=item.created_at,
                   updated_at=item.updated_at)


def _collection_out(ctx: CapabilityContext, c: exploration.Collection, items=(), full=True) -> CollectionOut:
    return CollectionOut(id=c.id, title=c.title, description=c.description, shared=c.shared, project_id=c.project_id,
                         owner_id=c.owner_id, mine=c.owner_id == ctx.actor.id,
                         variables=dict((c.attributes or {}).get('variables') or {}),
                         folders=exploration.folders_of(c, items),
                         folder_docs=dict((c.attributes or {}).get('folder_docs') or {}), created_at=c.created_at,
                         updated_at=c.updated_at, items=[_item_out(i, full) for i in items])


class CollectionsInput(_Input):
    include_loose: bool = Field(True, description='También las personales sin proyecto')
    full: bool = Field(False, description='Con lo que ejecuta cada elemento y su respuesta fijada (más pesado)')


class CollectionsOutput(BaseModel):
    collections: list[CollectionOut]


def _collections(ctx: CapabilityContext, data: CollectionsInput) -> CollectionsOutput:
    found = exploration.collections(ctx.connection, actor_id=ctx.actor.id, project_id=ctx.project_id,
                                    include_loose=data.include_loose)
    return CollectionsOutput(collections=[_collection_out(ctx, c, items, data.full) for c, items in found])


class CollectionCreateInput(_Input):
    title: str = Field(..., max_length=255)
    shared: bool = Field(False, description='Compartida con el proyecto (si no, solo la ve quien la crea)')
    description: str = ''


class CollectionOutput(BaseModel):
    collection: CollectionOut


def _create_collection(ctx: CapabilityContext, data: CollectionCreateInput) -> CollectionOutput:
    created = exploration.create_collection(ctx.connection, owner_id=ctx.actor.id, project_id=ctx.project_id,
                                            title=data.title, shared=data.shared, description=data.description,
                                            at=utc_now())
    ctx.touch(COLLECTION, created.id)
    return CollectionOutput(collection=_collection_out(ctx, created))


class CollectionRef(_Input):
    collection_id: str = Field(..., max_length=36)


class CollectionUpdateInput(CollectionRef):
    title: str | None = Field(None, max_length=255)
    shared: bool | None = None
    description: str | None = None
    variables: dict | None = Field(None, description='Sus variables (nombre → valor); nunca credenciales: usa '
                                                     '{{secret:NOMBRE}}')


def _update_collection(ctx: CapabilityContext, data: CollectionUpdateInput) -> CollectionOutput:
    updated = exploration.update_collection(ctx.connection, data.collection_id, actor_id=ctx.actor.id,
                                            project_id=ctx.project_id, at=utc_now(), title=data.title,
                                            shared=data.shared, description=data.description,
                                            variables=data.variables)
    ctx.touch(COLLECTION, updated.id)
    return CollectionOutput(collection=_collection_out(ctx, updated))


class CollectionDeleteOutput(BaseModel):
    id: str
    title: str


def _delete_collection(ctx: CapabilityContext, data: CollectionRef) -> CollectionDeleteOutput:
    removed = exploration.delete_collection(ctx.connection, data.collection_id, actor_id=ctx.actor.id,
                                            project_id=ctx.project_id)
    ctx.touch(COLLECTION, removed.id)
    return CollectionDeleteOutput(id=removed.id, title=removed.title)


class ItemAddInput(CollectionRef):
    kind: str = Field('HTTP', description='HTTP, UI o CONVERSATION')
    title: str = Field(..., max_length=255)
    request: dict = Field(..., description='Lo que se vuelve a ejecutar: la pestaña tal como se escribió')
    response: dict = Field({}, description='La respuesta que se fija (vacía: ninguna)')
    summary: dict = {}
    note: str = ''
    source_record_id: str | None = Field(None, max_length=36)
    folder: str = Field('', max_length=1000)


class ItemOutput(BaseModel):
    item: ItemOut


def _add_item(ctx: CapabilityContext, data: ItemAddInput) -> ItemOutput:
    item = exploration.add_item(ctx.connection, collection_id=data.collection_id, actor_id=ctx.actor.id,
                                project_id=ctx.project_id, kind=data.kind, title=data.title, request=data.request,
                                response=data.response, summary=data.summary, note=data.note,
                                source_record_id=data.source_record_id, folder=data.folder, at=utc_now())
    ctx.touch(COLLECTION, item.collection_id)
    return ItemOutput(item=_item_out(item))


class ItemRef(_Input):
    item_id: str = Field(..., max_length=36)


def _get_item(ctx: CapabilityContext, data: ItemRef) -> ItemOutput:
    item, _ = exploration.get_item(ctx.connection, data.item_id, ctx.actor.id, ctx.project_id)
    return ItemOutput(item=_item_out(item))


class ItemUpdateInput(ItemRef):
    title: str | None = Field(None, max_length=255)
    request: dict | None = None
    note: str | None = None
    response: dict | None = Field(None, description='La respuesta que se fija; {} la quita')
    summary: dict | None = None
    converted_to: str | None = Field(None, max_length=36, description='La prueba en que se convirtió')
    folder: str | None = Field(None, max_length=1000)


def _update_item(ctx: CapabilityContext, data: ItemUpdateInput) -> ItemOutput:
    given = data.model_fields_set
    fields = {k: getattr(data, k) for k in ('title', 'request', 'note', 'summary', 'folder') if k in given}
    if 'response' in given:
        fields['response'] = data.response or {}
    if 'converted_to' in given:
        fields['converted_to'] = data.converted_to
    item = exploration.update_item(ctx.connection, data.item_id, actor_id=ctx.actor.id, project_id=ctx.project_id,
                                   at=utc_now(), **fields)
    ctx.touch(COLLECTION, item.collection_id)
    return ItemOutput(item=_item_out(item))


def _delete_item(ctx: CapabilityContext, data: ItemRef) -> DeleteOutput:
    item = exploration.delete_item(ctx.connection, data.item_id, actor_id=ctx.actor.id, project_id=ctx.project_id)
    ctx.touch(COLLECTION, item.collection_id)
    return DeleteOutput(id=item.id)



# --------------------------------------------------------------------------- folders (WB-17)

class ItemMoveInput(ItemRef):
    folder: str = Field('', max_length=1000, description="La carpeta a la que va ('': la raíz de su colección)")
    before_id: str | None = Field(None, max_length=36, description='El elemento antes del que queda; vacío: al final')


def _move_item(ctx: CapabilityContext, data: ItemMoveInput) -> ItemOutput:
    item = exploration.move_item(ctx.connection, data.item_id, actor_id=ctx.actor.id, project_id=ctx.project_id,
                                 at=utc_now(), folder=data.folder, before_id=data.before_id)
    ctx.touch(COLLECTION, item.collection_id)
    return ItemOutput(item=_item_out(item))


class FolderInput(CollectionRef):
    path: str = Field(..., min_length=1, max_length=1000, description="La carpeta ('A / B')")


class FolderRenameInput(FolderInput):
    name: str = Field(..., min_length=1, max_length=255, description='Su nuevo nombre (solo el último tramo)')


class FolderDocsInput(FolderInput):
    docs: str = Field('', max_length=100_000, description='Su documentación en Markdown; vacío: ninguna')


class FolderMoveInput(FolderInput):
    into: str = Field('', max_length=1000, description="La carpeta a la que va ('': la raíz)")


def _folder_capability(change, *fields):
    def run(ctx: CapabilityContext, data) -> CollectionOutput:
        updated = change(ctx.connection, data.collection_id, actor_id=ctx.actor.id, project_id=ctx.project_id,
                         at=utc_now(), **{f: getattr(data, f) for f in fields})
        ctx.touch(COLLECTION, updated.id)
        items = next((items for c, items in exploration.collections(ctx.connection, actor_id=ctx.actor.id,
                                                                    project_id=ctx.project_id) if c.id == updated.id), [])
        return CollectionOutput(collection=_collection_out(ctx, updated, items, full=False))
    return run


CAPABILITIES += [
    Capability('exploration.collections.list', 'Lista las colecciones que ve la persona: las compartidas del proyecto, '
               'las propias y (si se pide) las propias sin proyecto, con sus elementos.', EffectClass.READ,
               CollectionsInput, CollectionsOutput, _collections),
    Capability('exploration.collections.create', 'Crea una colección: personal, o compartida con el proyecto.',
               EffectClass.WRITE, CollectionCreateInput, CollectionOutput, _create_collection),
    Capability('exploration.collections.update', 'Cambia el nombre, la descripción o si una colección se comparte '
               '(solo quien la creó cambia el nombre o si se comparte).', EffectClass.WRITE, CollectionUpdateInput,
               CollectionOutput, _update_collection),
    Capability('exploration.collections.delete', 'Elimina una colección con sus elementos (solo quien la creó).',
               EffectClass.WRITE, CollectionRef, CollectionDeleteOutput, _delete_collection),
    Capability('exploration.collections.export', 'Una colección (o un elemento suyo) como documento —HTML, PDF, Word '
               'o Markdown— con lo que ejecuta cada elemento, su nota y su respuesta fijada. No guarda nada.',
               EffectClass.READ, ExportInput, ExportOutput, _export),
    Capability('exploration.collections.brief', 'Una colección en Markdown, lista para pasársela a otro agente.',
               EffectClass.READ, BriefInput, BriefOutput, _brief),
    Capability('exploration.collections.items.add', 'Agrega a una colección lo que se probó, con su respuesta '
               'fijada si se quiere; nunca cuenta como ejecución.', EffectClass.WRITE, ItemAddInput, ItemOutput,
               _add_item),
    Capability('exploration.collections.items.get', 'Devuelve un elemento de colección completo.', EffectClass.READ,
               ItemRef, ItemOutput, _get_item),
    Capability('exploration.collections.items.update', 'Cambia un elemento: lo que ejecuta, su nombre, su nota, su '
               'respuesta fijada o la prueba en que se convirtió.', EffectClass.WRITE, ItemUpdateInput, ItemOutput,
               _update_item),
    Capability('exploration.collections.items.move', 'Mueve un elemento a otra carpeta de su colección (o a su raíz), '
               'antes de otro o al final.', EffectClass.WRITE, ItemMoveInput, ItemOutput, _move_item),
    Capability('exploration.collections.folders.create', 'Crea una carpeta (vacía) en una colección.', EffectClass.WRITE,
               FolderInput, CollectionOutput, _folder_capability(exploration.create_folder, 'path')),
    Capability('exploration.collections.folders.rename', 'Renombra una carpeta de una colección (sus subcarpetas y '
               'elementos van con ella).', EffectClass.WRITE, FolderRenameInput, CollectionOutput,
               _folder_capability(exploration.rename_folder, 'path', 'name')),
    Capability('exploration.collections.folders.move', 'Mueve una carpeta dentro de otra (o a la raíz) de su colección.',
               EffectClass.WRITE, FolderMoveInput, CollectionOutput,
               _folder_capability(exploration.move_folder, 'path', 'into')),
    Capability('exploration.collections.folders.document', 'La documentación (Markdown) de una carpeta de una '
               'colección.', EffectClass.WRITE, FolderDocsInput, CollectionOutput,
               _folder_capability(exploration.document_folder, 'path', 'docs')),
    Capability('exploration.collections.folders.delete', 'Quita una carpeta: lo que tenía sube a la carpeta de arriba '
               '(no borra elementos).', EffectClass.WRITE, FolderInput, CollectionOutput,
               _folder_capability(exploration.delete_folder, 'path')),
    Capability('exploration.collections.items.delete', 'Quita un elemento de su colección.', EffectClass.WRITE, ItemRef,
               DeleteOutput, _delete_item),
]


# --------------------------------------------------------------------------- the map of a bot's paths (CR-29)
# One per saved conversation: each path explored is added to it; what the bot offered and nobody took is a branch still
# pending.

CONVERSATION = ArtifactType.CONVERSATION_EXPLORATION.value


class PathStep(_Input):
    message: str
    option: str | None = Field(None, description='La opción del bot que se tomó')
    bot_reply: str = ''
    options_offered: list[str] = Field([], description='Lo que el bot ofreció al contestar')


class RecordPathInput(_Input):
    implementation_id: str = Field(..., max_length=36, description='La conversación guardada')
    path: list[PathStep] = Field(description='Un recorrido, turno a turno desde el primero')
    workflow_id: str | None = Field(None, max_length=36, description='El flujo en que quedó guardado, que termina en su último turno')
    instructions: str | None = Field(None, description='Qué busca la IA que conduce la conversación')
    data_goals: list[str] | None = Field(None, description='Los datos que busca conseguir')


class NodeOut(BaseModel):
    id: str
    parent_id: str | None
    depth: int = Field(description='Cuántos turnos hay antes')
    message: str
    chosen_option: str | None
    bot_reply: str
    options_offered: list[str]
    workflow_id: str | None = Field(description='El flujo cuyo recorrido termina aquí, si todavía existe')


class TreeOut(BaseModel):
    id: str
    implementation_id: str
    instructions: str
    data_goals: list[str]
    nodes: list[NodeOut] = Field(description='Sus turnos, cada uno después del que sigue')


class PendingOut(BaseModel):
    node_id: str
    messages: list[str] = Field(description='Los mensajes hasta el turno que la ofreció')
    option: str


class TreeOutput(BaseModel):
    tree: TreeOut | None
    pending: list[PendingOut] = Field([], description='Las opciones que el bot ofreció y nadie tomó')


def _conversation(ctx: CapabilityContext, implementation_id: str) -> None:
    found = materialization.get_implementation(ctx.connection, implementation_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Conversación inexistente', implementation_id=implementation_id)


def _tree_output(ctx: CapabilityContext, found: exploration.ConversationExploration | None) -> TreeOutput:
    if found is None:
        return TreeOutput(tree=None)
    flows = {n.workflow_id for n in found.nodes if n.workflow_id}
    there = {w for w in flows if materialization.get_workflow(ctx.connection, w) is not None}
    nodes = [NodeOut(id=n.id, parent_id=n.parent_id, depth=len(path) - 1, message=n.message, chosen_option=n.chosen_option,
                     bot_reply=n.bot_reply, options_offered=list(n.options_offered),
                     workflow_id=n.workflow_id if n.workflow_id in there else None)
             for path in found.paths() for n in path[-1:]]
    return TreeOutput(
        tree=TreeOut(id=found.id, implementation_id=found.implementation_id, instructions=found.instructions,
                     data_goals=list(found.data_goals), nodes=nodes),
        pending=[PendingOut(node_id=path[-1].id, messages=[n.message for n in path], option=option)
                 for path, option in found.pending()])


def _record_path(ctx: CapabilityContext, data: RecordPathInput) -> TreeOutput:
    _conversation(ctx, data.implementation_id)
    found = exploration.record_conversation_path(
        ctx.connection, project_id=ctx.project_id, implementation_id=data.implementation_id, workflow_id=data.workflow_id,
        path=[exploration.ConversationTurn(s.message, s.option, s.bot_reply, tuple(s.options_offered)) for s in data.path],
        instructions=data.instructions, data_goals=data.data_goals, by=ctx.actor.id, at=utc_now())
    if found is not None:
        ctx.touch(CONVERSATION, found.id, found.revision)
    return _tree_output(ctx, found)


class TreeRef(_Input):
    implementation_id: str = Field(..., max_length=36)


def _tree(ctx: CapabilityContext, data: TreeRef) -> TreeOutput:
    _conversation(ctx, data.implementation_id)
    return _tree_output(ctx, exploration.conversation_of(ctx.connection, data.implementation_id))


CAPABILITIES += [
    Capability('exploration.conversations.record_path', 'Suma un recorrido de una conversación guardada a su mapa '
               '(lo crea la primera vez).', EffectClass.WRITE, RecordPathInput, TreeOutput, _record_path, requires_project=True),
    Capability('exploration.conversations.for_implementation', 'El mapa de una conversación guardada y sus ramas pendientes '
               '(opciones que el bot ofreció y nadie tomó).', EffectClass.READ, TreeRef, TreeOutput, _tree,
               requires_project=True),
]
