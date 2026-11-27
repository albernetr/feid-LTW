"""Traceability tables, registered on the common MetaData."""
from sqlalchemy import Column, Table, UniqueConstraint

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Key, LongText, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.versions import VersionOrigin

_ORIGINS = [o.value for o in VersionOrigin]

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
