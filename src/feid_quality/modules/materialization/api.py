"""Public facade of `materialization`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import implementations as _implementations
from .application.implementations import implementation_id_for, is_own
from .domain.assertions import ASSERTION_TYPES, EXTRACTION_SOURCES, JSON_TYPES, assertion_problem, extraction_problem
from .domain.ui_steps import LOCATOR_KINDS, STEP_ACTIONS, ui_steps_problems
from .domain.implementation import (
    EPHEMERAL_ATTRIBUTES, HTTP_METHODS, PROOF_KEYS, ImplementationStep, StepKind, TestImplementation, clean_technical)
from .infrastructure.persistence.implementation_repository import SqlImplementationRepository

__all__ = [
    'TestImplementation', 'ImplementationStep', 'StepKind', 'HTTP_METHODS', 'PROOF_KEYS', 'EPHEMERAL_ATTRIBUTES',
    'clean_technical', 'ASSERTION_TYPES', 'JSON_TYPES', 'EXTRACTION_SOURCES', 'assertion_problem',
    'extraction_problem', 'implementation_id_for', 'is_own', 'get_implementation', 'implementations_of',
    'list_implementations', 'save_for_specification', 'create_implementation', 'update_implementation',
    'delete_implementation', 'release_specification', 'delete_for_project', 'migrate_implementation',
    'STEP_ACTIONS', 'LOCATOR_KINDS', 'ui_steps_problems',
]


def get_implementation(connection: Connection, implementation_id: str) -> TestImplementation | None:
    return SqlImplementationRepository(connection).get(implementation_id)


def implementations_of(connection: Connection, specification_id: str) -> list[TestImplementation]:
    return SqlImplementationRepository(connection).for_specification(specification_id)


def list_implementations(connection: Connection, project_id: str) -> list[TestImplementation]:
    return SqlImplementationRepository(connection).list(project_id)


def save_for_specification(connection: Connection, **fields):
    return _implementations.save_for_specification(SqlImplementationRepository(connection), **fields)


def create_implementation(connection: Connection, **fields) -> TestImplementation:
    return _implementations.create(SqlImplementationRepository(connection), **fields)


def update_implementation(connection: Connection, implementation_id: str, **fields):
    return _implementations.update(SqlImplementationRepository(connection), implementation_id, **fields)


def delete_implementation(connection: Connection, implementation_id: str) -> TestImplementation:
    return _implementations.delete(SqlImplementationRepository(connection), implementation_id)


def release_specification(connection: Connection, specification_id: str, **fields):
    return _implementations.release_specification(SqlImplementationRepository(connection), specification_id,
                                                  **fields)


def delete_for_project(connection: Connection, project_id: str) -> list[TestImplementation]:
    return _implementations.delete_for_project(SqlImplementationRepository(connection), project_id)


def migrate_implementation(connection: Connection, implementation: TestImplementation) -> str:
    return _implementations.migrate(SqlImplementationRepository(connection), implementation)
