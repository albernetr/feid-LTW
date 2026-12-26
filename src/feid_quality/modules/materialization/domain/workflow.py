"""`TestWorkflow` (a «Flujo», E6.3c-1): an implementation composed of other implementations, run in order and
possibly across systems. Each step names the implementation it runs, an alias later steps can refer to, the
environment it runs in (when it is not the workflow's) and the enrichment rules that change its request with data
from earlier steps. A draw picks one row of a dataset once per run and shares it with every step
(`{{draw:alias.column}}`).

A workflow may IMPLEMENT a test specification (one materialized from its proven steps, for instance)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import re

from feid_quality.shared_kernel.errors import InvalidValue

__all__ = ['FailurePolicy', 'WorkflowStep', 'DatasetDraw', 'TestWorkflow', 'ALIAS_RE', 'ENRICH_TARGETS',
           'ENRICH_ACTIONS', 'SOURCE_TYPES', 'slugify_alias', 'enrichment_problems', 'clean_steps', 'clean_draws',
           'clean_policy']

ALIAS_RE = re.compile(r'^[A-Za-z_][\w-]{0,40}$')
ENRICH_TARGETS = {'body': 'Body', 'headers': 'Header', 'query': 'Query', 'path': 'Ruta'}
ENRICH_ACTIONS = {'set': 'Asignar / agregar', 'remove': 'Quitar', 'merge': 'Combinar objeto'}
SOURCE_TYPES = {'literal': 'Valor fijo', 'step': 'Respuesta de un paso anterior', 'var': 'Variable',
                'template': 'Texto con referencias'}
_STEP_REF = re.compile(r'\{\{@([A-Za-z_][\w-]*):([^}]*)\}\}')
TITLE_MAX = 250
MAX_RETRIES, MAX_DELAY_S = 5, 300


class FailurePolicy(str, enum.Enum):
    CONTINUE = 'CONTINUE'
    STOP = 'STOP'


def slugify_alias(name, taken=()) -> str:
    base = re.sub(r'[^A-Za-z0-9_]+', '_', (name or 'paso').strip()).strip('_') or 'paso'
    if base[0].isdigit():
        base = 'p_' + base
    base = base[:36]
    alias, number = base, 2
    while alias in taken:
        alias, number = f'{base}_{number}', number + 1
    return alias


def enrichment_problems(ops, previous_aliases) -> list[str]:
    """What is wrong with a step's enrichment rules. A rule may only refer to EARLIER steps."""
    problems = []
    if not isinstance(ops, list):
        return ['las reglas de enriquecimiento deben ser una lista']
    for number, op in enumerate(ops, 1):
        label = f'regla {number}'
        if not isinstance(op, dict) or op.get('action') not in ENRICH_ACTIONS or op.get('target') not in ENRICH_TARGETS:
            problems.append(f'{label}: acción o destino inválidos')
            continue
        action, target, key = op['action'], op['target'], (op.get('path') or '').strip()
        if target in ('headers', 'query') and action != 'merge' and not key:
            problems.append(f'{label}: indica el nombre del {"header" if target == "headers" else "parámetro"}')
        if target == 'path' and action != 'set':
            problems.append(f'{label}: la ruta solo admite «Asignar»')
        field = key.lstrip('$').strip('.')      # «$.», the new rule's start, says no field yet
        if target == 'body' and action == 'remove' and not field:
            problems.append(f'{label}: indica qué campo quitar')
        if target == 'body' and action == 'set' and not field:      # the engine refuses it when it runs
            problems.append(f'{label}: indica en qué campo del body se asigna (p. ej. $.cliente.id)')
        if target == 'body' and key and not key.startswith('$'):
            problems.append(f'{label}: la ruta del body debe empezar con $ (p. ej. $.cliente.id)')
        if action == 'remove':
            continue
        source = op.get('source') or {}
        kind = source.get('type')
        if kind not in SOURCE_TYPES:
            problems.append(f'{label}: elige el origen del valor')
        elif kind == 'literal' and 'value' not in source:
            problems.append(f'{label}: falta el valor fijo')
        elif kind == 'var' and not (source.get('name') or '').strip():
            problems.append(f'{label}: falta el nombre de la variable')
        elif kind == 'step' and source.get('step') not in previous_aliases:
            problems.append(f'{label}: el paso «{source.get("step")}» no existe o no es anterior a este')
        elif kind == 'template':
            for alias in _STEP_REF.findall(str(source.get('value', ''))):
                if alias[0] not in previous_aliases:
                    problems.append(f'{label}: el paso «{alias[0]}» no existe o no es anterior a este')
    return problems


@dataclasses.dataclass(frozen=True)
class WorkflowStep:
    id: str
    position: int
    alias: str
    implementation_id: str
    environment_id: str | None = None      # none: the workflow's environment
    enrich: tuple[dict, ...] = ()

    def snapshot(self) -> dict:
        return {'id': self.id, 'position': self.position, 'alias': self.alias,
                'implementation_id': self.implementation_id, 'environment_id': self.environment_id,
                'enrich': [dict(op) for op in self.enrich]}


@dataclasses.dataclass(frozen=True)
class DatasetDraw:
    alias: str
    dataset_id: str       # a dataset of the project (execution)


def clean_steps(entries, ids) -> tuple[WorkflowStep, ...]:
    """`entries`: {alias, implementation_id, environment_id?, enrich?, id?}; `ids` gives an id to a new step."""
    if not isinstance(entries, list) or not entries:
        raise InvalidValue('Un flujo necesita al menos un paso')
    steps, taken = [], []
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or not entry.get('implementation_id'):
            raise InvalidValue(f'Paso {index}: falta la implementación que ejecuta')
        alias = str(entry.get('alias') or '').strip()
        if not ALIAS_RE.fullmatch(alias):
            raise InvalidValue(f'Paso {index}: el nombre «{alias}» no es válido (letras, números, _ y -; máx. 41)')
        if alias in taken:
            raise InvalidValue(f'Paso {index}: el nombre «{alias}» está repetido en el flujo')
        enrich = entry.get('enrich') or []
        problems = enrichment_problems(enrich, taken)
        if problems:
            raise InvalidValue(f'Paso {index} («{alias}»): ' + '; '.join(problems))
        taken.append(alias)
        steps.append(WorkflowStep(id=entry.get('id') or ids(), position=index - 1, alias=alias,
                                  implementation_id=str(entry['implementation_id']),
                                  environment_id=entry.get('environment_id') or None,
                                  enrich=tuple(dict(op) for op in enrich)))
    return tuple(steps)


def clean_draws(entries) -> tuple[DatasetDraw, ...]:
    draws, taken = [], []
    for index, entry in enumerate(entries or [], 1):
        alias = str((entry or {}).get('alias') or '').strip()
        if not ALIAS_RE.fullmatch(alias):
            raise InvalidValue(f'Sorteo {index}: el nombre «{alias}» no es válido (letras, números, _ y -; máx. 41)')
        if alias in taken:
            raise InvalidValue(f'Sorteo {index}: el nombre «{alias}» está repetido')
        dataset_id = str(entry.get('dataset_id') or '').strip()
        if not dataset_id:
            raise InvalidValue(f'Sorteo {index} («{alias}»): elige un conjunto de datos')
        taken.append(alias)
        draws.append(DatasetDraw(alias, dataset_id))
    return tuple(draws)


def clean_policy(on_failure, retries, retry_delay_s, seq_start) -> tuple[FailurePolicy, int, float, int | None]:
    try:
        policy = FailurePolicy(str(on_failure or 'CONTINUE').upper())
    except ValueError:
        raise InvalidValue('Política de fallo inválida')
    try:
        retries = int(retries or 0)
    except (TypeError, ValueError):
        raise InvalidValue('Los reintentos deben ser un número entero')
    if not 0 <= retries <= MAX_RETRIES:
        raise InvalidValue(f'Los reintentos deben estar entre 0 y {MAX_RETRIES}')
    try:
        delay = float(retry_delay_s or 0)
    except (TypeError, ValueError):
        raise InvalidValue('La espera entre reintentos debe ser un número')
    if not 0 <= delay <= MAX_DELAY_S:
        raise InvalidValue(f'La espera entre reintentos debe estar entre 0 y {MAX_DELAY_S} s')
    if seq_start in (None, ''):
        seq_start = None
    else:
        try:
            seq_start = int(seq_start)
        except (TypeError, ValueError):
            raise InvalidValue('El consecutivo inicial debe ser un número entero')
    return policy, retries, delay, seq_start


def clean_title(title) -> str:
    title = str(title or '').strip()
    if not title:
        raise InvalidValue('El nombre del flujo es obligatorio')
    if len(title) > TITLE_MAX:
        raise InvalidValue(f'El nombre admite hasta {TITLE_MAX} caracteres')
    return title


@dataclasses.dataclass(frozen=True)
class TestWorkflow:
    __test__ = False

    id: str
    project_id: str
    title: str
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    environment_id: str | None = None
    specification_id: str | None = None
    specification_version: int | None = None
    on_failure: FailurePolicy = FailurePolicy.CONTINUE
    retries: int = 0
    retry_delay_s: float = 0.0
    variables: dict = dataclasses.field(default_factory=dict)
    seq_start: int | None = None           # its own {{seq}} for each run, instead of the app-wide one
    draws: tuple[DatasetDraw, ...] = ()
    steps: tuple[WorkflowStep, ...] = ()
    attributes: dict = dataclasses.field(default_factory=dict)

    @property
    def standalone(self) -> bool:
        return self.specification_id is None

    def snapshot(self) -> dict:
        return {'title': self.title, 'environment_id': self.environment_id,
                'specification_id': self.specification_id, 'specification_version': self.specification_version,
                'on_failure': self.on_failure.value, 'retries': self.retries, 'retry_delay_s': self.retry_delay_s,
                'variables': self.variables, 'seq_start': self.seq_start,
                'draws': [{'alias': d.alias, 'dataset_id': d.dataset_id} for d in self.draws],
                'steps': [s.snapshot() for s in self.steps], 'attributes': self.attributes}

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'TestWorkflow':
        """The same object when nothing changes; a new version otherwise."""
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)
