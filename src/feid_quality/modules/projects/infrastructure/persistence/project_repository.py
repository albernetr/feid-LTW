"""SQL implementation of `ProjectRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, select, update

from feid_quality.platform.persistence.engine import to_change
from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus

from ...domain.codes import CodeCounter
from ...domain.project import Project, name_key
from .tables import ARTIFACT_CODE_COUNTERS, PROJECTS


class SqlProjectRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, project_id: str) -> Project | None:
        row = self._connection.execute(select(PROJECTS).where(PROJECTS.c.id == project_id)).mappings().first()
        return _to_project(row) if row else None

    def find_by_name(self, name: str) -> Project | None:
        row = self._connection.execute(
            select(PROJECTS).where(PROJECTS.c.name_key == name_key(name))).mappings().first()
        return _to_project(row) if row else None

    def list(self) -> list[Project]:
        rows = self._connection.execute(select(PROJECTS).order_by(PROJECTS.c.created_at.desc(), PROJECTS.c.id))
        return [_to_project(row) for row in rows.mappings()]

    def add(self, project: Project) -> None:
        self._connection.execute(insert(PROJECTS).values(**_to_row(project)))

    def update(self, project: Project) -> None:
        self._connection.execute(update(PROJECTS).where(PROJECTS.c.id == project.id).values(**_to_row(project)))

    def delete(self, project_id: str) -> None:
        self._connection.execute(delete(ARTIFACT_CODE_COUNTERS).where(ARTIFACT_CODE_COUNTERS.c.project_id == project_id))
        self._connection.execute(delete(PROJECTS).where(PROJECTS.c.id == project_id))

    def counters(self, project_id: str) -> list[CodeCounter]:
        rows = self._connection.execute(select(ARTIFACT_CODE_COUNTERS)
                                        .where(ARTIFACT_CODE_COUNTERS.c.project_id == project_id))
        return [_to_counter(row) for row in rows.mappings()]

    def counter(self, project_id: str, artifact_type: ArtifactType) -> CodeCounter | None:
        """Read to hand out codes or change it: two can never be given the same."""
        row = self._connection.execute(to_change(select(ARTIFACT_CODE_COUNTERS).where(
            ARTIFACT_CODE_COUNTERS.c.project_id == project_id,
            ARTIFACT_CODE_COUNTERS.c.artifact_type == artifact_type.value), ARTIFACT_CODE_COUNTERS)).mappings().first()
        return _to_counter(row) if row else None

    def save_counter(self, counter: CodeCounter) -> None:
        values = {'prefix': counter.prefix, 'next_value': counter.next_value}
        changed = self._connection.execute(update(ARTIFACT_CODE_COUNTERS).where(
            ARTIFACT_CODE_COUNTERS.c.project_id == counter.project_id,
            ARTIFACT_CODE_COUNTERS.c.artifact_type == counter.artifact_type.value).values(**values)).rowcount
        if not changed:
            self._connection.execute(insert(ARTIFACT_CODE_COUNTERS).values(
                project_id=counter.project_id, artifact_type=counter.artifact_type.value, **values))


def _to_row(project: Project) -> dict:
    return {'id': project.id, 'name': project.name, 'name_key': name_key(project.name),
            'description': project.description, 'lifecycle_status': project.lifecycle_status.value,
            'settings': project.settings, 'version': project.version, 'created_by': project.created_by,
            'created_at': project.created_at, 'updated_by': project.updated_by, 'updated_at': project.updated_at}


def _to_project(row) -> Project:
    return Project(id=row['id'], name=row['name'], description=row['description'] or '',
                   lifecycle_status=LifecycleStatus(row['lifecycle_status']), settings=row['settings'] or {},
                   version=row['version'], created_by=row['created_by'], created_at=row['created_at'],
                   updated_by=row['updated_by'], updated_at=row['updated_at'])


def _to_counter(row) -> CodeCounter:
    return CodeCounter(project_id=row['project_id'], artifact_type=ArtifactType(row['artifact_type']),
                       prefix=row['prefix'], next_value=row['next_value'])
