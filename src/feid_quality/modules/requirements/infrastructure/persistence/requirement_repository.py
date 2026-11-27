"""SQL implementation of `RequirementRepository`, bound to the connection of the current unit of work. A
requirement is stored with its criteria as one aggregate: saving rewrites its criteria rows."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import Connection, delete, func, insert, select, update

from feid_quality.shared_kernel.artifacts import LifecycleStatus, Priority

from ...domain.requirement import AcceptanceCriterion, CriterionFormat, Requirement, RequirementType
from .tables import ACCEPTANCE_CRITERIA, REQUIREMENTS

R, C = REQUIREMENTS.c, ACCEPTANCE_CRITERIA.c


class SqlRequirementRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, requirement_id: str) -> Requirement | None:
        rows = self._connection.execute(select(REQUIREMENTS).where(R.id == requirement_id)).mappings().all()
        found = self._assemble(rows)
        return found[0] if found else None

    def list(self, project_id: str) -> list[Requirement]:
        """Newest first, the order the v1 always showed."""
        rows = self._connection.execute(select(REQUIREMENTS).where(R.project_id == project_id)
                                        .order_by(R.created_at.desc(), R.id)).mappings().all()
        return self._assemble(rows)

    def code_owner(self, project_id: str, code: str) -> str | None:
        """Id of the requirement or criterion of the project that already carries `code`."""
        owner = self._connection.execute(select(R.id).where(R.project_id == project_id, R.code == code)).scalar()
        if owner:
            return owner
        return self._connection.execute(select(C.id).join(REQUIREMENTS, R.id == C.requirement_id)
                                        .where(R.project_id == project_id, C.code == code)).scalar()

    def count_with_schema(self, schema_ref: str, schema_version: int) -> int:
        return self._connection.execute(select(func.count()).where(
            R.schema_ref == schema_ref, R.schema_version == schema_version)).scalar() or 0

    def count_children(self, requirement_id: str) -> int:
        return self._connection.execute(select(func.count()).where(R.parent_id == requirement_id)).scalar() or 0

    def criteria_in_use(self, criterion_ids: list[str]) -> set[str]:
        if not criterion_ids:
            return set()
        return set(self._connection.execute(select(C.id).where(C.id.in_(criterion_ids))).scalars())

    def add(self, requirement: Requirement) -> None:
        self._connection.execute(insert(REQUIREMENTS).values(**_row(requirement)))
        self._write_criteria(requirement)

    def update(self, requirement: Requirement) -> None:
        self._connection.execute(update(REQUIREMENTS).where(R.id == requirement.id).values(**_row(requirement)))
        self._connection.execute(delete(ACCEPTANCE_CRITERIA).where(C.requirement_id == requirement.id))
        self._write_criteria(requirement)

    def delete(self, requirement_id: str) -> None:
        self._connection.execute(delete(ACCEPTANCE_CRITERIA).where(C.requirement_id == requirement_id))
        self._connection.execute(delete(REQUIREMENTS).where(R.id == requirement_id))

    def _write_criteria(self, requirement: Requirement) -> None:
        if requirement.criteria:
            self._connection.execute(insert(ACCEPTANCE_CRITERIA), [
                {'id': c.id, 'requirement_id': requirement.id, 'code': c.code, 'position': c.position,
                 'text': c.text, 'format': c.format.value, 'attributes': c.attributes}
                for c in requirement.criteria])

    def _assemble(self, rows) -> list[Requirement]:
        if not rows:
            return []
        ids = [r['id'] for r in rows]
        criteria = defaultdict(list)
        for start in range(0, len(ids), 500):   # stay below the bound-parameter limits of every dialect
            query = select(ACCEPTANCE_CRITERIA).where(C.requirement_id.in_(ids[start:start + 500])) \
                .order_by(C.requirement_id, C.position)
            for c in self._connection.execute(query).mappings():
                criteria[c['requirement_id']].append(AcceptanceCriterion(
                    id=c['id'], position=c['position'], text=c['text'], format=CriterionFormat(c['format']),
                    attributes=c['attributes'] or {}, code=c['code']))
        return [_requirement(r, tuple(criteria[r['id']])) for r in rows]


def _row(r: Requirement) -> dict:
    return {'id': r.id, 'project_id': r.project_id, 'code': r.code, 'title': r.title, 'description': r.description,
            'lifecycle_status': r.lifecycle_status.value, 'version': r.version,
            'requirement_type': r.requirement_type.value, 'priority': r.priority.value, 'parent_id': r.parent_id,
            'level': r.level, 'feature_id': r.feature_id, 'schema_ref': r.schema_ref,
            'schema_version': r.schema_version, 'attributes': r.attributes, 'tags': list(r.tags),
            'external_refs': list(r.external_refs), 'created_by': r.created_by, 'created_at': r.created_at,
            'updated_by': r.updated_by, 'updated_at': r.updated_at}


def _requirement(row, criteria) -> Requirement:
    return Requirement(
        id=row['id'], project_id=row['project_id'], code=row['code'], title=row['title'],
        description=row['description'] or '', lifecycle_status=LifecycleStatus(row['lifecycle_status']),
        version=row['version'], requirement_type=RequirementType(row['requirement_type']),
        priority=Priority(row['priority']), parent_id=row['parent_id'], level=row['level'],
        feature_id=row['feature_id'], schema_ref=row['schema_ref'], schema_version=row['schema_version'],
        attributes=row['attributes'] or {}, tags=tuple(row['tags'] or ()),
        external_refs=tuple(row['external_refs'] or ()), criteria=criteria, created_by=row['created_by'],
        created_at=row['created_at'], updated_by=row['updated_by'], updated_at=row['updated_at'])
