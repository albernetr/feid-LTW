"""Test item tables (data-model.md: test_items)."""
from sqlalchemy import Column, ForeignKey, Index, Table, Unicode, UnicodeText

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.item import TestItemKind

KINDS = [k.value for k in TestItemKind]

TEST_ITEMS = Table(
    'test_items', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('parent_id', UUID, ForeignKey('test_items.id')),
    Column('kind', enum_column_type(KINDS), nullable=False),
    Column('name', Unicode(255), nullable=False),
    Column('description', UnicodeText, nullable=False, server_default=''),
    Column('definition', Json, nullable=False, server_default='{}'),
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('kind', KINDS),
    *json_checks('definition', nullable=False),
    Index(None, 'project_id', 'kind'),
)
