"""Where the AI assistant's threads are kept (CR-3), moved from the v1 `app/assistant_memory.py`: a JSON file per
thread, or a SQLite file of its own (`assistant_memory.sqlite3`, on purpose apart from the workspace database, so
clearing or moving the assistant's memory never touches the workspace data). Which one is used is chosen in the
installation's data folder (`assistant_memory_config.json`); LTW_ASSISTANT_MEMORY_BACKEND wins when it is set.

A turn is `{who: user|assistant, text}`; the record kept per thread is `{enabled, turns, updated_at}`."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Callable

BACKENDS = ('json', 'sqlite')
BACKEND_VARIABLE = 'LTW_ASSISTANT_MEMORY_BACKEND'
_SANITIZE = re.compile(r'[^A-Za-z0-9_.-]+')   # ':' out on purpose: on NTFS «a:b» is an alternate data stream


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class JsonFileStore:
    """One file per thread in `<data folder>/assistant_memory/<sanitized thread>.json`."""

    def __init__(self, folder: Callable[[], Path]):
        self._folder = folder

    def _dir(self) -> Path:
        return self._folder() / 'assistant_memory'

    def _path(self, thread_key: str) -> Path:
        return self._dir() / f'{_SANITIZE.sub("_", thread_key)}.json'

    def read(self, thread_key: str) -> dict | None:
        path = self._path(thread_key)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            return None
        return data if isinstance(data, dict) else None

    def write(self, thread_key: str, record: dict) -> None:
        self._dir().mkdir(parents=True, exist_ok=True)
        self._path(thread_key).write_text(json.dumps({**record, 'id': thread_key}, ensure_ascii=False), encoding='utf-8')

    def delete(self, thread_key: str) -> None:
        path = self._path(thread_key)
        if path.is_file():
            path.unlink()

    def records(self) -> list[tuple[str, dict]]:
        found = []
        for path in self._dir().glob('*.json') if self._dir().is_dir() else []:
            try:
                record = json.loads(path.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                continue
            if isinstance(record, dict):
                found.append((record.get('id', path.stem), record))
        return found

    def clear_all(self) -> None:
        for path in self._dir().glob('*.json') if self._dir().is_dir() else []:
            path.unlink()


class SqliteStore:
    """A table `threads(id TEXT PRIMARY KEY, payload TEXT NOT NULL)` in a SQLite file of its own."""

    def __init__(self, folder: Callable[[], Path]):
        self._folder = folder
        self._lock = threading.Lock()
        self._ready: set[Path] = set()

    def _connect(self):
        database = self._folder() / 'assistant_memory.sqlite3'
        if database not in self._ready:
            with self._lock:
                database.parent.mkdir(parents=True, exist_ok=True)
                with sqlite3.connect(database) as con:
                    con.execute('CREATE TABLE IF NOT EXISTS threads (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
                self._ready.add(database)
        return sqlite3.connect(database, timeout=30)

    def read(self, thread_key: str) -> dict | None:
        with self._connect() as con:
            row = con.execute('SELECT payload FROM threads WHERE id=?', (thread_key,)).fetchone()
        return json.loads(row[0]) if row else None

    def write(self, thread_key: str, record: dict) -> None:
        with self._connect() as con:
            con.execute('INSERT OR REPLACE INTO threads VALUES (?,?)', (thread_key, json.dumps(record, ensure_ascii=False)))

    def delete(self, thread_key: str) -> None:
        with self._connect() as con:
            con.execute('DELETE FROM threads WHERE id=?', (thread_key,))

    def records(self) -> list[tuple[str, dict]]:
        with self._connect() as con:
            return [(thread_id, json.loads(payload)) for thread_id, payload in
                    con.execute('SELECT id, payload FROM threads').fetchall()]

    def clear_all(self) -> None:
        with self._connect() as con:
            con.execute('DELETE FROM threads')


class AssistantMemory:
    """The threads, on the backend in use (asked on every call: changing it takes effect at once)."""

    def __init__(self, folder: Callable[[], Path]):
        self._folder = folder
        self._stores = {'json': JsonFileStore(folder), 'sqlite': SqliteStore(folder)}

    # which backend
    def _config_path(self) -> Path:
        return self._folder() / 'assistant_memory_config.json'

    @property
    def fixed_by_environment(self) -> bool:
        return bool(os.environ.get(BACKEND_VARIABLE, '').strip())

    def backend(self) -> str:
        chosen = os.environ.get(BACKEND_VARIABLE, '').strip().lower()
        if chosen in BACKENDS:
            return chosen
        path = self._config_path()
        try:
            data = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
        except (ValueError, OSError):
            data = {}
        return data.get('backend') if isinstance(data, dict) and data.get('backend') in BACKENDS else 'json'

    def set_backend(self, backend: str) -> None:
        if backend not in BACKENDS:
            raise ValueError('Backend de memoria del Asistente inválido')
        self._folder().mkdir(parents=True, exist_ok=True)
        self._config_path().write_text(json.dumps({'backend': backend}, indent=2, ensure_ascii=False), encoding='utf-8')

    # its threads
    def _store(self):
        return self._stores[self.backend()]

    def thread(self, thread_key: str) -> dict | None:
        """{turns, enabled} of the thread, or None when it does not exist."""
        record = self._store().read(thread_key)
        return {'turns': list(record.get('turns') or []), 'enabled': record.get('enabled', True)} if record else None

    def save(self, thread_key: str, turns: list) -> None:
        store = self._store()
        record = store.read(thread_key) or {'enabled': True}
        store.write(thread_key, {**record, 'turns': list(turns), 'updated_at': _now()})

    def set_enabled(self, thread_key: str, enabled: bool) -> None:
        store = self._store()
        record = store.read(thread_key) or {'turns': []}
        store.write(thread_key, {**record, 'enabled': enabled})

    def delete(self, thread_key: str) -> None:
        self._store().delete(thread_key)

    def threads(self) -> list[dict]:
        return [{'id': thread_id, 'enabled': record.get('enabled', True), 'turn_count': len(record.get('turns', [])),
                 'updated_at': record.get('updated_at')} for thread_id, record in self._store().records()]

    def clear_all(self) -> None:
        self._store().clear_all()
