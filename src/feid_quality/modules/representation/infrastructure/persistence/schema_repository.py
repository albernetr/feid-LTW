"""SQL implementation of `SchemaRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, or_, select, update

from feid_quality.shared_kernel.artifacts import ArtifactType

from ...domain.fields import FieldDefinition
from ...domain.schema import FieldSchema, SchemaStatus
from .tables import FIELD_SCHEMAS

S = FIELD_SCHEMAS.c


class SqlSchemaRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def _visible(self, project_id: str | None):
        """Global schemas plus, with a project, that project's own."""
        if project_id is None:
            return S.project_id.is_(None)
        return or_(S.project_id.is_(None), S.project_id == project_id)

    def get(self, schema_id: str) -> FieldSchema | None:
        row = self._connection.execute(select(FIELD_SCHEMAS).where(S.id == schema_id)).mappings().first()
        return _schema(row) if row else None

    def version(self, project_id: str | None, key: str, version: int | None = None) -> FieldSchema | None:
        """A version of a schema the project sees; without `version`, the latest one."""
        query = select(FIELD_SCHEMAS).where(self._visible(project_id), S.key == key)
        query = query.where(S.version == version) if version is not None else query.order_by(S.version.desc())
        row = self._connection.execute(query).mappings().first()
        return _schema(row) if row else None

    def versions(self, project_id: str | None, key: str) -> list[FieldSchema]:
        rows = self._connection.execute(select(FIELD_SCHEMAS).where(self._visible(project_id), S.key == key)
                                        .order_by(S.version)).mappings()
        return [_schema(r) for r in rows]

    def latest(self, project_id: str | None, artifact_type: ArtifactType | None = None) -> list[FieldSchema]:
        """The latest version of every schema the project sees, builtin first, then by name."""
        query = select(FIELD_SCHEMAS).where(self._visible(project_id))
        if artifact_type is not None:
            query = query.where(S.artifact_type == artifact_type.value)
        latest = {}
        for row in self._connection.execute(query).mappings():
            schema = _schema(row)
            if schema.key not in latest or schema.version > latest[schema.key].version:
                latest[schema.key] = schema
        return sorted(latest.values(), key=lambda s: (not s.is_builtin, s.name.casefold()))

    def key_taken(self, key: str) -> bool:
        return self._connection.execute(select(S.id).where(S.key == key).limit(1)).first() is not None

    def add(self, schema: FieldSchema) -> None:
        self._connection.execute(insert(FIELD_SCHEMAS).values(**_row(schema)))

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(FIELD_SCHEMAS).where(S.project_id == project_id)).rowcount

    def update(self, schema: FieldSchema) -> None:
        self._connection.execute(update(FIELD_SCHEMAS).where(S.id == schema.id).values(**_row(schema)))


def _row(s: FieldSchema) -> dict:
    return {'id': s.id, 'project_id': s.project_id, 'artifact_type': s.artifact_type.value, 'key': s.key,
            'version': s.version, 'name': s.name, 'description': s.description, 'status': s.status.value,
            'is_builtin': s.is_builtin, 'cloned_from': s.cloned_from,
            'definition': {'fields': [f.to_dict() for f in s.fields]}, 'capture_layout': s.capture_layout,
            'created_by': s.created_by, 'created_at': s.created_at, 'updated_by': s.updated_by,
            'updated_at': s.updated_at}


def _schema(row) -> FieldSchema:
    return FieldSchema(
        id=row['id'], key=row['key'], version=row['version'], name=row['name'],
        artifact_type=ArtifactType(row['artifact_type']), status=SchemaStatus(row['status']),
        fields=tuple(FieldDefinition.from_dict(f) for f in (row['definition'] or {}).get('fields', [])),
        created_by=row['created_by'], created_at=row['created_at'], updated_by=row['updated_by'],
        updated_at=row['updated_at'], project_id=row['project_id'], description=row['description'] or '',
        is_builtin=bool(row['is_builtin']), cloned_from=row['cloned_from'], capture_layout=row['capture_layout'])
