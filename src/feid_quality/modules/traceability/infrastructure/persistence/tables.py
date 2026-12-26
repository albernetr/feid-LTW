"""Traceability tables, registered on the common MetaData."""
from sqlalchemy import Column, Index, Table, UniqueConstraint

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Key, LongText, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.links import LinkOrigin, LinkType
from ...domain.versions import VersionOrigin

_ORIGINS = [o.value for o in VersionOrigin]
_LINK_TYPES = [t.value for t in LinkType]
_LINK_ORIGINS = [o.value for o in LinkOrigin]

ARTIFACT_VERSIONS = Table(
    'artifact_versions', METADATA,
    Column('id', UUID, primary_key=True),
    Column('artifact_type', Key, nullable=False),
    Column('artifact_id', UUID, nullable=False),
    Column('version', Number, nullable=False),
    Column('snapshot', Json, nullable=False),
    Column('change_summary', LongText),
    Column('origin', enum_column_type(_ORIGINS), nullable=False),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    UniqueConstraint('artifact_type', 'artifact_id', 'version'),
    enum_check('origin', _ORIGINS),
    *json_checks('snapshot', nullable=False),
)

TRACE_LINKS = Table(
    'trace_links', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, nullable=False),
    Column('link_type', enum_column_type(_LINK_TYPES), nullable=False),
    Column('source_type', Key, nullable=False),
    Column('source_id', UUID, nullable=False),
    Column('source_version', Number),
    Column('target_type', Key, nullable=False),
    Column('target_id', UUID, nullable=False),
    Column('target_version', Number),
    Column('origin', enum_column_type(_LINK_ORIGINS), nullable=False),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    UniqueConstraint('source_type', 'source_id', 'target_type', 'target_id', 'link_type'),
    enum_check('link_type', _LINK_TYPES),
    enum_check('origin', _LINK_ORIGINS),
    Index(None, 'target_type', 'target_id'),
    Index(None, 'project_id', 'link_type'),
)
