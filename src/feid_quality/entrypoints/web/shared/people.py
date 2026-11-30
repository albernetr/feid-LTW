"""Who is who on the screens (CR-8): the people of the installation, and the name of whoever did something."""
from __future__ import annotations

from feid_quality.entrypoints.web import session

# what acts without being a person's account
SYSTEM_ACTORS = {'v1-local': 'usuario local', 'feid-quality': 'sistema', 'v1-migration': 'migración de la v1'}


def _people() -> dict[str, str]:
    return {u['id']: session.display_name({**u['attributes'], 'id': u['id']})
            for u in session.invoke('governance.users.list')['records']}


def people() -> list[dict]:
    """[{id, name}] of the accounts."""
    return [{'id': i, 'name': name} for i, name in _people().items()]


def namer():
    """A function that names whoever did something, for a list: the people are read once."""
    known = _people()
    return lambda actor_id: SYSTEM_ACTORS.get(actor_id) or known.get(actor_id, actor_id or '—')


def actor_name(actor_id: str | None) -> str:
    if not actor_id:
        return '—'
    return SYSTEM_ACTORS.get(actor_id) or _people().get(actor_id, actor_id)
