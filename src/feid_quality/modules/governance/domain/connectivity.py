"""Connectors and connectivity policy (P12, Q-022): every external service is an optional connector, authorized
separately; the installation policy can be restricted per project, never widened."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Iterable


class ConnectorKind(str, Enum):
    STORAGE = 'STORAGE'
    MODEL = 'MODEL'
    ISSUE_TRACKER = 'ISSUE_TRACKER'
    MCP_SERVER = 'MCP_SERVER'
    BROWSER = 'BROWSER'


class PolicyScope(str, Enum):
    INSTALLATION = 'INSTALLATION'
    PROJECT = 'PROJECT'


@dataclasses.dataclass(frozen=True)
class Connector:
    id: str
    kind: ConnectorKind
    provider: str
    name: str
    is_local: bool
    endpoint: str | None = None
    secret_ref: str | None = None  # name of a secret, never its value


@dataclasses.dataclass(frozen=True)
class DataPolicy:
    """Which kinds of data may leave towards a connector. An empty set means nothing beyond the request itself."""
    allowed_data: frozenset[str] = frozenset()

    def restricted_by(self, other: 'DataPolicy') -> 'DataPolicy':
        return DataPolicy(self.allowed_data & other.allowed_data)


@dataclasses.dataclass(frozen=True)
class ConnectivityPolicy:
    connector_id: str
    scope: PolicyScope
    allowed: bool
    data_policy: DataPolicy = DataPolicy()
    project_id: str | None = None

    def __post_init__(self) -> None:
        if self.scope is PolicyScope.PROJECT and not self.project_id:
            raise ValueError('A project policy needs a project_id')
        if self.scope is PolicyScope.INSTALLATION and self.project_id:
            raise ValueError('An installation policy cannot name a project')


@dataclasses.dataclass(frozen=True)
class EffectiveAccess:
    allowed: bool
    data_policy: DataPolicy
    reason: str


def effective_access(connector: Connector, policies: Iterable[ConnectivityPolicy],
                     project_id: str | None = None) -> EffectiveAccess:
    """What a project may do with a connector.

    - A local connector needs no authorization (nothing leaves the machine).
    - An external connector is denied unless the installation allows it.
    - A project policy can only restrict: it may deny or narrow the data, never allow what the installation denies.
    """
    if connector.is_local:
        return EffectiveAccess(True, DataPolicy(frozenset({'*'})), 'Conector local: nada sale del equipo.')
    relevant = [p for p in policies if p.connector_id == connector.id]
    installation = next((p for p in relevant if p.scope is PolicyScope.INSTALLATION), None)
    if installation is None or not installation.allowed:
        return EffectiveAccess(False, DataPolicy(), 'La instalación no autoriza este servicio externo.')
    project = next((p for p in relevant if p.scope is PolicyScope.PROJECT and p.project_id == project_id), None) \
        if project_id else None
    if project is None:
        return EffectiveAccess(True, installation.data_policy, 'Autorizado por la instalación.')
    if not project.allowed:
        return EffectiveAccess(False, DataPolicy(), 'El proyecto restringe este servicio externo.')
    return EffectiveAccess(True, installation.data_policy.restricted_by(project.data_policy),
                           'Autorizado por la instalación y restringido por el proyecto.')
