"""Materialization tables, registered on the common MetaData."""
from sqlalchemy import Column, ForeignKey, Index, Table

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.implementation import StepKind

_KINDS = [k.value for k in StepKind]

TEST_IMPLEMENTATIONS = Table(
    'test_implementations', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('specification_id', UUID, ForeignKey('test_specifications.id'), nullable=False),
    Column('specification_version', Number, nullable=False),
    Column('version', Number, nullable=False),
    Column('linked_case_id', UUID),        # a standalone v1 executable case: no foreign key until E6.2b
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    Index(None, 'specification_id'),
    Index(None, 'project_id'),
)

IMPLEMENTATION_STEPS = Table(
    'implementation_steps', METADATA,
    Column('id', UUID, primary_key=True),
    Column('implementation_id', UUID, ForeignKey('test_implementations.id', ondelete='CASCADE'), nullable=False),
    Column('position', Number, nullable=False),
    Column('test_step_id', UUID, nullable=False),   # the TestStep it carries out (test_design owns it)
    Column('kind', enum_column_type(_KINDS), nullable=False),
    Column('technical', Json, nullable=False),
    enum_check('kind', _KINDS),
    *json_checks('technical', nullable=False),
    Index(None, 'implementation_id', 'position'),
)
