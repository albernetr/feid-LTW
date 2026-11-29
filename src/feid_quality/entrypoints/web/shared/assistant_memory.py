"""The AI assistant's memory for the screens (CR-3): the design system's `MemoryAdapter` contract over the
`governance.assistant_memory.*` capabilities, for every screen with an assistant (the conversation, stories, test
cases) and for the storage settings that choose where it is kept."""
from __future__ import annotations

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components.assistant import MemoryAdapter

BACKENDS = ('json', 'sqlite')


class CapabilityMemoryAdapter(MemoryAdapter):
    def _thread(self, thread_key: str) -> dict:
        return session.invoke('governance.assistant_memory.get', {'thread_key': thread_key})

    def load(self, thread_key):
        return self._thread(thread_key)['turns']

    def save(self, thread_key, turns):
        session.invoke('governance.assistant_memory.save', {'thread_key': thread_key, 'turns': list(turns)})

    def delete(self, thread_key):
        session.invoke('governance.assistant_memory.delete', {'thread_key': thread_key})

    def is_enabled(self, thread_key, default=True):
        found = self._thread(thread_key)
        return found['enabled'] if found['exists'] else default

    def set_enabled(self, thread_key, value):
        session.invoke('governance.assistant_memory.set_enabled', {'thread_key': thread_key, 'enabled': bool(value)})

    def list_threads(self):
        return session.invoke('governance.assistant_memory.list')['threads']

    def clear_all(self):
        session.invoke('governance.assistant_memory.clear')


_adapter = CapabilityMemoryAdapter()


def adapter() -> MemoryAdapter:
    return _adapter


def active_backend() -> str:
    return session.invoke('governance.assistant_memory.list')['backend']


def set_active(backend: str) -> None:
    session.invoke('governance.assistant_memory.backend', {'backend': backend})
