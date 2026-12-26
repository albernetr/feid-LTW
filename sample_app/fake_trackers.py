"""Stand-in for the two issue trackers, only what LTW calls: Azure DevOps (REST 7.1, under /{organization}/…) and Jira
Cloud (REST v3, under /rest/api/3/…), in one server. Items live in memory; every call is kept in `calls`, so a test sees
what reached «the tracker». A wrong token is refused (401) like the real ones do.
Run: python sample_app/fake_trackers.py [port] [token]"""
import base64
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import unquote, urlsplit

AZDO_STATES = [('New', 'Proposed'), ('Active', 'InProgress'), ('Resolved', 'Resolved'), ('Closed', 'Completed'),
               ('Removed', 'Removed')]
JIRA_STATUSES = {'11': ('Por hacer', 'new'), '21': ('En curso', 'indeterminate'), '31': ('Hecho', 'done')}
JIRA_TRANSITIONS = [{'id': k, 'name': n, 'to': {'name': n, 'statusCategory': {'key': c}}} for k, (n, c) in JIRA_STATUSES.items()]
PEOPLE = [{'accountId': 'acc-1', 'displayName': 'Ana QA', 'emailAddress': 'ana@ejemplo.com'}]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, payload=None):
        raw = json.dumps(payload if payload is not None else {}).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle(self):
        size = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(size) if size else b''
        try:
            body = json.loads(raw) if raw and 'json' in (self.headers.get('Content-Type') or '') else raw
        except ValueError:
            body = raw
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        self.server.calls.append({'method': self.command, 'path': path, 'query': parts.query, 'body': body})
        if self._token() != self.server.token:
            return self._send(401, {'message': 'Unauthorized'})
        handled = (self._jira if path.startswith('/rest/api/3/') else self._azdo)(path, parts.query, body)
        if handled is None:
            self._send(404, {'message': f'ruta desconocida: {self.command} {path}'})

    do_GET = do_POST = do_PUT = do_PATCH = _handle

    def _token(self):
        auth = self.headers.get('Authorization') or ''
        if not auth.startswith('Basic '):
            return None
        return base64.b64decode(auth[6:]).decode().split(':', 1)[1]

    # ------------------------------------------------------------------ Azure DevOps
    def _azdo(self, path, query, body):
        items, method = self.server.work_items, self.command
        if m := re.fullmatch(r'/([^/]+)/_apis/projects', path):
            return self._send(200, {'value': [{'name': p} for p in self.server.azdo_projects]})
        if m := re.fullmatch(r'/([^/]+)/_apis/projects/([^/]+)', path):
            if m[2] not in self.server.azdo_projects:
                return self._send(404, {'message': 'El proyecto no existe'})
            return self._send(200, {'name': m[2]})
        if m := re.fullmatch(r'/([^/]+)/([^/]+)/_apis/wit/workitems/\$([^/]+)', path):
            item_id = len(items) + 1
            fields = {op['path'].split('/')[-1]: op['value'] for op in body}
            items[item_id] = {'id': item_id, 'fields': {**fields, 'System.WorkItemType': m[3], 'System.State': 'New'},
                              'relations': []}
            return self._send(200, items[item_id])
        if m := re.fullmatch(r'/([^/]+)/([^/]+)/_apis/wit/attachments', path):
            name = query.split('fileName=')[1].split('&')[0]
            self.server.attachments.append({'name': unquote(name), 'size': len(body)})
            return self._send(201, {'url': f'http://adjuntos/{name}'})
        if m := re.fullmatch(r'/([^/]+)/([^/]+)/_apis/wit/workitemtypes/([^/]+)/states', path):
            return self._send(200, {'value': [{'name': n, 'category': c} for n, c in AZDO_STATES]})
        if m := re.fullmatch(r'/([^/]+)/([^/]+)/_apis/wit/workItems/(\d+)/comments', path):
            items[int(m[3])].setdefault('comments', []).append(body['text'])
            return self._send(200, {})
        if m := re.fullmatch(r'/([^/]+)/([^/]+)/_apis/wit/workitems/(\d+)', path):
            item = items.get(int(m[3]))
            if item is None:
                return self._send(404, {'message': 'El work item no existe'})
            if method == 'PATCH':
                for op in body:
                    if op['path'] == '/relations/-':
                        item['relations'].append(op['value'])
                    else:
                        value = op['value']
                        if op['path'].endswith('System.AssignedTo'):
                            value = {'displayName': value, 'uniqueName': value}
                        item['fields'][op['path'].split('/')[-1]] = value
            return self._send(200, item)
        return None

    # ------------------------------------------------------------------ Jira
    def _jira(self, path, query, body):
        issues, method = self.server.issues, self.command
        if path == '/rest/api/3/myself':
            return self._send(200, {'displayName': 'Tester de Jira'})
        if m := re.fullmatch(r'/rest/api/3/project/([^/]+)', path):
            return self._send(200, {'key': m[1], 'name': 'Proyecto de prueba'})
        if path == '/rest/api/3/user/search':
            wanted = unquote(query.split('query=')[1]).casefold()
            return self._send(200, [p for p in PEOPLE if wanted in (p['displayName'].casefold(), p['emailAddress'])])
        if path == '/rest/api/3/issue' and method == 'POST':
            key = f'{body["fields"]["project"]["key"]}-{len(issues) + 1}'
            issues[key] = {'fields': body['fields'], 'status': '11', 'comments': [], 'attachments': []}
            return self._send(201, {'key': key, 'id': str(len(issues))})
        if not (m := re.fullmatch(r'/rest/api/3/issue/([A-Z][A-Z0-9_]*-\d+)(/[a-z]+)?', path)):
            return None
        issue = issues.get(m[1])
        if issue is None:
            return self._send(404, {'errorMessages': ['Issue does not exist']})
        tail = m[2]
        if tail is None:
            name, category = JIRA_STATUSES[issue['status']]
            return self._send(200, {'key': m[1], 'fields': {'summary': issue['fields']['summary'],
                                                            'assignee': issue.get('assignee'),
                                                            'status': {'name': name, 'statusCategory': {'key': category}}}})
        if tail == '/transitions' and method == 'GET':
            return self._send(200, {'transitions': JIRA_TRANSITIONS})
        if tail == '/transitions':
            issue['status'] = body['transition']['id']
            return self._send(204)
        if tail == '/comment':
            issue['comments'].append(body['body'])
            return self._send(201, {})
        if tail == '/attachments':
            issue['attachments'].append(len(body))
            self.server.attachments.append({'name': m[1], 'size': len(body)})
            return self._send(200, [{}])
        if tail == '/assignee':
            issue['assignee'] = next({'displayName': p['displayName']} for p in PEOPLE if p['accountId'] == body['accountId'])
            return self._send(204)
        return None


class FakeTrackers:
    def __init__(self, port=0, token='pat-de-prueba', azdo_projects=('fwt',)):
        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.server.token, self.server.azdo_projects = token, list(azdo_projects)
        self.server.calls, self.server.attachments, self.server.work_items, self.server.issues = [], [], {}, {}
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server.server_port}'

    @property
    def calls(self):
        return self.server.calls

    @property
    def work_items(self):
        return self.server.work_items

    @property
    def issues(self):
        return self.server.issues

    @property
    def attachments(self):
        return self.server.attachments

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


if __name__ == '__main__':
    with FakeTrackers(int(sys.argv[1]) if len(sys.argv) > 1 else 8798, *sys.argv[2:3]) as fake:
        print('Azure DevOps y Jira simulados en', fake.url, '(Ctrl+C para salir)')
        try:
            fake.thread.join()
        except KeyboardInterrupt:
            pass
