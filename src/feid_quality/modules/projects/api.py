"""Public facade of `projects`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from feid_quality.shared_kernel.artifacts import ArtifactType

from .application import features as _features
from .application import projects as _projects
from .domain.codes import CODED_TYPES, CodeCounter, format_code
from .domain.feature import Feature
from .domain.project import Project
from .infrastructure.persistence.feature_repository import SqlFeatureRepository
from .infrastructure.persistence.project_repository import SqlProjectRepository

__all__ = [
    'Project', 'CodeCounter', 'CODED_TYPES', 'format_code', 'get_project', 'find_project', 'list_projects',
    'code_counters', 'create_project', 'update_project', 'archive_project', 'restore_project', 'delete_project',
    'configure_codes', 'next_codes', 'migrate_project', 'Feature', 'get_feature', 'find_feature', 'list_features',
    'create_feature', 'update_feature', 'delete_feature', 'delete_features_for_project',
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


# --------------------------------------------------------------------------- features (CR-12)

def get_feature(connection: Connection, feature_id: str) -> Feature | None:
    return SqlFeatureRepository(connection).get(feature_id)


def find_feature(connection: Connection, project_id: str, name: str) -> Feature | None:
    """By name, ignoring capitalization."""
    return SqlFeatureRepository(connection).find_by_name(project_id, name)


def list_features(connection: Connection, project_id: str | None = None) -> list[Feature]:
    """Newest first; without a project, all of them."""
    return SqlFeatureRepository(connection).list(project_id)


def create_feature(connection: Connection, **fields) -> Feature:
    return _features.create(SqlFeatureRepository(connection), **fields)


def update_feature(connection: Connection, feature_id: str, **fields) -> Feature:
    return _features.update(SqlFeatureRepository(connection), feature_id, **fields)


def delete_feature(connection: Connection, feature_id: str, *, project_id: str) -> Feature:
    return _features.delete(SqlFeatureRepository(connection), feature_id, project_id=project_id)


def delete_features_for_project(connection: Connection, project_id: str) -> int:
    return SqlFeatureRepository(connection).delete_for_project(project_id)


# --------------------------------------------------------------------------- records moved from the v1

from feid_quality.shared_kernel import records as _shared_records  # noqa: E402
from .domain.records import Sequence  # noqa: E402,F401
from .infrastructure.persistence import record_repositories as _record_repos  # noqa: E402


def get_sequence(connection: Connection, record_id: str) -> Sequence | None:
    return _record_repos.sequences(connection).get(record_id)


def list_sequences(connection: Connection, project_id: str | None = None) -> list[Sequence]:
    """Newest first; without a project, all of them."""
    return _record_repos.sequences(connection).list(project_id)


def create_sequence(connection: Connection, **fields) -> Sequence:
    return _shared_records.create(_record_repos.sequences(connection), Sequence, **fields)


def update_sequence(connection: Connection, record_id: str, **fields) -> Sequence:
    return _shared_records.change(_record_repos.sequences(connection), record_id, **fields)


def delete_sequence(connection: Connection, record_id: str) -> Sequence:
    return _shared_records.remove(_record_repos.sequences(connection), record_id)


def delete_sequences_for_project(connection: Connection, project_id: str) -> int:
    return _record_repos.sequences(connection).delete_for_project(project_id)
