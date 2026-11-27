"""`Requirement` and its `AcceptanceCriterion` entities (domain-model.md section 3.2). The need, in any format:
the format-specific fields live in `attributes` under a schema; criteria have their own identity and are
versioned with their requirement. Whether a criterion is "met" is derived from the tests, never stored."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.artifacts import LifecycleStatus, Priority
from feid_quality.shared_kernel.errors import ApprovalRequired, InvalidValue, PreconditionFailed

from . import schemas

TITLE_MAX = 250


class RequirementType(str, enum.Enum):
    BUSINESS = 'BUSINESS'
    FUNCTIONAL = 'FUNCTIONAL'
    NON_FUNCTIONAL = 'NON_FUNCTIONAL'
    TECHNICAL = 'TECHNICAL'
    REGULATORY = 'REGULATORY'
    CONSTRAINT = 'CONSTRAINT'


class CriterionFormat(str, enum.Enum):
    FREE_TEXT = 'FREE_TEXT'
    GHERKIN = 'GHERKIN'
    CHECKLIST = 'CHECKLIST'
    FORMAL_EXPRESSION = 'FORMAL_EXPRESSION'
    OTHER = 'OTHER'


# Statuses a requirement moves between freely; APPROVED needs the approve capability, ARCHIVED the archive one.
FREE_STATUSES = (LifecycleStatus.DRAFT, LifecycleStatus.IN_REVIEW, LifecycleStatus.ACTIVE, LifecycleStatus.DEPRECATED)


def clean_title(title: str | None) -> str:
    title = (title or '').strip()
    if not title:
        raise InvalidValue('El título del requisito es obligatorio')
    if len(title) > TITLE_MAX:
        raise InvalidValue(f'El título admite como máximo {TITLE_MAX} caracteres')
    return title


@dataclasses.dataclass(frozen=True)
class AcceptanceCriterion:
    id: str
    position: int
    text: str = ''
    format: CriterionFormat = CriterionFormat.FREE_TEXT
    attributes: dict = dataclasses.field(default_factory=dict)   # GHERKIN: given / when / then
    code: str | None = None

    @classmethod
    def build(cls, *, id: str, position: int, text: str = '', given: str = '', when: str = '', then: str = '',
              code: str | None = None, extra: dict | None = None) -> 'AcceptanceCriterion | None':
        """None for a criterion without any content (dropped, as the v1 did)."""
        text, given, when, then = (v.strip() for v in (text or '', given or '', when or '', then or ''))
        if not (text or given or when or then):
            return None
        gherkin = bool(given or when or then)
        attributes = {'given': given, 'when': when, 'then': then} if gherkin else {}
        if extra:
            attributes.update(extra)
        return cls(id=id, position=position, text=text,
                   format=CriterionFormat.GHERKIN if gherkin else CriterionFormat.FREE_TEXT,
                   attributes=attributes, code=code)

    def snapshot(self) -> dict:
        return {'id': self.id, 'code': self.code, 'position': self.position, 'text': self.text,
                'format': self.format.value, 'attributes': self.attributes}


@dataclasses.dataclass(frozen=True)
class Requirement:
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
    description: str = ''
    requirement_type: RequirementType = RequirementType.FUNCTIONAL
    priority: Priority = Priority.MEDIUM
    parent_id: str | None = None
    level: str | None = None
    feature_id: str | None = None
    schema_ref: str = schemas.DEFAULT_SCHEMA
    schema_version: int = 1
    attributes: dict = dataclasses.field(default_factory=dict)
    tags: tuple[str, ...] = ()
    external_refs: tuple[dict, ...] = ()
    criteria: tuple[AcceptanceCriterion, ...] = ()

    def snapshot(self) -> dict:
        """What a version records: the content, criteria included; never who or when."""
        return {'code': self.code, 'title': self.title, 'description': self.description,
                'lifecycle_status': self.lifecycle_status.value, 'requirement_type': self.requirement_type.value,
                'priority': self.priority.value, 'parent_id': self.parent_id, 'level': self.level,
                'feature_id': self.feature_id, 'schema_ref': self.schema_ref, 'schema_version': self.schema_version,
                'attributes': self.attributes, 'tags': list(self.tags), 'external_refs': list(self.external_refs),
                'criteria': [c.snapshot() for c in self.criteria]}

    def changed(self, *, by: str, at: dt.datetime, may_change_approved: bool, **fields) -> 'Requirement':
        """A new version, or the same object when nothing changes. An approved requirement only changes in
        the hands of someone allowed to change approved artifacts (P6)."""
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        if self.lifecycle_status is LifecycleStatus.APPROVED and not may_change_approved:
            raise ApprovalRequired('El requisito está aprobado: el cambio necesita aprobación')
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)

    def moved_to(self, status: LifecycleStatus, *, by: str, at: dt.datetime, may_change_approved: bool) -> 'Requirement':
        if self.lifecycle_status is LifecycleStatus.ARCHIVED and status is not LifecycleStatus.DRAFT:
            raise PreconditionFailed('Un requisito archivado solo puede volver a borrador')
        return self.changed(by=by, at=at, may_change_approved=may_change_approved, lifecycle_status=status)
