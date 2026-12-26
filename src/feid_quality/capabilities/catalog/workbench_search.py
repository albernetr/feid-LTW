"""Search everything of the bench at once (WB-19, Ctrl+K): the project's tests, flows and suites, the items of the
collections one sees and one's own history. By name, method, address, folder and collection; what starts with the
text first, then what has it in its name, then the rest."""
from __future__ import annotations

from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_design import api as test_design
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability
from .exploration import RecordOut, _out as record_out

KINDS = ('test', 'flow', 'suite', 'collection_item', 'record')


class SearchInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(..., min_length=1, max_length=200)
    limit: int = Field(40, ge=1, le=200)


class Hit(BaseModel):
    kind: str = Field(description='test · flow · suite · collection_item · record')
    id: str
    title: str
    detail: str = Field(description='Lo que la distingue: método y dirección, colección y carpeta…')
    method: str | None = None
    project_id: str | None = None
    collection: dict | None = Field(None, description='{id, title, project_id} de un elemento de colección')
    record: RecordOut | None = Field(None, description='El registro del historial, para abrirlo')


class SearchOutput(BaseModel):
    hits: list[Hit]


def _score(words: list[str], title: str, *others: str) -> int | None:
    """0 the name starts with it, 1 the name has it, 2 something else has it; None: not every word is there."""
    name = (title or '').casefold()
    text = ' '.join([name, *[(o or '').casefold() for o in others]])
    if not all(w in text for w in words):
        return None
    joined = ' '.join(words)
    return 0 if name.startswith(joined) else 1 if all(w in name for w in words) else 2


def _search(ctx: CapabilityContext, data: SearchInput) -> SearchOutput:
    words = [w for w in data.query.casefold().split() if w]
    found: list[tuple[int, int, Hit]] = []

    def add(score, kind, hit):
        if score is not None:
            found.append((score, KINDS.index(kind), hit))
    if ctx.project_id:
        for test in materialization.list_implementations(ctx.connection, ctx.project_id):
            if not test.title or materialization.is_own(test):
                continue
            technical = test.steps[0].technical if test.steps else {}
            method, path = technical.get('method'), technical.get('path') or ''
            kind = test.steps[0].kind.value if test.steps else 'HTTP'
            add(_score(words, test.title, method or '', path, ' '.join(test.tags)), 'test',
                Hit(kind='test', id=test.id, title=test.title, method=method if kind == 'HTTP' else None,
                    detail=f'{method} {path}' if kind == 'HTTP' else {'UI': 'Prueba UI'}.get(kind, 'Conversación'),
                    project_id=test.project_id))
        for flow in materialization.list_workflows(ctx.connection, ctx.project_id):
            add(_score(words, flow.title), 'flow', Hit(kind='flow', id=flow.id, title=flow.title,
                                                       detail=f'Flujo · {len(flow.steps)} paso(s)',
                                                       project_id=flow.project_id))
        for suite in test_design.list_suites(ctx.connection, ctx.project_id):
            add(_score(words, suite.title), 'suite', Hit(kind='suite', id=suite.id, title=suite.title, detail='Suite',
                                                         project_id=suite.project_id))
    for collection, items in exploration.collections(ctx.connection, actor_id=ctx.actor.id, project_id=ctx.project_id,
                                                     include_loose=True):
        for item in items:
            method, url = item.request.get('method'), item.request.get('url') or ''
            add(_score(words, item.title, method or '', url, item.folder, collection.title), 'collection_item',
                Hit(kind='collection_item', id=item.id, title=item.title, method=method,
                    detail=' · '.join(x for x in (collection.title, item.folder, url) if x),
                    project_id=collection.project_id,
                    collection={'id': collection.id, 'title': collection.title, 'project_id': collection.project_id}))
    for record, session in exploration.history(ctx.connection, owner_id=ctx.actor.id, project_id=ctx.project_id,
                                               include_loose=True, query='', limit=500, kind=None):
        shown = record_out(record, session)
        key = (shown.summary or {}).get('key') or ''
        method, _, url = key.partition(' ')
        parts = urlsplit(url)
        title = (shown.summary or {}).get('name') or parts.path or url or 'Envío'
        add(_score(words, title, key), 'record', Hit(
            kind='record', id=record.id, title=title, method=method or None, project_id=shown.project_id,
            detail=' · '.join(x for x in (parts.netloc, record.occurred_at.strftime('%d/%m %H:%M')) if x),
            record=shown))
    found.sort(key=lambda f: (f[0], f[1], f[2].title.casefold()))
    seen_records = set()
    hits = []
    for _, _, hit in found:
        if hit.kind == 'record':      # the same request sent many times: its newest send
            sent = (hit.record.summary or {}).get('key') if hit.record else hit.id
            if sent in seen_records:
                continue
            seen_records.add(sent)
        hits.append(hit)
    return SearchOutput(hits=hits[:data.limit])


CAPABILITIES = [
    Capability('exploration.search', 'Busca a la vez en las pruebas, flujos y suites del proyecto, las colecciones '
               'que ves y tu historial (Ctrl+K en el banco).', EffectClass.READ, SearchInput, SearchOutput, _search),
]
