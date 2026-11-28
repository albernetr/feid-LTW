"""Jira Cloud (atlassian.net): issues through the REST API v3, with an email and an API token. `target` is the Jira
project key; `settings` needs `site_url` and `email`."""
from __future__ import annotations

from .base import TrackerError, call

PRIORITIES = {'CRITICAL': 'Highest', 'HIGH': 'High', 'MEDIUM': 'Medium', 'LOW': 'Low'}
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
        call('POST', f'{self.site}/rest/api/3/issue/{item_id}/attachments', auth=self.auth,
             headers={'X-Atlassian-Token': 'no-check'}, files={'file': (filename, content, media_type)},
             label='Jira (adjuntar)')

    def comment(self, target, item_id, html, text) -> None:
        call('POST', f'{self.site}/rest/api/3/issue/{item_id}/comment', auth=self.auth, json={'body': _doc(text)},
             label='Jira (comentar)')

    def state(self, target, item_id) -> dict:
        issue = call('GET', f'{self.site}/rest/api/3/issue/{item_id}?fields=status', auth=self.auth,
                     label='Jira (leer el issue)').json()
        status = (issue.get('fields') or {}).get('status') or {}
        category = CATEGORIES.get((status.get('statusCategory') or {}).get('key'), 'open')
        return {'name': status.get('name') or '', 'category': category}

    def move(self, target, item_id, category) -> str:
        transitions = call('GET', f'{self.site}/rest/api/3/issue/{item_id}/transitions', auth=self.auth,
                           label='Jira (transiciones)').json().get('transitions') or []
        wanted = 'done' if category == 'done' else 'indeterminate'
        chosen = next((t for t in transitions if ((t.get('to') or {}).get('statusCategory') or {}).get('key') == wanted), None)
        if chosen is None and category != 'done':
            chosen = next((t for t in transitions if ((t.get('to') or {}).get('statusCategory') or {}).get('key') == 'new'), None)
        if chosen is None:
            raise TrackerError(f'El issue {item_id} no tiene una transición hacia «{category}»')
        call('POST', f'{self.site}/rest/api/3/issue/{item_id}/transitions', auth=self.auth,
             json={'transition': {'id': chosen['id']}}, label='Jira (cambiar el estado)')
        return (chosen.get('to') or {}).get('name') or ''
