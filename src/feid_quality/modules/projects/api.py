"""Public facade of `projects`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from feid_quality.shared_kernel.artifacts import ArtifactType

from .application import projects as _projects
from .domain.codes import CODED_TYPES, CodeCounter, format_code
from .domain.project import Project
from .infrastructure.persistence.project_repository import SqlProjectRepository

__all__ = [
    'Project', 'CodeCounter', 'CODED_TYPES', 'format_code', 'get_project', 'find_project', 'list_projects',
    'code_counters', 'create_project', 'update_project', 'archive_project', 'restore_project', 'delete_project',
    'configure_codes', 'next_codes', 'migrate_project',
]


def get_project(connection: Connection, project_id: str) -> Project | None:
    return SqlProjectRepository(connection).get(project_id)


def find_project(connection: Connection, name: str) -> Project | None:
    """By name, ignoring capitalization."""
    return SqlProjectRepository(connection).find_by_name(name)


def list_projects(connection: Connection) -> list[Project]:
    """Newest first."""
    return SqlProjectRepository(connection).list()


def code_counters(connection: Connection, project_id: str) -> list[CodeCounter]:
    return SqlProjectRepository(connection).counters(project_id)


def create_project(connection: Connection, **fields) -> Project:
    return _projects.create(SqlProjectRepository(connection), **fields)


def update_project(connection: Connection, project_id: str, **fields) -> Project:
    return _projects.update(SqlProjectRepository(connection), project_id, **fields)


def archive_project(connection: Connection, project_id: str, *, by: str, at: dt.datetime) -> Project:
    return _projects.archive(SqlProjectRepository(connection), project_id, by=by, at=at)


def restore_project(connection: Connection, project_id: str, *, by: str, at: dt.datetime) -> Project:
    return _projects.restore(SqlProjectRepository(connection), project_id, by=by, at=at)


def delete_project(connection: Connection, project_id: str) -> Project:
    return _projects.delete(SqlProjectRepository(connection), project_id)


def configure_codes(connection: Connection, project_id: str, artifact_type: ArtifactType, prefix: str, *,
                    reserve: int = 0) -> tuple[CodeCounter, list[str]]:
    return _projects.configure_codes(SqlProjectRepository(connection), project_id, artifact_type, prefix,
                                     reserve=reserve)


def next_codes(connection: Connection, project_id: str, artifact_type: ArtifactType, count: int = 1) -> list[str]:
    return _projects.next_codes(SqlProjectRepository(connection), project_id, artifact_type, count)


def migrate_project(connection: Connection, project: Project, counters: list[CodeCounter]) -> str:
    return _projects.migrate(SqlProjectRepository(connection), project, counters)
