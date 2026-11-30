"""Connector use cases (E6.4b): issue trackers of the installation and, per project, where its defects go. Creating
a connector also authorizes it for the installation (an external service is denied until then, P12); a project's
policy can only narrow it."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import Conflict, InvalidValue, NotFound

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


def _check_name_free(repository, connector: Connector) -> None:
    if any(c.id != connector.id and c.name.casefold() == connector.name.casefold() for c in repository.find(connector.kind)):
        raise Conflict(f'Ya hay un gestor llamado «{connector.name}» en la instalación')


def create(repository, *, kind: ConnectorKind, provider: str, name: str, secret_ref: str | None, settings: dict,
           by: str, at: dt.datetime, endpoint: str | None = None, allowed: bool = True, allow_evidence: bool = False,
           id: str | None = None) -> tuple[Connector, ConnectivityPolicy]:
    connector = Connector(id=id or str(uuid.uuid4()), kind=kind, provider=provider, name=name, is_local=False,
                          endpoint=endpoint, secret_ref=secret_ref, settings=dict(settings or {}),
                          created_by=by, created_at=at, updated_by=by, updated_at=at).checked()
    _check_name_free(repository, connector)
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
    _check_name_free(repository, updated)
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


# --------------------------------------------------------------------------- the connections of a project
# A connection is the project's policy for a connector: the tracker's project it reaches, whether it receives the
# project's defects (only one does) and whether the project lets its evidence out.

def connection_access(repository, connector: Connector, policy: ConnectivityPolicy) -> EffectiveAccess:
    """What one connection may do: the installation's policy, narrowed by that connection's own."""
    installation = installation_policy(repository, connector.id)
    return effective_access(connector, [p for p in (installation, policy) if p], policy.project_id)


def connections(repository, project_id: str | None = None) -> list[tuple[Connector, ConnectivityPolicy]]:
    """Those of the project (of every project when None); the one that receives the defects, first."""
    found = [(repository.get(p.connector_id), p)
             for p in repository.policies(project_id=project_id, scope=PolicyScope.PROJECT)]
    return sorted(((c, p) for c, p in found if c is not None),
                  key=lambda x: (not x[1].defect_destination, x[0].name.casefold(), x[1].target.casefold()))


def connection(repository, connection_id: str) -> tuple[Connector, ConnectivityPolicy] | None:
    policy = next((p for p in repository.policies(scope=PolicyScope.PROJECT) if p.id == connection_id), None)
    connector = repository.get(policy.connector_id) if policy else None
    return (connector, policy) if connector else None


def destination(repository, project_id: str) -> tuple[Connector, ConnectivityPolicy, EffectiveAccess] | None:
    """Where the project's defects go: its connector, its connection and what may leave."""
    found = next(((c, p) for c, p in connections(repository, project_id) if p.defect_destination), None)
    return (*found, connection_access(repository, *found)) if found else None


def save_connection(repository, *, project_id: str, connector_id: str, by: str, at: dt.datetime, target: str = '',
                    work_item_type: str = 'Bug', receives_defects: bool = False, allow_evidence: bool = True,
                    connection_id: str | None = None) -> tuple[Connector, ConnectivityPolicy]:
    """Creates a connection of the project, or changes it. The one that receives the defects takes them from any
    other. It can only narrow what the installation lets out."""
    connector = get(repository, connector_id)
    target = (target or '').strip()
    if not target and (receives_defects or connector.provider == 'azure_devops'):
        raise InvalidValue('Indica el proyecto de Azure DevOps' if connector.provider == 'azure_devops'
                           else 'Indica la clave del proyecto de Jira donde van los defectos')
    others = [p for _, p in connections(repository, project_id) if p.id != connection_id]
    current = connection(repository, connection_id) if connection_id else None
    if current is not None and current[1].project_id != project_id:
        raise NotFound('Esa integración ya no existe en el proyecto', connection_id=connection_id)
    if any(p.connector_id == connector.id and p.target.casefold() == target.casefold() for p in others):
        raise Conflict(f'El proyecto ya está conectado a «{connector.name}»' + (f' ({target})' if target else ''))
    if receives_defects:
        for policy in others:
            if policy.defect_destination:
                repository.save_policy(dataclasses.replace(
                    policy, settings={**policy.settings, 'defect_destination': False}, updated_by=by, updated_at=at))
    policy = ConnectivityPolicy(id=connection_id or str(uuid.uuid4()), connector_id=connector.id,
                                scope=PolicyScope.PROJECT, project_id=project_id, allowed=True,
                                data_policy=_data(allow_evidence),
                                settings={'defect_destination': receives_defects, 'target': target,
                                          'work_item_type': (work_item_type or '').strip() or 'Bug'},
                                updated_by=by, updated_at=at)
    repository.save_policy(policy)
    return connector, policy


def delete_connection(repository, connection_id: str) -> None:
    repository.delete_policy(connection_id)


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
