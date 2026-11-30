"""Issue tracker clients (E6.4b): Azure DevOps and Jira Cloud behind one interface, so a defect can be dispatched,
its state read and the verification written back. They know no module (R7): plain values in, plain dicts out.

`client_for(provider, settings, endpoint, token)` answers a client with:
- `test()` → a short description of who/where it connected to; `test_target(target)` → the same of its project there;
- `create(target, item_type, title, body_html, body_text, severity, priority, labels)` → {id, url, state};
- `attach(target, item_id, filename, content, media_type)`;
- `comment(target, item_id, html, text)`;
- `state(target, item_id)` → {name, category} with category one of open, resolved, done, removed;
- `move(target, item_id, category)` → the new state's name (category `done` or `open`);
- `read(target, item_id)` → {title, state, assigned_to, states (the ones it may go to)};
- `assign(target, item_id, who)` → whom it was assigned to; `set_state(target, item_id, name)` → the state's name;
- `url(target, item_id)`.
Errors are `TrackerError` with a message meant for a person."""
from __future__ import annotations

from .base import TrackerError
from .azure_devops import AzureDevOpsClient
from .jira import JiraClient

PROVIDERS = {'azure_devops': AzureDevOpsClient, 'jira': JiraClient}


def client_for(provider: str, settings: dict, endpoint: str | None, token: str | None):
    if provider not in PROVIDERS:
        raise TrackerError(f'Proveedor de gestor de defectos desconocido: {provider}')
    if not token:
        raise TrackerError('No encuentro el secreto del conector (token o PAT) en el almacén del sistema ni como '
                           'variable de entorno')
    return PROVIDERS[provider](settings or {}, endpoint, token)


__all__ = ['TrackerError', 'AzureDevOpsClient', 'JiraClient', 'PROVIDERS', 'client_for']
