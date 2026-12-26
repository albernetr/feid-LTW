"""Who is who on the screens (CR-8): the people of the installation, and the name of whoever did something."""
from __future__ import annotations

from feid_quality.entrypoints.web import session

DELETED = '(usuario eliminado)'


def people() -> list[dict]:
    """[{id, name}] of the accounts."""
    return [{'id': i, 'name': name} for i, name in session.invoke('governance.actors.names')['accounts'].items()]


def namer():
    """A function that names whoever did something, for a list: the people are read once."""
    known = session.invoke('governance.actors.names')
    names = {**known['accounts'], **known['system']}
    return lambda actor_id: names.get(actor_id, DELETED) if actor_id else '—'


def actor_name(actor_id: str | None) -> str:
    return namer()(actor_id) if actor_id else '—'
