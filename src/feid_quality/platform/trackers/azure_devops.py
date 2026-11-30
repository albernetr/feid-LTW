"""Azure DevOps (Services, or Server through `endpoint`): work items through the REST API 7.1, with a PAT. `target` is
the Azure DevOps project; `settings` needs `organization`."""
from __future__ import annotations

from urllib.parse import quote

from .base import TrackerError, call

API = 'api-version=7.1'
SEVERITIES = {'CRITICAL': '1 - Critical', 'HIGH': '2 - High', 'MEDIUM': '3 - Medium', 'LOW': '4 - Low'}
PRIORITIES = {'CRITICAL': 1, 'HIGH': 2, 'MEDIUM': 3, 'LOW': 4}
CATEGORIES = {'Proposed': 'open', 'InProgress': 'open', 'Resolved': 'resolved', 'Completed': 'done',
              'Removed': 'removed'}
DONE_STATES = ('Closed', 'Done')                   # Agile/CMMI, Scrum/Basic
OPEN_STATES = ('Active', 'Committed', 'To Do', 'Doing', 'New')


class AzureDevOpsClient:
    def __init__(self, settings: dict, endpoint: str | None, token: str) -> None:
        self.organization = (settings.get('organization') or '').strip()
        if not self.organization:
            raise TrackerError('Falta la organización de Azure DevOps')
        self.base = (endpoint or 'https://dev.azure.com').rstrip('/')
        self.auth = ('', token)

    def _project(self, target: str) -> str:
        if not (target or '').strip():
            raise TrackerError('Falta el proyecto de Azure DevOps')
        return f'{self.base}/{quote(self.organization)}/{quote(target.strip())}'

    def url(self, target: str, item_id: str) -> str:
        return f'{self._project(target)}/_workitems/edit/{item_id}'

    def test(self) -> str:
        response = call('GET', f'{self.base}/{quote(self.organization)}/_apis/projects?{API}', auth=self.auth,
                        label='Azure DevOps (probar conexión)')
        names = [p.get('name') for p in (response.json() or {}).get('value') or []]
        return f'Organización {self.organization}: {len(names)} proyecto(s)' + (f' ({", ".join(names[:5])})' if names else '')

    def test_target(self, target: str) -> str:
        if not (target or '').strip():
            raise TrackerError('Falta el proyecto de Azure DevOps')
        response = call('GET', f'{self.base}/{quote(self.organization)}/_apis/projects/{quote(target.strip(), safe="")}?{API}',
                        auth=self.auth, label='Azure DevOps (probar el proyecto)')
        return f'Proyecto {(response.json() or {}).get("name") or target}'

    def _item(self, target: str, item_id: str) -> str:
        """Its address; whatever a person wrote must be a number, or it would be another address."""
        if not str(item_id or '').strip().isdecimal():
            raise TrackerError('Indica el número del work item')
        return f'{self._project(target)}/_apis/wit/workitems/{str(item_id).strip()}'

    def create(self, target, item_type, title, body_html, body_text, severity, priority, labels) -> dict:
        patch = [{'op': 'add', 'path': '/fields/System.Title', 'value': title[:255]},
                 {'op': 'add', 'path': '/fields/Microsoft.VSTS.TCM.ReproSteps', 'value': body_html},
                 {'op': 'add', 'path': '/fields/Microsoft.VSTS.Common.Priority', 'value': PRIORITIES.get(priority, 3)},
                 {'op': 'add', 'path': '/fields/Microsoft.VSTS.Common.Severity', 'value': SEVERITIES.get(severity, '3 - Medium')},
                 {'op': 'add', 'path': '/fields/System.Tags', 'value': '; '.join(labels)}]
        response = call('POST', f'{self._project(target)}/_apis/wit/workitems/${quote(item_type or "Bug")}?{API}',
                        auth=self.auth, json=patch, headers={'Content-Type': 'application/json-patch+json'},
                        label='Azure DevOps (crear work item)')
        item = response.json()
        item_id = str(item['id'])
        return {'id': item_id, 'url': self.url(target, item_id),
                'state': ((item.get('fields') or {}).get('System.State') or '')}

    def attach(self, target, item_id, filename, content, media_type='application/octet-stream') -> None:
        address = self._item(target, item_id)
        upload = call('POST', f'{self._project(target)}/_apis/wit/attachments?fileName={quote(filename)}&{API}',
                      auth=self.auth, content=content, headers={'Content-Type': 'application/octet-stream'},
                      label='Azure DevOps (subir adjunto)')
        patch = [{'op': 'add', 'path': '/relations/-',
                  'value': {'rel': 'AttachedFile', 'url': upload.json()['url'], 'attributes': {'comment': 'Evidencia de LTW'}}}]
        call('PATCH', f'{address}?{API}', auth=self.auth, json=patch,
             headers={'Content-Type': 'application/json-patch+json'}, label='Azure DevOps (adjuntar al work item)')

    def comment(self, target, item_id, html, text) -> None:
        self._item(target, item_id)
        call('POST', f'{self._project(target)}/_apis/wit/workItems/{item_id}/comments?api-version=7.1-preview.4',
             auth=self.auth, json={'text': html}, label='Azure DevOps (comentar)')

    def _fields(self, target, item_id) -> dict:
        response = call('GET', f'{self._item(target, item_id)}?{API}', auth=self.auth,
                        label='Azure DevOps (leer el work item)')
        return (response.json() or {}).get('fields') or {}

    def _type_and_state(self, target, item_id) -> tuple[str, str]:
        fields = self._fields(target, item_id)
        return fields.get('System.WorkItemType') or 'Bug', fields.get('System.State') or ''

    def _states(self, target, item_type) -> dict[str, str]:
        response = call('GET', f'{self._project(target)}/_apis/wit/workitemtypes/{quote(item_type)}/states?{API}',
                        auth=self.auth, label='Azure DevOps (estados del tipo)')
        return {s.get('name'): s.get('category') for s in (response.json() or {}).get('value') or []}

    def state(self, target, item_id) -> dict:
        item_type, name = self._type_and_state(target, item_id)
        category = CATEGORIES.get(self._states(target, item_type).get(name), 'open')
        return {'name': name, 'category': category}

    def move(self, target, item_id, category) -> str:
        item_type, _ = self._type_and_state(target, item_id)
        states = self._states(target, item_type)
        wanted = DONE_STATES if category == 'done' else OPEN_STATES
        name = next((s for s in wanted if s in states), None) or next(
            (s for s, c in states.items() if CATEGORIES.get(c) == ('done' if category == 'done' else 'open')), None)
        if name is None:
            raise TrackerError(f'El tipo «{item_type}» no tiene un estado para «{category}»')
        self._put(target, item_id, 'System.State', name, 'cambiar el estado')
        return name

    def _put(self, target, item_id, field: str, value: str, what: str) -> dict:
        return call('PATCH', f'{self._item(target, item_id)}?{API}', auth=self.auth,
                    json=[{'op': 'add', 'path': f'/fields/{field}', 'value': value}],
                    headers={'Content-Type': 'application/json-patch+json'}, label=f'Azure DevOps ({what})').json() or {}

    def read(self, target, item_id) -> dict:
        fields = self._fields(target, item_id)
        state = fields.get('System.State') or ''
        return {'title': fields.get('System.Title') or '', 'state': state,
                'assigned_to': _person(fields.get('System.AssignedTo')),
                'states': [s for s in self._states(target, fields.get('System.WorkItemType') or 'Bug') if s != state]}

    def assign(self, target, item_id, who) -> str:
        item = self._put(target, item_id, 'System.AssignedTo', who.strip(), 'asignar')
        return _person((item.get('fields') or {}).get('System.AssignedTo')) or who.strip()

    def set_state(self, target, item_id, name) -> str:
        """Checked against the states its type has, so a typo is told before anything changes."""
        item_type, _ = self._type_and_state(target, item_id)
        states = self._states(target, item_type)
        chosen = next((s for s in states if s.casefold() == name.strip().casefold()), None)
        if chosen is None:
            raise TrackerError(f'«{name.strip()}» no es un estado de {item_type}. Los que tiene: {", ".join(states)}')
        self._put(target, item_id, 'System.State', chosen, 'cambiar el estado')
        return chosen


def _person(value) -> str:
    """An identity as the REST API answers it: an object, or its name in older servers."""
    if isinstance(value, dict):
        return value.get('displayName') or value.get('uniqueName') or ''
    return value or ''
