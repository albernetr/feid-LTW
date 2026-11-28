"""Connector use cases (E6.4b): issue trackers of the installation and, per project, where its defects go. Creating
a connector also authorizes it for the installation (an external service is denied until then, P12); a project's
policy can only narrow it."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.connectivity import (
    EVIDENCE, Connector, ConnectorKind, ConnectivityPolicy, DataPolicy, EffectiveAccess, PolicyScope, effective_access)


def _data(allow_evidence: bool) -> DataPolicy:
    return DataPolicy(frozenset({EVIDENCE}) if allow_evidence else frozenset())


def get(repository, connector_id: str) -> Connector:
    found = repository.get(connector_id)
    if found is None:
        raise NotFound('Conector inexistente', connector_id=connector_id)
    return found


def installation_policy(repository, connector_id: str) -> ConnectivityPolicy | None:
    return next(iter(repository.policies(connector_id=connector_id, scope=PolicyScope.INSTALLATION)), None)


def create(repository, *, kind: ConnectorKind, provider: str, name: str, secret_ref: str | None, settings: dict,
           by: str, at: dt.datetime, endpoint: str | None = None, allowed: bool = True, allow_evidence: bool = False,
           id: str | None = None) -> tuple[Connector, ConnectivityPolicy]:
    connector = Connector(id=id or str(uuid.uuid4()), kind=kind, provider=provider, name=name, is_local=False,
                          endpoint=(endpoint or '').strip() or None, secret_ref=(secret_ref or '').strip() or None,
                          settings={k: (v.strip() if isinstance(v, str) else v) for k, v in (settings or {}).items()},
                          created_by=by, created_at=at, updated_by=by, updated_at=at).checked()
    repository.add(connector)
    policy = ConnectivityPolicy(id=str(uuid.uuid4()), connector_id=connector.id, scope=PolicyScope.INSTALLATION,
                                allowed=allowed, data_policy=_data(allow_evidence), updated_by=by, updated_at=at)
    repository.save_policy(policy)
    return connector, policy


def update(repository, connector_id: str, *, by: str, at: dt.datetime, allowed: bool | None = None,
           allow_evidence: bool | None = None, **fields) -> tuple[Connector, ConnectivityPolicy]:
    current = get(repository, connector_id)
    unknown = set(fields) - {'name', 'endpoint', 'secret_ref', 'settings'}
    if unknown:
        raise InvalidValue('No se puede cambiar así: ' + ', '.join(sorted(unknown)))
    if 'settings' in fields:
        fields['settings'] = {**current.settings, **(fields['settings'] or {})}
    updated = dataclasses.replace(current, updated_by=by, updated_at=at, **fields).checked()
    repository.update(updated)
    policy = installation_policy(repository, connector_id) or ConnectivityPolicy(
        id=str(uuid.uuid4()), connector_id=connector_id, scope=PolicyScope.INSTALLATION, allowed=True)
    policy = dataclasses.replace(policy, updated_by=by, updated_at=at,
                                 allowed=policy.allowed if allowed is None else allowed,
                                 data_policy=policy.data_policy if allow_evidence is None else _data(allow_evidence))
    repository.save_policy(policy)
    return updated, policy


def delete(repository, connector_id: str) -> Connector:
    current = get(repository, connector_id)
    repository.delete(current.id)
    return current


def listed(repository, kind: ConnectorKind | None = None) -> list[tuple[Connector, ConnectivityPolicy | None]]:
    return [(c, installation_policy(repository, c.id)) for c in repository.find(kind)]


def access(repository, connector: Connector, project_id: str | None) -> EffectiveAccess:
    return effective_access(connector, repository.policies(connector_id=connector.id), project_id)


def destination(repository, project_id: str) -> tuple[Connector, ConnectivityPolicy, EffectiveAccess] | None:
    """Where the project's defects go: its connector, its policy (target, work item type) and what may leave."""
    policy = next((p for p in repository.policies(project_id=project_id, scope=PolicyScope.PROJECT)
                   if p.defect_destination), None)
    if policy is None:
        return None
    connector = repository.get(policy.connector_id)
    if connector is None:
        return None
    return connector, policy, access(repository, connector, project_id)


def set_destination(repository, project_id: str, *, connector_id: str | None, by: str, at: dt.datetime,
                    target: str = '', work_item_type: str = 'Bug', allow_evidence: bool = True) -> ConnectivityPolicy | None:
    """Points the project's defects to a connector (one at a time). `connector_id=None` leaves it without one. The
    project policy can only narrow what the installation lets out."""
    for policy in repository.policies(project_id=project_id, scope=PolicyScope.PROJECT):
        if policy.defect_destination and policy.connector_id != connector_id:
            repository.save_policy(dataclasses.replace(policy, settings={**policy.settings, 'defect_destination': False},
                                                       updated_by=by, updated_at=at))
    if not connector_id:
        return None
    connector = get(repository, connector_id)
    if not (target or '').strip():
        raise InvalidValue('Indica el proyecto de Azure DevOps o la clave del proyecto de Jira donde van los defectos')
    current = next(iter(repository.policies(connector_id=connector.id, project_id=project_id,
                                            scope=PolicyScope.PROJECT)), None)
    policy = ConnectivityPolicy(id=current.id if current else str(uuid.uuid4()), connector_id=connector.id,
                                scope=PolicyScope.PROJECT, project_id=project_id, allowed=True,
                                data_policy=_data(allow_evidence),
                                settings={'defect_destination': True, 'target': target.strip(),
                                          'work_item_type': (work_item_type or 'Bug').strip()},
                                updated_by=by, updated_at=at)
    repository.save_policy(policy)
    return policy


def delete_for_project(repository, project_id: str) -> int:
    return repository.delete_project_policies(project_id)


def migrate(repository, connector: Connector, policies: list[ConnectivityPolicy]) -> str:
    """One-time load from the v1 integrations: the connector (upsert by id) and its policies. 'new' or 'updated'."""
    connector = connector.checked()
    outcome = 'updated' if repository.get(connector.id) else 'new'
    (repository.update if outcome == 'updated' else repository.add)(connector)
    for policy in policies:
        repository.save_policy(policy)
    return outcome


def project_policies(repository, project_id: str | None = None) -> list[tuple[Connector, ConnectivityPolicy]]:
    """The project-scoped policies (all projects when None) with their connector."""
    found = [p for p in repository.policies(project_id=project_id, scope=PolicyScope.PROJECT)]
    pairs = []
    for policy in found:
        connector = repository.get(policy.connector_id)
        if connector is not None:
            pairs.append((connector, policy))
    return pairs


def get_policy(repository, policy_id: str) -> tuple[Connector, ConnectivityPolicy] | None:
    policy = next((p for p in repository.policies() if p.id == policy_id), None)
    connector = repository.get(policy.connector_id) if policy else None
    return (connector, policy) if connector else None


def delete_policy(repository, policy_id: str) -> None:
    repository.delete_policy(policy_id)
