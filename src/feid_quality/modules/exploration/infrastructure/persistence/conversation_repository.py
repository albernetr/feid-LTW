"""SQL repository of the maps of a bot's paths."""
from __future__ import annotations

import dataclasses

from sqlalchemy import Connection, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from feid_quality.platform.persistence.engine import to_change as locked
from feid_quality.shared_kernel.errors import Conflict

from ...domain.conversation import ConversationExploration, ConversationNode
from .tables import CONVERSATION_EXPLORATIONS, CONVERSATION_NODES

E, N = CONVERSATION_EXPLORATIONS.c, CONVERSATION_NODES.c
_FIELDS = [f.name for f in dataclasses.fields(ConversationExploration) if f.name != 'nodes']
_NODE_FIELDS = [f.name for f in dataclasses.fields(ConversationNode)]


class SqlConversationRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def of(self, implementation_id: str, *, to_change: bool = False) -> ConversationExploration | None:
        query = select(CONVERSATION_EXPLORATIONS).where(E.implementation_id == implementation_id)
        row = self._connection.execute(locked(query, CONVERSATION_EXPLORATIONS) if to_change else query).mappings().first()
        if row is None:
            return None
        nodes = self._connection.execute(select(CONVERSATION_NODES).where(N.exploration_id == row['id'])
                                         .order_by(N.position, N.id)).mappings()
        return ConversationExploration(**{**{name: row[name] for name in _FIELDS}, 'data_goals': tuple(row['data_goals'] or ()),
                                          'nodes': tuple(_node(n) for n in nodes)})

    def save(self, after: ConversationExploration, before: ConversationExploration | None = None) -> None:
        values = {**{name: getattr(after, name) for name in _FIELDS}, 'data_goals': list(after.data_goals)}
        if before is None:
            try:
                with self._connection.begin_nested():
                    self._connection.execute(insert(CONVERSATION_EXPLORATIONS).values(**values))
            except IntegrityError as exc:
                raise Conflict('Esta conversación se acaba de empezar a explorar en otra ventana') from exc
        else:
            self._connection.execute(update(CONVERSATION_EXPLORATIONS).where(E.id == after.id).values(**values))
        known = {n.id: n for n in before.nodes} if before else {}
        for node in after.nodes:
            row = {**{name: getattr(node, name) for name in _NODE_FIELDS}, 'options_offered': list(node.options_offered)}
            if node.id not in known:
                self._connection.execute(insert(CONVERSATION_NODES).values(**row, exploration_id=after.id))
            elif node != known[node.id]:
                self._connection.execute(update(CONVERSATION_NODES).where(N.id == node.id).values(**row))

    def delete_of(self, implementation_id: str) -> int:
        return self._delete(E.implementation_id == implementation_id)

    def delete_for_project(self, project_id: str) -> int:
        return self._delete(E.project_id == project_id)

    def _delete(self, condition) -> int:
        gone = select(E.id).where(condition)
        self._connection.execute(delete(CONVERSATION_NODES).where(N.exploration_id.in_(gone)))
        return self._connection.execute(delete(CONVERSATION_EXPLORATIONS).where(condition)).rowcount


def _node(row) -> ConversationNode:
    return ConversationNode(**{**{name: row[name] for name in _NODE_FIELDS}, 'options_offered': tuple(row['options_offered'] or ())})
