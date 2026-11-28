"""SQL repository of defects."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, select, update

from feid_quality.shared_kernel.artifacts import Priority

from ...domain.defect import Defect, DefectStatus, Detection, DetectionKind, Severity, Verification
from ...domain.dispatch import DefectDispatch, DispatchStatus
from .tables import DEFECT_DISPATCHES, DEFECTS

D, X = DEFECTS.c, DEFECT_DISPATCHES.c
_DISPATCH_FIELDS = ('id', 'defect_id', 'connector_id', 'target', 'external_id', 'external_url', 'external_status',
                    'external_category', 'linked', 'error', 'dispatched_by', 'dispatched_at', 'last_synced_at')
_PLAIN = ('id', 'project_id', 'code', 'title', 'description', 'status_note', 'version', 'failure_brief',
          'duplicate_of_id', 'schema_ref', 'schema_version', 'attributes', 'created_by', 'created_at', 'updated_by',
          'updated_at')


class SqlDefectRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, defect_id: str) -> Defect | None:
        row = self._connection.execute(select(DEFECTS).where(D.id == defect_id)).mappings().first()
        return _defect(row) if row else None

    def find(self, project_id: str, *, statuses=None, implementation_id: str | None = None) -> list[Defect]:
        """Newest first."""
        query = select(DEFECTS).where(D.project_id == project_id).order_by(D.created_at.desc(), D.id)
        if statuses:
            query = query.where(D.status.in_([s.value for s in statuses]))
        if implementation_id:
            query = query.where(D.detected_by_implementation_id == implementation_id)
        return [_defect(r) for r in self._connection.execute(query).mappings()]

    def code_taken(self, project_id: str, code: str) -> bool:
        query = select(D.id).where(D.project_id == project_id, D.code == code)
        return self._connection.execute(query).first() is not None

    def add(self, defect: Defect) -> None:
        self._connection.execute(insert(DEFECTS).values(**_row(defect)))

    def update(self, defect: Defect) -> None:
        self._connection.execute(update(DEFECTS).where(D.id == defect.id).values(**_row(defect)))

    def delete_for_project(self, project_id: str) -> int:
        found = self.find(project_id)
        # duplicates point to their original: unlink them first so the rows can go in any order
        self._connection.execute(update(DEFECTS).where(D.project_id == project_id).values(duplicate_of_id=None))
        ids = [d.id for d in found]
        if ids:
            self._connection.execute(delete(DEFECT_DISPATCHES).where(X.defect_id.in_(ids)))
        self._connection.execute(delete(DEFECTS).where(D.project_id == project_id))
        return len(found)


    # dispatches
    def dispatches(self, defect_id: str) -> list[DefectDispatch]:
        """Oldest first: the last one is the current delivery."""
        query = select(DEFECT_DISPATCHES).where(X.defect_id == defect_id).order_by(X.dispatched_at, X.id)
        return [_dispatch(r) for r in self._connection.execute(query).mappings()]

    def save_dispatch(self, dispatch: DefectDispatch) -> None:
        values = {name: getattr(dispatch, name) for name in _DISPATCH_FIELDS}
        values['status'] = dispatch.status.value
        exists = self._connection.execute(select(X.id).where(X.id == dispatch.id)).first()
        if exists:
            self._connection.execute(update(DEFECT_DISPATCHES).where(X.id == dispatch.id).values(**values))
        else:
            self._connection.execute(insert(DEFECT_DISPATCHES).values(**values))


def _dispatch(row) -> DefectDispatch:
    values = {name: row[name] for name in _DISPATCH_FIELDS}
    values.update(status=DispatchStatus(row['status']), linked=bool(row['linked']), error=row['error'] or '',
                  external_status=row['external_status'] or '', external_category=row['external_category'] or '')
    return DefectDispatch(**values)


def _row(d: Defect) -> dict:
    values = {name: getattr(d, name) for name in _PLAIN}
    detection = d.detection
    values.update(status=d.status.value, severity=d.severity.value, priority=d.priority.value, tags=list(d.tags),
                  verifications=[v.snapshot() for v in d.verifications], detection_kind=detection.kind.value,
                  detected_in_execution_id=detection.execution_id, detected_in_record_id=detection.record_id,
                  detected_by_implementation_id=detection.implementation_id,
                  detected_in_workflow_id=detection.workflow_id, detected_environment_id=detection.environment_id,
                  detected_at=detection.at)
    return values


def _defect(row) -> Defect:
    values = {name: row[name] for name in _PLAIN}
    values.update(status=DefectStatus(row['status']), severity=Severity(row['severity']),
                  priority=Priority(row['priority']), tags=tuple(row['tags'] or ()),
                  failure_brief=row['failure_brief'] or {}, attributes=row['attributes'] or {},
                  description=row['description'] or '', status_note=row['status_note'] or '',
                  verifications=tuple(Verification.from_snapshot(v) for v in row['verifications'] or ()),
                  detection=Detection(kind=DetectionKind(row['detection_kind']),
                                      execution_id=row['detected_in_execution_id'],
                                      record_id=row['detected_in_record_id'],
                                      implementation_id=row['detected_by_implementation_id'],
                                      workflow_id=row['detected_in_workflow_id'],
                                      environment_id=row['detected_environment_id'], at=row['detected_at']))
    return Defect(**values)
