"""`DefectDispatch` (E6.4b): each delivery of a defect to an external tracker (a work item of Azure DevOps, an issue
of Jira) and the state reflected from it. What is sent is built here from the defect itself — its title, the fields
of its schema and its frozen evidence — so a preview shows exactly what leaves."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import html
import json

from .defect import SEVERITY_LABELS, Defect


class DispatchStatus(str, enum.Enum):
    PENDING = 'PENDING'
    SENT = 'SENT'          # created (or linked) in the tracker
    FAILED = 'FAILED'      # the tracker refused it; nothing was created
    SYNCED = 'SYNCED'      # its state was read back at least once


class ExternalCategory(str, enum.Enum):
    OPEN = 'open'
    RESOLVED = 'resolved'
    DONE = 'done'
    REMOVED = 'removed'


@dataclasses.dataclass(frozen=True)
class DefectDispatch:
    id: str
    defect_id: str
    connector_id: str
    target: str                         # the tracker's project (Azure DevOps) or project key (Jira)
    status: DispatchStatus
    dispatched_by: str
    dispatched_at: dt.datetime
    external_id: str | None = None
    external_url: str | None = None
    external_status: str = ''           # the tracker's own name of the state (Active, Resolved, Done…)
    external_category: str = ''         # open, resolved, done, removed
    linked: bool = False                # linked to an item that already existed, instead of creating one
    error: str = ''
    last_synced_at: dt.datetime | None = None

    @property
    def fixed_outside(self) -> bool:
        """The tracker says it is fixed: Resolved/Done/Closed."""
        return self.external_category in (ExternalCategory.RESOLVED.value, ExternalCategory.DONE.value)


def shown_attributes(defect: Defect, labels: dict[str, str]) -> list[tuple[str, str]]:
    """[(label, text)] of what its schema's fields say, in the schema's order, without the empty ones."""
    attributes = defect.attributes or {}
    ordered = [k for k in labels if k in attributes] + [k for k in attributes if k not in labels]
    return [(labels.get(k) or k.replace('_', ' ').capitalize(), _text(attributes[k])) for k in ordered
            if attributes[k] not in (None, '', [], {})]


def _text(value) -> str:
    if isinstance(value, bool):
        return 'Sí' if value else 'No'
    if isinstance(value, dict):   # an item of a check list, or an object
        return _text(value['text']) if 'text' in value else ', '.join(f'{k}: {_text(v)}' for k, v in value.items())
    return '\n'.join(_text(v) for v in value) if isinstance(value, (list, tuple)) else str(value)


def content(defect: Defect, field_labels: dict[str, str] | None = None) -> dict:
    """What is sent: {title, text, html}. The evidence attachments go apart, only if the policy allows them."""
    brief = defect.failure_brief or {}
    sections: list[tuple[str, str]] = []
    if defect.description:
        sections.append(('Descripción', defect.description))
    sections += shown_attributes(defect, field_labels or {})
    if brief:
        request, response = brief.get('request') or {}, brief.get('response') or {}
        if request:
            sections.append(('Petición', f'{request.get("method") or ""} {request.get("url") or ""}'.strip()))
        if response:
            sections.append(('Respuesta', f'HTTP {response.get("status") or "—"} en {response.get("duration_ms") or "—"} ms'))
        failed = (brief.get('expected') or {}).get('failed') or []
        if failed:
            sections.append(('Lo que falló', '\n'.join(
                f'- {f.get("assertion")}: {json.dumps(f.get("actual"), ensure_ascii=False)[:300]}' for f in failed)))
        if brief.get('error'):
            sections.append(('Error', str(brief['error'])))
        if (brief.get('repro') or {}).get('curl'):
            sections.append(('Cómo reproducirlo', brief['repro']['curl']))
    header = f'Defecto {defect.code or ""} reportado desde LTW · severidad {SEVERITY_LABELS[defect.severity]}'
    text = '\n\n'.join([header] + [f'{title}:\n{body}' for title, body in sections])
    markup = ''.join([f'<p><b>{html.escape(header)}</b></p>'] +
                     [f'<h3>{html.escape(title)}</h3><pre>{html.escape(body)}</pre>' for title, body in sections])
    title = f'{defect.code}: {defect.title}' if defect.code else defect.title
    return {'title': title, 'text': text, 'html': markup}
