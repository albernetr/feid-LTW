"""What a package carries of a project (CR-23), kind by kind in the order it is read back: each record is the entity as
its module keeps it, without secrets and without what was received while running."""
from __future__ import annotations

import base64
import dataclasses
import re
from typing import Any, Callable, Iterable

from pydantic import TypeAdapter
from sqlalchemy import Connection

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.test_items import api as test_items

from .requirements import depends_on
from .test_design import verifies

Records = dict[str, dict[str, dict]]      # kind -> id -> record
NOT_HERE = '(no viaja en el paquete)'      # what was received
AS_SENT = ('body', 'headers', 'query')    # what a request sends is never taken for a reference
package = governance.package


@dataclasses.dataclass(frozen=True)
class TrackerConnection:
    """A connection of the project to a tracker of the installation, and how to find that tracker somewhere else."""
    id: str
    project_id: str
    target: str
    work_item_type: str
    receives_defects: bool
    allow_evidence: bool
    provider: str
    connector: str
    endpoint: str | None
    secret_ref: str | None
    settings: dict


@dataclasses.dataclass(frozen=True)
class PortableAttachment:
    """A file a multipart request sends, with its content in base64 (a package is JSON)."""
    id: str
    project_id: str
    filename: str
    content_type: str
    size: int
    content_base64: str
    created_at: str


_adapters: dict[type, TypeAdapter] = {}


def adapter(entity: type) -> TypeAdapter:
    if entity not in _adapters:
        _adapters[entity] = TypeAdapter(entity)
    return _adapters[entity]


# --------------------------------------------------------------------------- what never travels
# Each one takes out of a record what must stay here, and names the credentials it left out.

def _headers(values: dict | None) -> dict:
    return package.without_secrets(values, lambda name: name.lower() in execution.SENSITIVE_HEADERS)


def _kept(holder: dict, key: str, clean: Callable = package.without_secrets) -> list[str]:
    before = holder.get(key)
    if not isinstance(before, dict):
        return []
    holder[key] = clean(before)
    return [name for name in before if name not in holder[key]]


def _request(technical: dict) -> list[str]:
    return _kept(technical, 'headers', _headers) + _kept(technical, 'variables')


def _strip_environment(record: dict) -> list[str]:
    for key in ('secrets', 'ui_session_saved_at'):    # a saved session lives in the machine that saved it
        record['attributes'].pop(key, None)
    return _kept(record, 'variables')


def _strip_item(record: dict) -> list[str]:
    record['definition'].pop('source_spec', None)
    return []


def _strip_implementation(record: dict) -> list[str]:
    record['attributes'].pop('chat_session', None)
    left = []
    for step in record['steps']:
        left += _request(step['technical'])
        for key in [k for k in step['technical'] if k.startswith('last_run_')]:   # proven there, not here
            del step['technical'][key]
    return left


def _gives_away(op: dict) -> bool:
    """An enrichment that writes a fixed credential."""
    source = op.get('source') or {}
    return op.get('target') == 'headers' and str(op.get('path') or '').lower() in execution.SENSITIVE_HEADERS \
        and source.get('type') in ('literal', 'template') and not package.only_references(source.get('value'))


def _strip_workflow(record: dict) -> list[str]:
    left = _kept(record, 'variables')
    for step in record['steps']:
        left += [op['path'] for op in step['enrich'] if _gives_away(op)]
        step['enrich'] = [op for op in step['enrich'] if not _gives_away(op)]
    return left


def _strip_schedule(record: dict) -> list[str]:
    record.update(enabled=False, next_run_at=None, last_trigger_at=None, last_missed_at=None, last_outcome='')
    return []


def _strip_collection(record: dict) -> list[str]:
    left = []
    for item in record['items']:
        left += _request(item['request'])
        item.update(response={}, summary={}, source_record_id=None)
    return left


def _strip_execution(record: dict) -> list[str]:
    record.update(effective_configuration={}, evidence=[])
    for step in record['steps']:
        step.update(request=None, response=None, extracted={},
                    attributes={k: v for k, v in step['attributes'].items() if k in ('action', 'index', 'passed')})
    for evaluation in record['evaluations']:
        evaluation['actual'] = NOT_HERE
    return []


# --------------------------------------------------------------------------- what each kind has of a project

def _plain(listed: Callable) -> Callable:
    return lambda connection, project_id: ((e, {}) for e in listed(connection, project_id))


def _projects(connection, project_id):
    counters = [{'artifact_type': c.artifact_type.value, 'prefix': c.prefix, 'next_value': c.next_value}
                for c in projects.code_counters(connection, project_id)]
    yield projects.get_project(connection, project_id), {'codes': counters}


def _own_documents(connection, project_id):
    return [d for d in representation.list_documents(connection, project_id)
            if d.project_id == project_id and not d.is_builtin]


def _datasets(connection, project_id):
    for dataset in execution.list_datasets(connection, project_id):
        yield dataset, {'rows': [dataclasses.asdict(r) for r in execution.dataset_rows(connection, dataset.id)]}


def _requirements(connection, project_id):
    for found in requirements.list_requirements(connection, project_id):
        yield found, {'depends_on': depends_on(connection, found.id)}


def _specifications(connection, project_id):
    for found in test_design.list_specifications(connection, project_id):
        requirement_id, criterion_ids = verifies(connection, found.id)
        yield found, {'requirement_id': requirement_id, 'criterion_ids': criterion_ids}


def _connections(connection, project_id):
    for c, p in governance.connections(connection, project_id):
        yield TrackerConnection(
            id=p.id, project_id=project_id, target=p.target, work_item_type=p.work_item_type,
            receives_defects=p.defect_destination, allow_evidence=governance.EVIDENCE in p.data_policy.allowed_data,
            provider=c.provider, connector=c.name, endpoint=c.endpoint, secret_ref=c.secret_ref, settings=c.settings), {}


def _collections(connection, project_id):
    items = adapter(exploration.CollectionItem)
    for collection, found in exploration.shared_collections(connection, project_id):
        yield collection, {'items': [items.dump_python(i, mode='json') for i in found]}


def _runs(connection, project_id):
    """The finished ones; whoever contains a run, before it."""
    found = {r.id: r for r in execution.list_runs(connection, project_id)
             if r.execution_status is execution.ExecutionStatus.FINISHED}
    placed: dict[str, Any] = {}

    def place(run):
        if run.id not in placed:
            inside = run.parent_run_id in found
            if inside:
                place(found[run.parent_run_id])
            placed[run.id] = run if inside else dataclasses.replace(run, parent_run_id=None)
    for run in found.values():
        place(run)
    return ((r, {}) for r in placed.values())


def _attachments(connection, project_id):
    for found in materialization.list_attachments(connection, project_id):
        yield PortableAttachment(id=found.id, project_id=project_id, filename=found.filename,
                                 content_type=found.content_type, size=found.size,
                                 content_base64=base64.b64encode(found.content).decode('ascii'),
                                 created_at=found.created_at.isoformat()), {}


def _executions(connection, project_id):
    return ((e, {}) for e in execution.list_executions(connection, project_id)
            if e.execution_status is execution.ExecutionStatus.FINISHED)


@dataclasses.dataclass(frozen=True)
class Kind:
    id: str                                                         # its folder in the package
    label: str
    entity: type
    load: Callable[[Connection, str], Iterable[tuple[Any, dict]]]   # (entity, what else its record says)
    nested: tuple[str, ...] = ()                                    # the lists of what has an id of its own
    strip: Callable[[dict], list[str]] = lambda record: []
    history: bool = False

    def record(self, entity, extra: dict) -> dict:
        record = {**adapter(self.entity).dump_python(entity, mode='json'), **extra}
        left_out = sorted(set(self.strip(record)))
        return {**record, 'left_out': left_out} if left_out else record


KINDS = (
    Kind('projects', 'Proyectos', projects.Project, _projects),
    Kind('schemas', 'Esquemas', representation.FieldSchema, _plain(representation.own_schema_versions)),
    Kind('documents', 'Documentos', representation.DocumentTemplate, _plain(_own_documents)),
    Kind('environments', 'Ambientes', execution.Environment, _plain(execution.list_environments),
         strip=_strip_environment),
    Kind('test_items', 'Módulos y componentes', test_items.TestItem, _plain(test_items.list_items), strip=_strip_item),
    Kind('features', 'Funcionalidades', projects.Feature, _plain(projects.list_features)),
    Kind('sequences', 'Consecutivos', projects.Sequence, _plain(projects.list_sequences)),
    Kind('datasets', 'Conjuntos de datos', execution.Dataset, _datasets, nested=('rows',)),
    Kind('requirements', 'Historias y requisitos', requirements.Requirement, _requirements, nested=('criteria',)),
    Kind('specifications', 'Casos de prueba', test_design.TestSpecification, _specifications, nested=('steps',)),
    Kind('attachments', 'Archivos adjuntos', PortableAttachment, _attachments),
    Kind('implementations', 'Casos ejecutables', materialization.TestImplementation,
         _plain(materialization.list_implementations), nested=('steps',), strip=_strip_implementation),
    Kind('workflows', 'Flujos', materialization.TestWorkflow, _plain(materialization.list_workflows), nested=('steps',),
         strip=_strip_workflow),
    Kind('suites', 'Suites', test_design.TestSuite, _plain(test_design.list_suites)),
    Kind('schedules', 'Programaciones', execution.Schedule, _plain(execution.list_schedules), strip=_strip_schedule),
    Kind('connections', 'Integraciones', TrackerConnection, _connections),
    Kind('collections', 'Colecciones compartidas', exploration.Collection, _collections, nested=('items',),
         strip=_strip_collection),
    Kind('runs', 'Corridas', execution.TestRun, _runs, history=True),
    Kind('executions', 'Ejecuciones', execution.TestExecution, _executions, nested=('steps', 'evaluations'),
         strip=_strip_execution, history=True),
)
BY_ID = {k.id: k for k in KINDS}


def of_project(connection: Connection, project_id: str, *, history: bool) -> Records:
    found: Records = {}
    for kind in KINDS:
        if history or not kind.history:
            found[kind.id] = {e.id: kind.record(e, extra) for e, extra in kind.load(connection, project_id)}
    if history:
        found['executions'] = {i: e for i, e in found['executions'].items() if e['run_id'] in found['runs']}
    return _with_library(connection, found)


def _with_library(connection: Connection, found: Records, every: bool = False) -> Records:
    """Adds the schemas of the global library it refers to (or all of it)."""
    used = set(texts([r['schema_ref'] for kind in ('requirements', 'specifications') for r in found[kind].values()]))
    used.update(texts([r['settings'] for r in found['projects'].values()]))
    used.update(texts([r['schema_refs'] for r in found['documents'].values()]))
    for schema in representation.own_schema_versions(connection, None):
        if every or schema.key in used:
            found['schemas'][schema.id] = BY_ID['schemas'].record(schema, {})
    for document in _own_documents(connection, None) if every else ():
        found['documents'][document.id] = BY_ID['documents'].record(document, {})
    return found


def of_installation(connection: Connection, *, history: bool) -> Records:
    found: Records = {kind.id: {} for kind in KINDS}
    for project in projects.list_projects(connection):
        for kind, records in of_project(connection, project.id, history=history).items():
            found[kind].update(records)
    return _with_library(connection, found, every=True)


# --------------------------------------------------------------------------- only some flows or cases

_NEEDED = ('test_items', 'environments', 'features', 'sequences', 'datasets', 'requirements', 'specifications',
           'attachments', 'implementations', 'workflows')
_TOKEN = re.compile(r'\{\{\s*(seq|random):([^{}]+?)\s*\}\}')


def texts(value, without: tuple[str, ...] = ()) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            if k not in without:
                yield from texts(v, without)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from texts(v, without)


def selection(connection: Connection, project_id: str, ids: Iterable[str]) -> Records:
    """Those flows and cases with everything they need to run: what they refer to by id, and the sequences and
    datasets they take values from by name."""
    every = of_project(connection, project_id, history=False)
    kind_of = {i: kind for kind in _NEEDED for i in every[kind]}
    sequences = {s['name'].casefold(): i for i, s in every['sequences'].items()}
    datasets = {d['name'].casefold(): i for i, d in every['datasets'].items()}

    def needs(record: dict) -> Iterable[str]:
        yield from (t for t in texts({k: v for k, v in record.items() if k != 'depends_on'}, AS_SENT) if t in kind_of)
        yield from (t for t in texts(record) if kind_of.get(t) == 'attachments')     # the files it sends
        for text in texts(record):
            for token, name in _TOKEN.findall(text):
                name = name.casefold()
                if token == 'seq':
                    yield from (i for n, i in sequences.items() if n == name)
                else:
                    yield from (i for n, i in datasets.items() if name == n or name.startswith(n + '.'))
    wanted, pending = set(), list(ids)
    while pending:
        found = pending.pop()
        if found not in wanted and found in kind_of:
            wanted.add(found)
            pending += needs(every[kind_of[found]][found])
    chosen: Records = {kind: {i: r for i, r in every[kind].items() if i in wanted} for kind in _NEEDED}
    for record in chosen['requirements'].values():
        record['depends_on'] = [d for d in record['depends_on'] if d in wanted]
    keys = {r['schema_ref'] for kind in ('requirements', 'specifications') for r in chosen[kind].values()}
    schemas = {i: s for i, s in every['schemas'].items() if s['key'] in keys}
    return {'projects': every['projects'], 'schemas': schemas, **chosen}


def in_order(found: Records) -> list[tuple[str, dict]]:
    return [(kind.id, record) for kind in KINDS for record in found.get(kind.id, {}).values()]
