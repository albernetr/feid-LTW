"""Jira Cloud (atlassian.net): issues through the REST API v3, with an email and an API token. `target` is the Jira
project key; `settings` needs `site_url` and `email`."""
from __future__ import annotations

import re
from urllib.parse import quote

from .base import TrackerError, call

PRIORITIES = {'CRITICAL': 'Highest', 'HIGH': 'High', 'MEDIUM': 'Medium', 'LOW': 'Low'}
KEY = re.compile(r'[A-Za-z][A-Za-z0-9_]*-\d+')
CATEGORIES = {'new': 'open', 'indeterminate': 'open', 'done': 'done'}


def _doc(text: str) -> dict:
    """Plain text as an Atlassian Document (one paragraph per line)."""
    return {'type': 'doc', 'version': 1,
            'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': line}]} if line else
                        {'type': 'paragraph', 'content': []} for line in (text or '').splitlines()] or
            [{'type': 'paragraph', 'content': []}]}


class JiraClient:
    def __init__(self, settings: dict, endpoint: str | None, token: str) -> None:
        self.site = (endpoint or settings.get('site_url') or '').rstrip('/')
        self.email = (settings.get('email') or '').strip()
        if not self.site or not self.email:
            raise TrackerError('Faltan el sitio de Jira o el email')
        self.auth = (self.email, token)

    def url(self, target: str, item_id: str) -> str:
        return f'{self.site}/browse/{item_id}'

    def test(self) -> str:
        me = call('GET', f'{self.site}/rest/api/3/myself', auth=self.auth, label='Jira (probar conexión)').json()
        return f'Conectado como {me.get("displayName") or self.email}'

    def test_target(self, target: str) -> str:
        found = call('GET', f'{self.site}/rest/api/3/project/{quote((target or "").strip(), safe="")}', auth=self.auth,
                     label='Jira (probar el proyecto)').json()
        return f'Proyecto {found.get("name") or target} ({found.get("key") or target})'

    def _issue(self, item_id: str) -> str:
        """Its address; whatever a person wrote must be a key, or it would be another address."""
        key = str(item_id or '').strip()
        if not KEY.fullmatch(key):
            raise TrackerError('Indica el ticket de Jira (p. ej. PROJ-123)')
        return f'{self.site}/rest/api/3/issue/{key}'

    def create(self, target, item_type, title, body_html, body_text, severity, priority, labels) -> dict:
        if not (target or '').strip():
            raise TrackerError('Falta la clave del proyecto de Jira')
        fields = {'project': {'key': target.strip()}, 'issuetype': {'name': item_type or 'Bug'},
                  'summary': title[:255], 'description': _doc(body_text), 'labels': list(labels),
                  'priority': {'name': PRIORITIES.get(priority, 'Medium')}}
        response = call('POST', f'{self.site}/rest/api/3/issue', auth=self.auth, json={'fields': fields},
                        label='Jira (crear issue)')
        key = response.json()['key']
        return {'id': key, 'url': self.url(target, key), 'state': ''}

    def attach(self, target, item_id, filename, content, media_type='application/octet-stream') -> None:
        call('POST', f'{self._issue(item_id)}/attachments', auth=self.auth,
             headers={'X-Atlassian-Token': 'no-check'}, files={'file': (filename, content, media_type)},
             label='Jira (adjuntar)')

    def comment(self, target, item_id, html, text) -> None:
        call('POST', f'{self._issue(item_id)}/comment', auth=self.auth, json={'body': _doc(text)},
             label='Jira (comentar)')

    def state(self, target, item_id) -> dict:
        issue = call('GET', f'{self._issue(item_id)}?fields=status', auth=self.auth,
                     label='Jira (leer el issue)').json()
        status = (issue.get('fields') or {}).get('status') or {}
        category = CATEGORIES.get((status.get('statusCategory') or {}).get('key'), 'open')
        return {'name': status.get('name') or '', 'category': category}

    def _transitions(self, item_id) -> list[dict]:
        return call('GET', f'{self._issue(item_id)}/transitions', auth=self.auth,
                    label='Jira (transiciones)').json().get('transitions') or []

    def move(self, target, item_id, category) -> str:
        transitions = self._transitions(item_id)
        wanted = 'done' if category == 'done' else 'indeterminate'
        chosen = next((t for t in transitions if ((t.get('to') or {}).get('statusCategory') or {}).get('key') == wanted), None)
        if chosen is None and category != 'done':
            chosen = next((t for t in transitions if ((t.get('to') or {}).get('statusCategory') or {}).get('key') == 'new'), None)
        if chosen is None:
            raise TrackerError(f'El issue {item_id} no tiene una transición hacia «{category}»')
        return self._take(item_id, chosen)

    def _take(self, item_id, transition: dict) -> str:
        call('POST', f'{self._issue(item_id)}/transitions', auth=self.auth,
             json={'transition': {'id': transition['id']}}, label='Jira (cambiar el estado)')
        return (transition.get('to') or {}).get('name') or ''

    def read(self, target, item_id) -> dict:
        fields = call('GET', f'{self._issue(item_id)}?fields=summary,status,assignee', auth=self.auth,
                      label='Jira (leer el issue)').json().get('fields') or {}
        return {'title': fields.get('summary') or '', 'state': (fields.get('status') or {}).get('name') or '',
                'assigned_to': (fields.get('assignee') or {}).get('displayName') or '',
                'states': [name for t in self._transitions(item_id) if (name := (t.get('to') or {}).get('name'))]}

    def assign(self, target, item_id, who) -> str:
        """Jira assigns by account id: the one person that email or name belongs to."""
        address, who = self._issue(item_id), who.strip()
        found = call('GET', f'{self.site}/rest/api/3/user/search?query={quote(who, safe="")}', auth=self.auth,
                     label='Jira (buscar a la persona)').json() or []
        exact = [u for u in found if who.casefold() in ((u.get('emailAddress') or '').casefold(),
                                                        (u.get('displayName') or '').casefold())]
        chosen = exact or found
        if len(chosen) != 1:
            names = ', '.join(u.get('displayName') or u.get('emailAddress') or '' for u in chosen[:5])
            raise TrackerError(f'«{who}» corresponde a varias personas en Jira: {names}' if chosen
                               else f'No hay nadie en Jira que corresponda a «{who}»')
        call('PUT', f'{address}/assignee', auth=self.auth, json={'accountId': chosen[0]['accountId']},
             label='Jira (asignar)')
        return chosen[0].get('displayName') or who

    def set_state(self, target, item_id, name) -> str:
        """A Jira state is only reached through a transition the issue has now."""
        transitions, wanted = self._transitions(item_id), name.strip().casefold()
        chosen = next((t for t in transitions if wanted in (((t.get('to') or {}).get('name') or '').casefold(),
                                                            (t.get('name') or '').casefold())), None)
        if chosen is None:
            names = ', '.join((t.get('to') or {}).get('name') or '' for t in transitions) or 'ninguno'
            raise TrackerError(f'{item_id} no puede pasar a «{name.strip()}» desde donde está. Puede pasar a: {names}')
        return self._take(item_id, chosen)
