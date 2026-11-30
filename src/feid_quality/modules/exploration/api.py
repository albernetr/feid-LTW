"""Public facade of `exploration`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import collections as _collections
from .application import sessions as _sessions
from .domain.collection import Collection, CollectionItem
from .domain.session import (
    MAX_BODY_STORED, MAX_RECORDS, ExplorationRecord, ExplorationSession, SessionKind, SessionScope, SessionStatus,
    to_discard, trim_response)
from .infrastructure.persistence.collection_repository import SqlCollectionRepository
from .infrastructure.persistence.session_repository import SqlSessionRepository

__all__ = [
    'MAX_BODY_STORED', 'MAX_RECORDS', 'ExplorationRecord', 'ExplorationSession', 'SessionKind', 'SessionScope',
    'SessionStatus', 'to_discard', 'trim_response', 'record', 'history', 'get_record', 'get_session', 'set_star',
    'owned_record', 'delete_record', 'clear_history', 'delete_for_project', 'migrate_session',
    'Collection', 'CollectionItem', 'create_collection', 'collections', 'get_collection', 'update_collection',
    'delete_collection', 'add_item', 'get_item', 'update_item', 'delete_item',
]


def record(connection: Connection, **fields) -> ExplorationRecord:
    return _sessions.record(SqlSessionRepository(connection), **fields)


def history(connection: Connection, **filters) -> list[tuple[ExplorationRecord, ExplorationSession]]:
    return _sessions.history(SqlSessionRepository(connection), **filters)


def get_record(connection: Connection, record_id: str) -> ExplorationRecord | None:
    return SqlSessionRepository(connection).get_record(record_id)


def get_session(connection: Connection, session_id: str) -> ExplorationSession | None:
    return SqlSessionRepository(connection).get_session(session_id)


def owned_record(connection: Connection, record_id: str, owner_id: str):
    return _sessions.owned(SqlSessionRepository(connection), record_id, owner_id)


def set_star(connection: Connection, record_id: str, **fields) -> ExplorationRecord:
    return _sessions.set_star(SqlSessionRepository(connection), record_id, **fields)


def delete_record(connection: Connection, record_id: str, **fields) -> ExplorationRecord:
    return _sessions.delete_record(SqlSessionRepository(connection), record_id, **fields)


def clear_history(connection: Connection, **fields) -> int:
    return _sessions.clear(SqlSessionRepository(connection), **fields)


def delete_for_project(connection: Connection, project_id: str) -> int:
    """The project's history sessions and collections; answers how many sessions went."""
    _collections.delete_for_project(SqlCollectionRepository(connection), project_id)
    return _sessions.delete_for_project(SqlSessionRepository(connection), project_id)


def migrate_session(connection: Connection, session: ExplorationSession, records: list[ExplorationRecord]) -> str:
    return _sessions.migrate(SqlSessionRepository(connection), session, records)


# --------------------------------------------------------------------------- collections (E6.2b-2f)

def create_collection(connection: Connection, **fields) -> Collection:
    return _collections.create(SqlCollectionRepository(connection), **fields)


def collections(connection: Connection, **filters) -> list[tuple[Collection, list[CollectionItem]]]:
    return _collections.visible(SqlCollectionRepository(connection), **filters)


def shared_collections(connection: Connection, project_id: str) -> list[tuple[Collection, list[CollectionItem]]]:
    return _collections.shared_in(SqlCollectionRepository(connection), project_id)


def find_collection(connection: Connection, collection_id: str) -> Collection | None:
    return SqlCollectionRepository(connection).get_collection(collection_id)


def put_collection(connection: Connection, collection: Collection, items: list[CollectionItem]) -> None:
    _collections.put(SqlCollectionRepository(connection), collection, items)


def get_collection(connection: Connection, collection_id: str, actor_id: str, project_id: str | None) -> Collection:
    return _collections.collection_for(SqlCollectionRepository(connection), collection_id, actor_id, project_id)


def update_collection(connection: Connection, collection_id: str, **fields) -> Collection:
    return _collections.update(SqlCollectionRepository(connection), collection_id, **fields)


def delete_collection(connection: Connection, collection_id: str, **fields) -> Collection:
    return _collections.delete(SqlCollectionRepository(connection), collection_id, **fields)


def add_item(connection: Connection, **fields) -> CollectionItem:
    return _collections.add_item(SqlCollectionRepository(connection), **fields)


def get_item(connection: Connection, item_id: str, actor_id: str, project_id: str | None):
    return _collections.item_for(SqlCollectionRepository(connection), item_id, actor_id, project_id)


def update_item(connection: Connection, item_id: str, **fields) -> CollectionItem:
    return _collections.update_item(SqlCollectionRepository(connection), item_id, **fields)


def delete_item(connection: Connection, item_id: str, **fields) -> CollectionItem:
    return _collections.delete_item(SqlCollectionRepository(connection), item_id, **fields)


# --------------------------------------------------------------------------- records moved from the v1

from feid_quality.shared_kernel import records as _shared_records  # noqa: E402
from .domain.records import ConversationExploration  # noqa: E402,F401
from .infrastructure.persistence import record_repositories as _record_repos  # noqa: E402


def get_conversation(connection: Connection, record_id: str) -> ConversationExploration | None:
    return _record_repos.conversations(connection).get(record_id)


def list_conversations(connection: Connection, project_id: str | None = None) -> list[ConversationExploration]:
    """Newest first; without a project, all of them."""
    return _record_repos.conversations(connection).list(project_id)


def create_conversation(connection: Connection, **fields) -> ConversationExploration:
    return _shared_records.create(_record_repos.conversations(connection), ConversationExploration, **fields)


def update_conversation(connection: Connection, record_id: str, **fields) -> ConversationExploration:
    return _shared_records.change(_record_repos.conversations(connection), record_id, **fields)


def delete_conversation(connection: Connection, record_id: str) -> ConversationExploration:
    return _shared_records.remove(_record_repos.conversations(connection), record_id)


def delete_conversations_for_project(connection: Connection, project_id: str) -> int:
    return _record_repos.conversations(connection).delete_for_project(project_id)


# --------------------------------------------------------------------------- naming an observed interface (CR-1, CR-16)
from .domain.interfaces import interface_id, normalize_path, template_regex  # noqa: E402

__all__ += ['interface_id', 'normalize_path', 'template_regex']


# --------------------------------------------------------------------------- the map of a bot's paths (CR-3)
from .application.conversation_tree import _merge_exploration_path as merge_conversation_path  # noqa: E402
from .application.conversation_tree import pending_branches  # noqa: E402

__all__ += ['merge_conversation_path', 'pending_branches']


# --------------------------------------------------------------------------- the Observador (CR-16)
from .application import interfaces as _interfaces, taps as _taps  # noqa: E402
from .application.observed_summary import module_summaries as _module_summaries  # noqa: E402
from .domain import contract_comparison, interface_shape  # noqa: E402
from .domain.observed_interface import ObservedInterface  # noqa: E402
from .domain.tap import Tap  # noqa: E402
from .infrastructure.persistence.observer_repositories import (  # noqa: E402
    SqlInterfaceRepository, SqlObservedExecutions, SqlTapRepository)

__all__ += ['Tap', 'get_tap', 'list_taps', 'create_tap', 'delete_tap', 'delete_taps_for_project', 'suggested_tap_port',
            'ObservedInterface', 'get_interface', 'list_interfaces', 'learn_interface', 'set_interface_baseline',
            'forget_interface', 'delete_interfaces_for_project', 'observed_executions', 'mark_observed',
            'observed_modules', 'interface_shape', 'contract_comparison']


def get_tap(connection: Connection, tap_id: str, project_id: str) -> Tap:
    return _taps.get(SqlTapRepository(connection), tap_id, project_id=project_id)


def list_taps(connection: Connection, project_id: str | None = None) -> list[Tap]:
    """Newest first; without a project, all of them."""
    return SqlTapRepository(connection).list(project_id)


def create_tap(connection: Connection, **fields) -> Tap:
    return _taps.create(SqlTapRepository(connection), **fields)


def delete_tap(connection: Connection, tap_id: str, project_id: str) -> Tap:
    return _taps.delete(SqlTapRepository(connection), tap_id, project_id=project_id)


def delete_taps_for_project(connection: Connection, project_id: str) -> int:
    return SqlTapRepository(connection).delete_for_project(project_id)


def suggested_tap_port(connection: Connection) -> int:
    return _taps.suggested_port(SqlTapRepository(connection))


def get_interface(connection: Connection, interface_id_: str) -> ObservedInterface | None:
    return SqlInterfaceRepository(connection).get(interface_id_)


def list_interfaces(connection: Connection, project_id: str | None = None) -> list[ObservedInterface]:
    """Newest first; without a project, all of them."""
    return SqlInterfaceRepository(connection).list(project_id)


def learn_interface(connection: Connection, **observation) -> ObservedInterface:
    """One more request and response of an interface (see application/interfaces.py)."""
    return _interfaces.learn(SqlInterfaceRepository(connection), **observation)


def set_interface_baseline(connection: Connection, interface_id_: str, **fields) -> ObservedInterface:
    return _interfaces.set_baseline(SqlInterfaceRepository(connection), interface_id_, **fields)


def forget_interface(connection: Connection, interface_id_: str, project_id: str) -> ObservedInterface:
    return _interfaces.forget(SqlInterfaceRepository(connection), interface_id_, project_id=project_id)


def migrate_interface(connection: Connection, document: dict, **audit) -> ObservedInterface:
    found = ObservedInterface(**ObservedInterface.parts(document), revision=1, **audit)
    SqlInterfaceRepository(connection).add(found)
    return found


def delete_interfaces_for_project(connection: Connection, project_id: str) -> int:
    SqlObservedExecutions(connection).delete_for_project(project_id)
    return SqlInterfaceRepository(connection).delete_for_project(project_id)


def observed_executions(connection: Connection, project_id: str) -> set[str]:
    """The executions of the project the Observador already learnt from."""
    return SqlObservedExecutions(connection).of(project_id)


def mark_observed(connection: Connection, project_id: str, execution_ids: list[str]) -> None:
    SqlObservedExecutions(connection).add(project_id, execution_ids)


def observed_modules(connection: Connection, project_id: str) -> list[dict]:
    """One row per observed module of the project (see application/observed_summary.py)."""
    interfaces = [i.document() for i in list_interfaces(connection, project_id)]
    taps = [{'name': t.name, 'company': t.company, 'owner': t.owner} for t in list_taps(connection, project_id)]
    return _module_summaries(interfaces, taps)


# --------------------------------------------------------------------------- exploring a contract (CR-6)
from .domain import contract_probe  # noqa: E402

__all__ += ['contract_probe']
