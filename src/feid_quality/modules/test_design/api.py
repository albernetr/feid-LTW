"""Public facade of `test_design`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import specifications as _specifications
from .application.specifications import NextCode
from .domain.specification import FREE_STATUSES, Source, TestSpecification, TestStep, TestType
from .infrastructure.persistence.specification_repository import SqlSpecificationRepository

__all__ = [
    'put_specification',
    'TestSpecification', 'TestStep', 'TestType', 'Source', 'FREE_STATUSES', 'NextCode', 'get_specification',
    'list_specifications', 'code_owner', 'count_with_schema', 'create_specification', 'update_specification',
    'transition_specification', 'approve_specification', 'archive_specification', 'delete_specification',
    'number_uncoded', 'migrate_specification',
]


def get_specification(connection: Connection, specification_id: str) -> TestSpecification | None:
    return SqlSpecificationRepository(connection).get(specification_id)


def list_specifications(connection: Connection, project_id: str) -> list[TestSpecification]:
    """Newest first."""
    return SqlSpecificationRepository(connection).list(project_id)


def code_owner(connection: Connection, project_id: str, code: str) -> str | None:
    return SqlSpecificationRepository(connection).code_owner(project_id, code)


def count_with_schema(connection: Connection, schema_ref: str, schema_version: int) -> int:
    """How many specifications were captured with that schema version."""
    return SqlSpecificationRepository(connection).count_with_schema(schema_ref, schema_version)


def create_specification(connection: Connection, next_code: NextCode, **fields) -> TestSpecification:
    return _specifications.create(SqlSpecificationRepository(connection), next_code, **fields)


def update_specification(connection: Connection, specification_id: str, **fields) -> TestSpecification:
    return _specifications.update(SqlSpecificationRepository(connection), specification_id, **fields)


def transition_specification(connection: Connection, specification_id: str, status, **fields) -> TestSpecification:
    return _specifications.transition(SqlSpecificationRepository(connection), specification_id, status, **fields)


def approve_specification(connection: Connection, specification_id: str, **fields) -> TestSpecification:
    return _specifications.approve(SqlSpecificationRepository(connection), specification_id, **fields)


def archive_specification(connection: Connection, specification_id: str, **fields) -> TestSpecification:
    return _specifications.archive(SqlSpecificationRepository(connection), specification_id, **fields)


def delete_specification(connection: Connection, specification_id: str) -> TestSpecification:
    return _specifications.delete(SqlSpecificationRepository(connection), specification_id)


def number_uncoded(connection: Connection, project_id: str, next_code: NextCode) -> list[TestSpecification]:
    return _specifications.number_uncoded(SqlSpecificationRepository(connection), project_id, next_code)


def put_specification(connection: Connection, specification: TestSpecification) -> TestSpecification:
    return _specifications.put(SqlSpecificationRepository(connection), specification)


def migrate_specification(connection: Connection, specification: TestSpecification) -> str:
    return _specifications.migrate(SqlSpecificationRepository(connection), specification)


# --------------------------------------------------------------------------- suites (E6.3c-1)
from .application import suites as _suites  # noqa: E402
from .domain.suite import MemberType, SuitePolicy, TestSuite, TestSuiteItem  # noqa: E402
from .domain.suite import clean_members as clean_suite_members  # noqa: E402
from .infrastructure.persistence.suite_repository import SqlSuiteRepository  # noqa: E402

__all__ += ['put_suite', 'TestSuite', 'TestSuiteItem', 'MemberType', 'SuitePolicy', 'get_suite', 'list_suites', 'suites_with',
            'create_suite', 'update_suite', 'delete_suite', 'delete_suites_for_project', 'migrate_suite',
            'clean_suite_members']


def get_suite(connection: Connection, suite_id: str) -> TestSuite | None:
    return SqlSuiteRepository(connection).get(suite_id)


def list_suites(connection: Connection, project_id: str) -> list[TestSuite]:
    """Newest first."""
    return SqlSuiteRepository(connection).list(project_id)


def suites_with(connection: Connection, member_id: str) -> list[str]:
    """Ids of the suites that have this workflow or implementation as a member."""
    return SqlSuiteRepository(connection).with_member(member_id)


def create_suite(connection: Connection, **fields) -> TestSuite:
    return _suites.create(SqlSuiteRepository(connection), **fields)


def update_suite(connection: Connection, suite_id: str, **fields):
    return _suites.update(SqlSuiteRepository(connection), suite_id, **fields)


def delete_suite(connection: Connection, suite_id: str) -> TestSuite:
    return _suites.delete(SqlSuiteRepository(connection), suite_id)


def delete_suites_for_project(connection: Connection, project_id: str) -> list[TestSuite]:
    return _suites.delete_for_project(SqlSuiteRepository(connection), project_id)


def put_suite(connection: Connection, suite: TestSuite) -> TestSuite:
    return _suites.put(SqlSuiteRepository(connection), suite)


def migrate_suite(connection: Connection, suite: TestSuite) -> str:
    return _suites.migrate(SqlSuiteRepository(connection), suite)


# --------------------------------------------------------------------------- drafts and records (CR-8)
from .application import drafting, record as _record  # noqa: E402,F401  (drafting: what the AI model is asked)

__all__ += ['drafting', 'specification_record', 'specification_record_data', 'specification_how']
specification_record = _record.record
specification_record_data = _record.data_of
specification_how = _record.how_of
