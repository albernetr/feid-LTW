"""Use cases of the features of a project."""
from __future__ import annotations

import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import Conflict, NotFound

from ..domain.feature import Feature
from .ports import FeatureRepository


def _check_name_free(repository: FeatureRepository, project_id: str, name: str, exclude_id: str | None = None) -> None:
    found = repository.find_by_name(project_id, name)
    if found is not None and found.id != exclude_id:
        raise Conflict(f'Ya existe una funcionalidad llamada «{name}» en este proyecto')


def _require(repository: FeatureRepository, project_id: str, feature_id: str) -> Feature:
    found = repository.get(feature_id)
    if found is None or found.project_id != project_id:
        raise NotFound('Funcionalidad inexistente', feature_id=feature_id)
    return found


def create(repository: FeatureRepository, *, project_id: str, name: str, description: str = '', external_ref: str = '',
           by: str, at: dt.datetime, feature_id: str | None = None) -> Feature:
    feature = Feature(id=feature_id or str(uuid.uuid4()), project_id=project_id, name=(name or '').strip(),
                      description=(description or '').strip(), external_ref=(external_ref or '').strip(), revision=1,
                      created_by=by, created_at=at, updated_by=by, updated_at=at)
    _check_name_free(repository, project_id, feature.name)
    if repository.get(feature.id) is not None:
        raise Conflict('Ya existe una funcionalidad con ese id', feature_id=feature.id)
    repository.add(feature)
    return feature


def update(repository: FeatureRepository, feature_id: str, *, project_id: str, by: str, at: dt.datetime,
           **fields) -> Feature:
    """Only the given fields change."""
    current = _require(repository, project_id, feature_id)
    changed = current.changed(by=by, at=at, **{k: (v or '').strip() for k, v in fields.items()})
    if changed is not current:
        _check_name_free(repository, project_id, changed.name, exclude_id=feature_id)
        repository.update(changed)
    return changed


def delete(repository: FeatureRepository, feature_id: str, *, project_id: str) -> Feature:
    found = _require(repository, project_id, feature_id)
    repository.delete(feature_id)
    return found
