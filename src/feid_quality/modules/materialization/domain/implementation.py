"""`TestImplementation` and its `ImplementationStep` entities (domain-model.md section 3.2, A4): how a test
specification is carried out. An implementation points to the specification (and the version) it implements;
each of its steps points to the `TestStep` it carries out and holds the technical part of that step: an HTTP
request with its assertions and extractions, or a browser action. Whether a specification is automated is derived
from its implementations.

E6.2a: the implementations of test specifications (what the v1 kept per step). The standalone executable cases of
the v1 join in E6.2b; until then an implementation may point to one of them (`linked_case_id`)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.errors import InvalidValue


class StepKind(str, enum.Enum):
    MANUAL = 'MANUAL'
    HTTP = 'HTTP'
    UI = 'UI'
    CONVERSATION = 'CONVERSATION'


HTTP_METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS')
# The proof of a trial run (the technical part exactly as it last passed): kept as given, never edited by hand.
PROOF_KEYS = ('last_run_status', 'last_run_environment_id', 'last_run_snapshot')


def _pairs(value, where: str) -> dict:
    if value in (None, ''):
        return {}
    if not isinstance(value, dict):
        raise InvalidValue(f'{where}: se esperaba un objeto de nombre → valor')
    return {str(k).strip(): '' if v is None else str(v) for k, v in value.items() if str(k or '').strip()}


def _rules(value, where: str) -> list:
    if value in (None, ''):
        return []
    if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
        raise InvalidValue(f'{where}: se esperaba una lista de reglas')
    return [dict(r) for r in value]


def clean_technical(kind: StepKind, technical: dict | None) -> dict:
    """The technical part in its canonical shape for the step kind. Assertion and extraction rules keep the v1
    schema (validated by its editor and its engine) until the executable cases move in E6.2b."""
    technical = dict(technical or {})
    if kind is StepKind.MANUAL:
        return {}
    proof = {k: technical[k] for k in PROOF_KEYS if k in technical}
    if kind is StepKind.HTTP:
        method = technical.get('method') or 'GET'
        if method not in HTTP_METHODS:
            raise InvalidValue(f'Método HTTP no admitido: {method}')
        return {'method': method, 'path': str(technical.get('path') or '').strip(),
                'headers': _pairs(technical.get('headers'), 'headers'), 'query': _pairs(technical.get('query'), 'query'),
                'variables': _pairs(technical.get('variables'), 'variables'), 'body': technical.get('body'),
                'extract': _rules(technical.get('extract'), 'extract'),
                'assertions': _rules(technical.get('assertions'), 'assertions'), **proof}
    if kind is StepKind.UI:
        action = str(technical.get('action') or '').strip()
        if not action:
            raise InvalidValue('Un paso de navegador necesita una acción')
        cleaned = {'action': action}
        locator = technical.get('locator')
        if isinstance(locator, dict) and str(locator.get('by') or '').strip():
            cleaned['locator'] = {'by': str(locator['by']).strip(), 'value': str(locator.get('value') or '').strip(),
                                  'role': str(locator.get('role') or '').strip()}
        for key in ('value', 'expected', 'url'):
            v = str(technical.get(key) or '').strip()
            if v:
                cleaned[key] = v
        return cleaned
    return technical   # a conversation turn: no shape fixed until E6.2b


@dataclasses.dataclass(frozen=True)
class ImplementationStep:
    id: str
    position: int
    test_step_id: str
    kind: StepKind = StepKind.MANUAL
    technical: dict = dataclasses.field(default_factory=dict)

    def snapshot(self) -> dict:
        return {'id': self.id, 'position': self.position, 'test_step_id': self.test_step_id, 'kind': self.kind.value,
                'technical': self.technical}


@dataclasses.dataclass(frozen=True)
class TestImplementation:
    __test__ = False
    id: str
    project_id: str
    specification_id: str
    specification_version: int
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    linked_case_id: str | None = None     # a standalone v1 executable case (until E6.2b)
    steps: tuple[ImplementationStep, ...] = ()

    @property
    def kind(self) -> StepKind:
        """The kind of its technical steps: MANUAL when there are none, the shared kind otherwise; a mixed
        implementation answers the kind of its first technical step."""
        technical = [s.kind for s in self.steps if s.kind is not StepKind.MANUAL]
        return technical[0] if technical else StepKind.MANUAL

    @property
    def automated(self) -> bool:
        return bool(self.linked_case_id) or any(s.kind is not StepKind.MANUAL for s in self.steps)

    def snapshot(self) -> dict:
        return {'specification_id': self.specification_id, 'specification_version': self.specification_version,
                'linked_case_id': self.linked_case_id, 'steps': [s.snapshot() for s in self.steps]}

    def content(self) -> dict:
        """The snapshot without the proofs of trial runs: what makes a new version."""
        snapshot = self.snapshot()
        for step in snapshot['steps']:
            step['technical'] = {k: v for k, v in step['technical'].items() if k not in PROOF_KEYS}
        return snapshot

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'TestImplementation':
        """A new version when the content changes (implementing a newer version of the specification included);
        the same object when nothing changes. A new proof of a trial run is kept without a new version."""
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        if updated.content() == self.content():
            return updated
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)
