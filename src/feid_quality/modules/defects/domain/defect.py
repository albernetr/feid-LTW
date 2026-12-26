"""`Defect` (domain-model.md, E6.4a): a deviation detected while testing, with its evidence frozen — the
`FailureBrief` (`ltw.failure/1`) of the moment it was detected — and where it was detected: an execution of a test
(it counts) or an exploration record (a try that did not count). It knows the test that detected it, so the fix is
verified by running that test again (A7/Q-012: verifying is testing; fixing is the only external part).

    DETECTED ─confirm─► CONFIRMED ─dispatch (E6.4b)─► DISPATCHED ─resolve─► RESOLVED ─verify ok─► CLOSED
       │  └─reject─► REJECTED        └──────────── resolve (no dispatch) ──────────┘    │
       └─duplicate of X─► DUPLICATE                  CONFIRMED ◄── verification fails ──┘

A closed, rejected or duplicate defect can be reopened. Editing the content creates a version; a transition is a
version too (who moved it, and why, is part of the defect's history)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.artifacts import Priority
from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

TITLE_MAX = 250
BRIEF_FORMAT = 'ltw.failure/1'


PRIORITY_LABELS = {'CRITICAL': 'Crítica', 'HIGH': 'Alta', 'MEDIUM': 'Media', 'LOW': 'Baja'}


class DefectStatus(str, enum.Enum):
    DETECTED = 'DETECTED'
    CONFIRMED = 'CONFIRMED'
    DISPATCHED = 'DISPATCHED'
    RESOLVED = 'RESOLVED'
    CLOSED = 'CLOSED'
    REJECTED = 'REJECTED'
    DUPLICATE = 'DUPLICATE'


STATUS_LABELS = {DefectStatus.DETECTED: 'Detectado', DefectStatus.CONFIRMED: 'Confirmado',
                 DefectStatus.DISPATCHED: 'Entregado', DefectStatus.RESOLVED: 'Corregido', DefectStatus.CLOSED: 'Cerrado',
                 DefectStatus.REJECTED: 'Rechazado', DefectStatus.DUPLICATE: 'Duplicado'}

OPEN = (DefectStatus.DETECTED, DefectStatus.CONFIRMED, DefectStatus.DISPATCHED, DefectStatus.RESOLVED)
FINISHED = (DefectStatus.CLOSED, DefectStatus.REJECTED, DefectStatus.DUPLICATE)

# The moves a person makes. DISPATCHED is reached only by a dispatch (E6.4b); CLOSED, by a passing verification, or by a
# person when there is no test to verify it with.
MOVES = {
    'confirm': ((DefectStatus.DETECTED,), DefectStatus.CONFIRMED),
    'reject': ((DefectStatus.DETECTED, DefectStatus.CONFIRMED), DefectStatus.REJECTED),
    'resolve': ((DefectStatus.DETECTED, DefectStatus.CONFIRMED, DefectStatus.DISPATCHED), DefectStatus.RESOLVED),
    'reopen': (FINISHED + (DefectStatus.RESOLVED,), DefectStatus.CONFIRMED),
    'close': ((DefectStatus.RESOLVED,), DefectStatus.CLOSED),
}


class Severity(str, enum.Enum):
    CRITICAL = 'CRITICAL'
    HIGH = 'HIGH'
    MEDIUM = 'MEDIUM'
    LOW = 'LOW'


SEVERITY_LABELS = {Severity.CRITICAL: 'Crítica', Severity.HIGH: 'Alta', Severity.MEDIUM: 'Media', Severity.LOW: 'Baja'}


class DetectionKind(str, enum.Enum):
    EXECUTION = 'EXECUTION'        # a run of a saved test (counts)
    EXPLORATION = 'EXPLORATION'    # a try in the workbench (did not count)
    MANUAL = 'MANUAL'              # reported by hand, without a run


DETECTION_LABELS = {DetectionKind.EXECUTION: 'En una ejecución (contó)',
                    DetectionKind.EXPLORATION: 'Explorando en el banco (no contó)', DetectionKind.MANUAL: 'A mano'}


@dataclasses.dataclass(frozen=True)
class Detection:
    """Where the defect was seen: enough to go back to it and to run the same test again."""
    kind: DetectionKind = DetectionKind.MANUAL
    execution_id: str | None = None          # a test execution (the run of a test)
    record_id: str | None = None             # an exploration record
    implementation_id: str | None = None     # the test that detected it (what «verificar» runs again)
    workflow_id: str | None = None           # the flow it was running in, if any
    environment_id: str | None = None
    at: dt.datetime | None = None

    def snapshot(self) -> dict:
        return {'kind': self.kind.value, 'execution_id': self.execution_id, 'record_id': self.record_id,
                'implementation_id': self.implementation_id, 'workflow_id': self.workflow_id,
                'environment_id': self.environment_id, 'at': self.at.isoformat() if self.at else None}

    @classmethod
    def from_snapshot(cls, data: dict | None) -> 'Detection':
        data = dict(data or {})
        at = data.get('at')
        return cls(kind=DetectionKind(data.get('kind') or 'MANUAL'), execution_id=data.get('execution_id'),
                   record_id=data.get('record_id'), implementation_id=data.get('implementation_id'),
                   workflow_id=data.get('workflow_id'), environment_id=data.get('environment_id'),
                   at=dt.datetime.fromisoformat(at) if isinstance(at, str) else at)


@dataclasses.dataclass(frozen=True)
class Verification:
    """One run of the detecting test to check a fix: it passed (the defect closes) or not (it is reopened)."""
    execution_id: str
    passed: bool
    at: dt.datetime
    by: str
    note: str = ''

    def snapshot(self) -> dict:
        return {'execution_id': self.execution_id, 'passed': self.passed, 'at': self.at.isoformat(), 'by': self.by,
                'note': self.note}

    @classmethod
    def from_snapshot(cls, data: dict) -> 'Verification':
        at = data['at']
        return cls(execution_id=data['execution_id'], passed=bool(data['passed']), by=data['by'],
                   at=dt.datetime.fromisoformat(at) if isinstance(at, str) else at, note=data.get('note') or '')


def clean_title(title: str | None) -> str:
    title = (title or '').strip()
    if not title:
        raise InvalidValue('El título del defecto es obligatorio')
    if len(title) > TITLE_MAX:
        raise InvalidValue(f'El título admite como máximo {TITLE_MAX} caracteres')
    return title


def clean_brief(brief: dict | None) -> dict:
    """The evidence frozen with the defect: an `ltw.failure/1` brief, or nothing for a defect reported by hand."""
    if not brief:
        return {}
    if not isinstance(brief, dict) or brief.get('format') != BRIEF_FORMAT:
        raise InvalidValue(f'La evidencia del defecto debe ser un informe {BRIEF_FORMAT}')
    return brief


@dataclasses.dataclass(frozen=True)
class Defect:
    id: str
    project_id: str
    title: str
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    code: str | None = None
    status: DefectStatus = DefectStatus.DETECTED
    severity: Severity = Severity.MEDIUM
    priority: Priority = Priority.MEDIUM
    description: str = ''
    failure_brief: dict = dataclasses.field(default_factory=dict)
    detection: Detection = dataclasses.field(default_factory=Detection)
    duplicate_of_id: str | None = None
    status_note: str = ''                    # why it was last moved (rejected because…, resolved in…)
    verifications: tuple[Verification, ...] = ()
    schema_ref: str = 'defect'
    schema_version: int = 1
    attributes: dict = dataclasses.field(default_factory=dict)
    tags: tuple[str, ...] = ()

    @property
    def is_open(self) -> bool:
        return self.status in OPEN

    def snapshot(self) -> dict:
        """What a version records: the content and its state; never who or when it was saved."""
        return {'code': self.code, 'title': self.title, 'status': self.status.value, 'severity': self.severity.value,
                'priority': self.priority.value, 'description': self.description, 'failure_brief': self.failure_brief,
                'detection': self.detection.snapshot(), 'duplicate_of_id': self.duplicate_of_id,
                'status_note': self.status_note, 'verifications': [v.snapshot() for v in self.verifications],
                'schema_ref': self.schema_ref, 'schema_version': self.schema_version, 'attributes': self.attributes,
                'tags': list(self.tags)}

    def _next(self, *, by: str, at: dt.datetime, **fields) -> 'Defect':
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'Defect':
        """New content (title, severity, priority, description, attributes, tags): a new version if anything moves."""
        allowed = {'title', 'severity', 'priority', 'description', 'attributes', 'tags'}
        unknown = set(fields) - allowed
        if unknown:
            raise InvalidValue('No se puede cambiar así: ' + ', '.join(sorted(unknown)))
        if 'title' in fields:
            fields['title'] = clean_title(fields['title'])
        return self._next(by=by, at=at, **fields)

    def moved(self, move: str, *, by: str, at: dt.datetime, note: str = '', verifiable: bool = True) -> 'Defect':
        """A person's move along the lifecycle. `verifiable`: the test that detected it is still there to run again."""
        if move not in MOVES:
            raise InvalidValue(f'Transición desconocida: {move}')
        sources, target = MOVES[move]
        if self.status not in sources:
            raise PreconditionFailed(f'Un defecto {STATUS_LABELS[self.status].lower()} no se puede {_VERBS[move]}')
        if move == 'reject' and not (note or '').strip():
            raise InvalidValue('Di por qué se rechaza el defecto')
        if move == 'close' and verifiable:
            raise PreconditionFailed('Este defecto se cierra verificándolo: ejecutando otra vez la prueba que lo detectó')
        if move == 'close' and not (note or '').strip():
            raise InvalidValue('Di cómo se comprobó que está corregido')
        return self._next(by=by, at=at, status=target, status_note=(note or '').strip(),
                          duplicate_of_id=None if move == 'reopen' else self.duplicate_of_id)

    def duplicate_of(self, original: 'Defect', *, by: str, at: dt.datetime, note: str = '') -> 'Defect':
        if original.id == self.id:
            raise InvalidValue('Un defecto no puede ser duplicado de sí mismo')
        if original.project_id != self.project_id:
            raise InvalidValue('El original debe ser un defecto del mismo proyecto')
        if original.status is DefectStatus.DUPLICATE:
            raise InvalidValue('Márcalo como duplicado del original, no de otro duplicado')
        if self.status not in (DefectStatus.DETECTED, DefectStatus.CONFIRMED):
            raise PreconditionFailed('Solo un defecto detectado o confirmado se marca como duplicado')
        return self._next(by=by, at=at, status=DefectStatus.DUPLICATE, duplicate_of_id=original.id,
                          status_note=(note or '').strip())

    def dispatched(self, *, by: str, at: dt.datetime, note: str = '') -> 'Defect':
        """Delivered to an external tracker (E6.4b): from detected or confirmed."""
        if self.status not in (DefectStatus.DETECTED, DefectStatus.CONFIRMED, DefectStatus.DISPATCHED):
            raise PreconditionFailed(f'Un defecto {STATUS_LABELS[self.status].lower()} no se entrega')
        return self._next(by=by, at=at, status=DefectStatus.DISPATCHED, status_note=note)

    def fixed_outside(self, *, by: str, at: dt.datetime, note: str) -> 'Defect':
        """The tracker says it is fixed: it waits for the verification in LTW."""
        if self.status is not DefectStatus.DISPATCHED:
            return self
        return self._next(by=by, at=at, status=DefectStatus.RESOLVED, status_note=note)

    def verified(self, verification: Verification) -> 'Defect':
        """A run of the detecting test after the fix: passing closes the defect, failing reopens it."""
        if self.status not in (DefectStatus.RESOLVED, DefectStatus.DISPATCHED, DefectStatus.CONFIRMED,
                               DefectStatus.DETECTED):
            raise PreconditionFailed('Solo se verifica un defecto abierto')
        target = DefectStatus.CLOSED if verification.passed else DefectStatus.CONFIRMED
        note = 'La verificación pasó' if verification.passed else 'La verificación falló: sigue abierto'
        return self._next(by=verification.by, at=verification.at, status=target, status_note=verification.note or note,
                          verifications=self.verifications + (verification,))


_VERBS = {'confirm': 'confirmar', 'reject': 'rechazar', 'resolve': 'marcar como corregido', 'reopen': 'reabrir', 'close': 'cerrar a mano'}
