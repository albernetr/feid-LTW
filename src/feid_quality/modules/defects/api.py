"""Public facade of `defects`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import defects as _defects
from .domain.defect import (
    BRIEF_FORMAT, DETECTION_LABELS, FINISHED, MOVES, OPEN, PRIORITY_LABELS, SEVERITY_LABELS, STATUS_LABELS, Defect,
    DefectStatus, Detection, DetectionKind, Severity, Verification)
from .domain.dispatch import DefectDispatch, DispatchStatus, ExternalCategory, content as dispatch_content, shown_attributes
from .infrastructure.persistence.defect_repository import SqlDefectRepository

__all__ = [
    'DETECTION_LABELS', 'PRIORITY_LABELS', 'SEVERITY_LABELS', 'STATUS_LABELS', 'shown_attributes',
    'BRIEF_FORMAT', 'FINISHED', 'MOVES', 'OPEN', 'Defect', 'DefectStatus', 'Detection', 'DetectionKind', 'Severity',
    'Verification', 'report', 'get', 'find', 'open_for_test', 'update', 'move', 'mark_duplicate',
    'detecting_test', 'record_verification', 'delete_for_project', 'DefectDispatch', 'DispatchStatus', 'ExternalCategory',
    'dispatch_content', 'dispatches', 'current_dispatch', 'record_dispatch', 'record_sync',
]


def report(connection: Connection, **fields) -> Defect:
    return _defects.report(SqlDefectRepository(connection), **fields)


def get(connection: Connection, defect_id: str, project_id: str) -> Defect:
    return _defects.get(SqlDefectRepository(connection), defect_id, project_id)


def find(connection: Connection, project_id: str, **filters) -> list[Defect]:
    return _defects.find(SqlDefectRepository(connection), project_id, **filters)


def open_for_test(connection: Connection, project_id: str, implementation_id: str) -> list[Defect]:
    return _defects.open_for_test(SqlDefectRepository(connection), project_id, implementation_id)


def update(connection: Connection, defect_id: str, **fields) -> tuple[Defect, Defect]:
    return _defects.update(SqlDefectRepository(connection), defect_id, **fields)


def move(connection: Connection, defect_id: str, move: str, **fields) -> tuple[Defect, Defect]:
    return _defects.move(SqlDefectRepository(connection), defect_id, move, **fields)


def mark_duplicate(connection: Connection, defect_id: str, original_id: str, **fields) -> tuple[Defect, Defect]:
    return _defects.mark_duplicate(SqlDefectRepository(connection), defect_id, original_id, **fields)


def detecting_test(defect: Defect) -> str:
    return _defects.detecting_test(defect)


def record_verification(connection: Connection, defect_id: str, **fields) -> tuple[Defect, Defect]:
    return _defects.record_verification(SqlDefectRepository(connection), defect_id, **fields)


def delete_for_project(connection: Connection, project_id: str) -> int:
    return _defects.delete_for_project(SqlDefectRepository(connection), project_id)


def dispatches(connection: Connection, defect_id: str, project_id: str) -> list[DefectDispatch]:
    return _defects.dispatches(SqlDefectRepository(connection), defect_id, project_id)


def current_dispatch(connection: Connection, defect_id: str) -> DefectDispatch | None:
    return _defects.current_dispatch(SqlDefectRepository(connection), defect_id)


def record_dispatch(connection: Connection, defect_id: str, **fields) -> tuple[Defect, Defect]:
    return _defects.record_dispatch(SqlDefectRepository(connection), defect_id, **fields)


def record_sync(connection: Connection, defect_id: str, **fields) -> tuple[Defect, Defect]:
    return _defects.record_sync(SqlDefectRepository(connection), defect_id, **fields)
