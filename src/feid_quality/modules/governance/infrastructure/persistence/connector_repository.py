"""SQL repository of connectors and their connectivity policies (E6.4b)."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.connectivity import Connector, ConnectorKind, ConnectivityPolicy, DataPolicy, PolicyScope
from .tables import CONNECTIVITY_POLICIES, CONNECTORS

C, P = CONNECTORS.c, CONNECTIVITY_POLICIES.c
_CONNECTOR_FIELDS = ('id', 'provider', 'name', 'endpoint', 'secret_ref', 'settings', 'is_local', 'created_by',
                     'created_at', 'updated_by', 'updated_at')


class SqlConnectorRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    # connectors
    def get(self, connector_id: str) -> Connector | None:
        row = self._connection.execute(select(CONNECTORS).where(C.id == connector_id)).mappings().first()
        return _connector(row) if row else None

    def find(self, kind: ConnectorKind | None = None) -> list[Connector]:
        query = select(CONNECTORS).order_by(C.name)
        if kind is not None:
            query = query.where(C.kind == kind.value)
        return [_connector(r) for r in self._connection.execute(query).mappings()]

    def add(self, connector: Connector) -> None:
        self._connection.execute(insert(CONNECTORS).values(**_connector_row(connector)))

    def update(self, connector: Connector) -> None:
        self._connection.execute(update(CONNECTORS).where(C.id == connector.id).values(**_connector_row(connector)))

    def delete(self, connector_id: str) -> None:
        self._connection.execute(delete(CONNECTIVITY_POLICIES).where(P.connector_id == connector_id))
        self._connection.execute(delete(CONNECTORS).where(C.id == connector_id))

    # policies
    def policies(self, *, connector_id: str | None = None, project_id: str | None = None,
                 scope: PolicyScope | None = None) -> list[ConnectivityPolicy]:
        query = select(CONNECTIVITY_POLICIES).order_by(P.updated_at)
        if connector_id:
            query = query.where(P.connector_id == connector_id)
        if project_id:
            query = query.where(P.project_id == project_id)
        if scope is not None:
            query = query.where(P.scope == scope.value)
        return [_policy(r) for r in self._connection.execute(query).mappings()]

    def save_policy(self, policy: ConnectivityPolicy) -> None:
        exists = self._connection.execute(select(P.id).where(P.id == policy.id)).first()
        values = _policy_row(policy)
        if exists:
            self._connection.execute(update(CONNECTIVITY_POLICIES).where(P.id == policy.id).values(**values))
        else:
            self._connection.execute(insert(CONNECTIVITY_POLICIES).values(**values))

    def delete_policy(self, policy_id: str) -> None:
        self._connection.execute(delete(CONNECTIVITY_POLICIES).where(P.id == policy_id))

    def delete_project_policies(self, project_id: str) -> int:
        found = self.policies(project_id=project_id)
        self._connection.execute(delete(CONNECTIVITY_POLICIES).where(P.project_id == project_id))
        return len(found)


def _connector_row(c: Connector) -> dict:
    values = {name: getattr(c, name) for name in _CONNECTOR_FIELDS}
    values['kind'] = c.kind.value
    return values


def _connector(row) -> Connector:
    values = {name: row[name] for name in _CONNECTOR_FIELDS}
    values.update(kind=ConnectorKind(row['kind']), settings=row['settings'] or {}, is_local=bool(row['is_local']))
    return Connector(**values)


def _policy_row(p: ConnectivityPolicy) -> dict:
    return {'id': p.id, 'scope': p.scope.value, 'project_id': p.project_id, 'connector_id': p.connector_id,
            'allowed': p.allowed, 'data_policy': {'allowed_data': sorted(p.data_policy.allowed_data)},
            'settings': p.settings, 'updated_by': p.updated_by, 'updated_at': p.updated_at}


def _policy(row) -> ConnectivityPolicy:
    data = row['data_policy'] or {}
    return ConnectivityPolicy(id=row['id'], scope=PolicyScope(row['scope']), project_id=row['project_id'],
                              connector_id=row['connector_id'], allowed=bool(row['allowed']),
                              data_policy=DataPolicy(frozenset(data.get('allowed_data') or ())),
                              settings=row['settings'] or {}, updated_by=row['updated_by'],
                              updated_at=row['updated_at'])
