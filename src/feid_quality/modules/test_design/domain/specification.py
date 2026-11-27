"""`TestSpecification` and its `TestStep` entities (domain-model.md section 3.2): how something is verified, in any
format (the format-specific fields live in `attributes` under a schema). A step is the *what* — action, expected
result, business data — with its own identity; the *how* (request, UI action, assertions) is an
`ImplementationStep` of `materialization` that points to it (A4). Whether a specification is automated is
derived from its implementations, never stored."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.artifacts import LifecycleStatus, Priority
from feid_quality.shared_kernel.errors import ApprovalRequired, InvalidValue, PreconditionFailed

TITLE_MAX = 250
FREE_STATUSES = (LifecycleStatus.DRAFT, LifecycleStatus.IN_REVIEW, LifecycleStatus.ACTIVE, LifecycleStatus.DEPRECATED)


class TestType(str, enum.Enum):
    __test__ = False   # not a pytest class
    FUNCTIONAL = 'FUNCTIONAL'
    REGRESSION = 'REGRESSION'
    SMOKE = 'SMOKE'
    EXPLORATORY = 'EXPLORATORY'


class Source(str, enum.Enum):
    """Where a specification came from: provenance, set once, never content."""
    MANUAL = 'MANUAL'
    AI = 'AI'
    IMPORT = 'IMPORT'
    AGENT = 'AGENT'


def clean_title(title: str | None) -> str:
    title = (title or '').strip()
    if not title:
        raise InvalidValue('El título del caso de prueba es obligatorio')
    if len(title) > TITLE_MAX:
        raise InvalidValue(f'El título admite como máximo {TITLE_MAX} caracteres')
    return title


def _pairs(value) -> dict:
    """Business data or mapping of a step: text keys to text values; empty keys are dropped."""
    result = {}
    for key, v in (value or {}).items():
        key = str(key or '').strip()
        if key:
            result[key] = '' if v is None else str(v)
    return result


@dataclasses.dataclass(frozen=True)
class TestStep:
    __test__ = False
    id: str
    position: int
    action: str = ''
    expected: str = ''
    data: dict = dataclasses.field(default_factory=dict)
    mapping: dict = dataclasses.field(default_factory=dict)

    @classmethod
    def build(cls, *, id: str, position: int, action: str = '', expected: str = '', data=None,
              mapping=None) -> 'TestStep | None':
        """None for a step without any content (dropped, as the v1 did)."""
        action, expected = (action or '').strip(), (expected or '').strip()
        data, mapping = _pairs(data), _pairs(mapping)
        if not (action or expected or data or mapping):
            return None
        return cls(id=id, position=position, action=action, expected=expected, data=data, mapping=mapping)

    def snapshot(self) -> dict:
        return {'id': self.id, 'position': self.position, 'action': self.action, 'expected': self.expected,
                'data': self.data, 'mapping': self.mapping}


@dataclasses.dataclass(frozen=True)
class TestSpecification:
    __test__ = False
    id: str
    project_id: str
    title: str
    lifecycle_status: LifecycleStatus
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    code: str | None = None
    preconditions: str = ''
    priority: Priority = Priority.MEDIUM
    test_type: TestType = TestType.FUNCTIONAL
    feature_id: str | None = None
    schema_ref: str = 'test_case_istqb'
    schema_version: int = 1
    attributes: dict = dataclasses.field(default_factory=dict)
    tags: tuple[str, ...] = ()
    steps: tuple[TestStep, ...] = ()
    source: Source = Source.MANUAL

    def snapshot(self) -> dict:
        """What a version records: the content, steps included; never who or when."""
        return {'code': self.code, 'title': self.title, 'preconditions': self.preconditions,
                'lifecycle_status': self.lifecycle_status.value, 'priority': self.priority.value,
                'test_type': self.test_type.value, 'feature_id': self.feature_id, 'schema_ref': self.schema_ref,
                'schema_version': self.schema_version, 'attributes': self.attributes, 'tags': list(self.tags),
                'steps': [s.snapshot() for s in self.steps]}

    def changed(self, *, by: str, at: dt.datetime, may_change_approved: bool, **fields) -> 'TestSpecification':
        """A new version, or the same object when nothing changes. An approved specification only changes in
        the hands of someone allowed to change approved artifacts (P6)."""
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        if self.lifecycle_status is LifecycleStatus.APPROVED and not may_change_approved:
            raise ApprovalRequired('El caso de prueba está aprobado: el cambio necesita aprobación')
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)

    def moved_to(self, status: LifecycleStatus, *, by: str, at: dt.datetime,
                 may_change_approved: bool) -> 'TestSpecification':
        if self.lifecycle_status is LifecycleStatus.ARCHIVED and status is not LifecycleStatus.DRAFT:
            raise PreconditionFailed('Un caso de prueba archivado solo puede volver a borrador')
        return self.changed(by=by, at=at, may_change_approved=may_change_approved, lifecycle_status=status)
