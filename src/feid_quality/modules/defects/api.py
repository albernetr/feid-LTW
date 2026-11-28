"""Public facade of `defects`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import defects as _defects
from .domain.defect import (
    BRIEF_FORMAT, FINISHED, MOVES, OPEN, Defect, DefectStatus, Detection, DetectionKind, Severity, Verification)
from .infrastructure.persistence.defect_repository import SqlDefectRepository

__all__ = [
    'BRIEF_FORMAT', 'FINISHED', 'MOVES', 'OPEN', 'Defect', 'DefectStatus', 'Detection', 'DetectionKind', 'Severity',
    'Verification', 'report', 'get', 'find', 'open_for_test', 'update', 'move', 'mark_duplicate',
    'record_verification', 'delete_for_project',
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


def record_verification(connection: Connection, defect_id: str, **fields) -> tuple[Defect, Defect]:
    return _defects.record_verification(SqlDefectRepository(connection), defect_id, **fields)


def delete_for_project(connection: Connection, project_id: str) -> int:
    return _defects.delete_for_project(SqlDefectRepository(connection), project_id)
