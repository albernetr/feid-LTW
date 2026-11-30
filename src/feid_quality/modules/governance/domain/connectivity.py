"""Connectors and connectivity policy (P12, Q-022): every external service is an optional connector, authorized
separately; the installation policy can be restricted per project, never widened.

Since E6.4b an issue tracker (Azure DevOps, Jira) is a connector of the installation: how to reach it (organization
or site, and the *name* of the secret, never its value). Each project says, in its own policy, where its defects go
(the tracker's project or key and the work item type) and may narrow what data leaves (e.g. no evidence)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import re
from enum import Enum
from typing import Iterable

from feid_quality.shared_kernel.errors import InvalidValue

SECRET_NAME = re.compile(r'[\w.-]{1,64}')
BASE_URL = re.compile(r'https?://[^\s/@?#]+(/[^\s@?#]*)?')
EVIDENCE = 'evidence'          # data a policy may let out: the evidence of a defect (request and response bodies)
# provider -> the settings a connector of that provider needs
TRACKER_PROVIDERS = {'azure_devops': ('organization',), 'jira': ('site_url', 'email')}
PROVIDER_LABELS = {'azure_devops': 'Azure DevOps', 'jira': 'Jira (Cloud)'}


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
    settings: dict = dataclasses.field(default_factory=dict)   # per provider: organization, site_url, email…
    created_by: str = ''
    created_at: dt.datetime | None = None
    updated_by: str = ''
    updated_at: dt.datetime | None = None

    def checked(self) -> 'Connector':
        """As it is kept (without spaces around). An issue tracker needs a name, a secret name and its provider's
        settings; where it is reached is a web address."""
        tidy = dataclasses.replace(
            self, name=(self.name or '').strip(), secret_ref=(self.secret_ref or '').strip() or None,
            endpoint=(self.endpoint or '').strip().rstrip('/') or None,
            settings={k: v.strip() if isinstance(v, str) else v for k, v in (self.settings or {}).items()})
        return tidy._checked()

    def _checked(self) -> 'Connector':
        if not self.name:
            raise InvalidValue('El conector necesita un nombre')
        if self.kind is ConnectorKind.ISSUE_TRACKER:
            if self.provider not in TRACKER_PROVIDERS:
                raise InvalidValue('Proveedor de gestor de defectos inválido (azure_devops o jira)')
            missing = [k for k in TRACKER_PROVIDERS[self.provider] if not str(self.settings.get(k) or '').strip()]
            if missing:
                raise InvalidValue(f'{PROVIDER_LABELS[self.provider]}: falta ' + ', '.join(missing))
            if not SECRET_NAME.fullmatch(self.secret_ref or ''):
                raise InvalidValue('Indica el nombre del secreto (token o PAT): letras, números, . _ -')
            for label, url in (('La URL base', self.endpoint), ('El sitio de Jira', self.settings.get('site_url'))):
                if url and not BASE_URL.fullmatch(url):
                    raise InvalidValue(f'{label} debe ser una dirección http:// o https://, sin usuario ni parámetros')
        return self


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
    id: str = ''
    settings: dict = dataclasses.field(default_factory=dict)  # a project's: defect_destination, target, work_item_type
    updated_by: str = ''
    updated_at: dt.datetime | None = None

    @property
    def defect_destination(self) -> bool:
        return bool(self.settings.get('defect_destination'))

    @property
    def target(self) -> str:
        """The tracker's project a project is connected to: its name (Azure DevOps) or its key (Jira)."""
        return self.settings.get('target') or ''

    @property
    def work_item_type(self) -> str:
        return self.settings.get('work_item_type') or 'Bug'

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
    data = installation.data_policy.restricted_by(project.data_policy)
    return EffectiveAccess(True, data, 'Autorizado por la instalación.' if data == installation.data_policy
                           else 'Autorizado por la instalación y restringido por el proyecto.')
