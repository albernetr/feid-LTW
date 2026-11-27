"""Public facade of `requirements`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import requirements as _requirements
from .application.requirements import NextCode
from .domain import schemas
from .domain.requirement import (
    FREE_STATUSES, AcceptanceCriterion, CriterionFormat, Requirement, RequirementType)
from .infrastructure.persistence.requirement_repository import SqlRequirementRepository

__all__ = [
    'Requirement', 'AcceptanceCriterion', 'CriterionFormat', 'RequirementType', 'FREE_STATUSES', 'NextCode',
    'schemas', 'get_requirement', 'list_requirements', 'code_owner', 'create_requirement', 'update_requirement',
    'transition_requirement', 'approve_requirement', 'archive_requirement', 'delete_requirement',
    'number_uncoded', 'migrate_requirement',
]


def get_requirement(connection: Connection, requirement_id: str) -> Requirement | None:
    return SqlRequirementRepository(connection).get(requirement_id)


def list_requirements(connection: Connection, project_id: str) -> list[Requirement]:
    """Newest first."""
    return SqlRequirementRepository(connection).list(project_id)


def code_owner(connection: Connection, project_id: str, code: str) -> str | None:
    return SqlRequirementRepository(connection).code_owner(project_id, code)


def create_requirement(connection: Connection, next_code: NextCode, **fields) -> Requirement:
    return _requirements.create(SqlRequirementRepository(connection), next_code, **fields)


def update_requirement(connection: Connection, next_code: NextCode, requirement_id: str, **fields) -> Requirement:
    return _requirements.update(SqlRequirementRepository(connection), next_code, requirement_id, **fields)


def transition_requirement(connection: Connection, requirement_id: str, status, **fields) -> Requirement:
    return _requirements.transition(SqlRequirementRepository(connection), requirement_id, status, **fields)


def approve_requirement(connection: Connection, requirement_id: str, **fields) -> Requirement:
    return _requirements.approve(SqlRequirementRepository(connection), requirement_id, **fields)


def archive_requirement(connection: Connection, requirement_id: str, **fields) -> Requirement:
    return _requirements.archive(SqlRequirementRepository(connection), requirement_id, **fields)


def delete_requirement(connection: Connection, requirement_id: str) -> Requirement:
    return _requirements.delete(SqlRequirementRepository(connection), requirement_id)


def number_uncoded(connection: Connection, project_id: str, artifact_type, next_code: NextCode) -> list[Requirement]:
    return _requirements.number_uncoded(SqlRequirementRepository(connection), project_id, artifact_type, next_code)


def migrate_requirement(connection: Connection, requirement: Requirement) -> str:
    return _requirements.migrate(SqlRequirementRepository(connection), requirement)
