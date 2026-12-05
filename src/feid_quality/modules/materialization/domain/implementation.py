"""`TestImplementation` and its `ImplementationStep` entities (domain-model.md section 3.2, A4): how a test is
carried out. Each step holds its technical part: an HTTP request with its assertions and extractions, a browser
action, or a conversation turn over HTTP.

An implementation may stand on its own (E6.2b, A′): a request saved from the workbench needs only a title (P10)
and becomes a test as soon as it has an assertion, without being copied anywhere. When it IMPLEMENTS a test
specification it points to it and to the version it implements, and each of its steps may point to the
`TestStep` it carries out. A specification may have several implementations; its own one (one technical step per
test step, written from its screen) has a stable id. Whether a specification is automated is derived."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.auth import clean_auth
from feid_quality.shared_kernel.errors import InvalidValue
from feid_quality.shared_kernel.http import HTTP_METHODS  # noqa: F401  (re-exported)

from .assertions import clean_assertions, clean_extractions


class StepKind(str, enum.Enum):
    MANUAL = 'MANUAL'
    HTTP = 'HTTP'
    UI = 'UI'
    CONVERSATION = 'CONVERSATION'


# The proof of a trial run (the technical part exactly as it last passed): kept as given, never edited by hand.
PROOF_KEYS = ('last_run_status', 'last_run_environment_id', 'last_run_snapshot')
# State of an exploration that started from this implementation (a conversation in progress): kept with it until
# the exploration context moves, but never part of its content, so it never makes a new version.
EPHEMERAL_ATTRIBUTES = ('chat_session',)
TITLE_MAX = 250


def _pairs(value, where: str) -> dict:
    if value in (None, ''):
        return {}
    if not isinstance(value, dict):
        raise InvalidValue(f'{where}: se esperaba un objeto de nombre → valor')
    return {str(k).strip(): '' if v is None else str(v) for k, v in value.items() if str(k or '').strip()}


def _http(technical: dict) -> dict:
    method = str(technical.get('method') or 'GET').upper()
    if method not in HTTP_METHODS:
        raise InvalidValue(f'Método HTTP no admitido: {method}')
    cleaned = {'method': method, 'path': str(technical.get('path') or '').strip(),
               'headers': _pairs(technical.get('headers'), 'headers'), 'query': _pairs(technical.get('query'), 'query'),
               'variables': _pairs(technical.get('variables'), 'variables'), 'body': technical.get('body'),
               'extract': clean_extractions(technical.get('extract')),
               'assertions': clean_assertions(technical.get('assertions'))}
    timeout = technical.get('timeout')
    if timeout not in (None, ''):
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            raise InvalidValue('El tiempo de espera debe ser numérico') from None
        if timeout <= 0:
            raise InvalidValue('El tiempo de espera debe ser mayor que cero')
        cleaned['timeout'] = int(timeout) if timeout == int(timeout) else timeout
    if technical.get('follow_redirects'):   # kept only when on: what already exists does not change
        cleaned['follow_redirects'] = True
    if technical.get('verify_tls') is False:   # the certificate is not checked: kept only when so
        cleaned['verify_tls'] = False
    mode = str(technical.get('body_mode') or 'json')
    if mode not in BODY_MODES:
        raise InvalidValue(f'Tipo de cuerpo no admitido: {mode}')
    if mode != 'json':     # JSON is what every request had: only another kind is kept
        cleaned['body_mode'] = mode
        cleaned['body'] = _body_of(mode, technical.get('body'))
    auth = clean_auth(technical.get('auth'), inheritable=True)
    if auth['type'] != 'inherit':   # its own authentication; inheriting the environment's is the default
        cleaned['auth'] = auth
    path_params = {k: v for k, v in _pairs(technical.get('path_params'), 'path_params').items() if v.strip()}
    if path_params:   # the values of the :name segments of the path
        cleaned['path_params'] = path_params
    disabled = {section: _pairs(rows, f'disabled.{section}') for section, rows in (technical.get('disabled') or {}).items()
                if section in DESCRIBED and rows}
    if disabled:   # rows switched off: kept with the test, never sent
        cleaned['disabled'] = disabled
    descriptions = _descriptions(technical.get('descriptions'), cleaned)
    if descriptions:
        cleaned['descriptions'] = descriptions
    return cleaned


DESCRIBED = ('headers', 'query', 'variables')
BODY_MODES = ('json', 'text', 'xml', 'form', 'multipart', 'graphql', 'none')


def _body_of(mode: str, body):
    """The body in the shape of its kind: text for text and XML, name → value for a form, parts for multipart,
    {query, variables} for GraphQL, nothing for none."""
    if mode == 'none' or body in (None, ''):
        return None
    if mode in ('text', 'xml'):
        if not isinstance(body, str):
            raise InvalidValue('El cuerpo de texto debe ser texto')
        return body
    if mode == 'form':
        return _pairs(body, 'body')
    if mode == 'multipart':
        if not isinstance(body, list) or not all(isinstance(p, dict) and str(p.get('name') or '').strip() for p in body):
            raise InvalidValue('multipart: se esperaba una lista de partes {name, value} o {name, attachment_id}')
        return [{k: v for k, v in part.items() if k in ('name', 'value', 'attachment_id', 'filename', 'content_type', 'size')}
                for part in body]
    if not isinstance(body, dict) or not isinstance(body.get('query', ''), str):
        raise InvalidValue('GraphQL: se esperaba {query, variables}')
    variables = body.get('variables') or {}
    if not isinstance(variables, dict):
        raise InvalidValue('GraphQL: las variables deben ser un objeto JSON')
    return {'query': body.get('query') or '', 'variables': variables}


def _descriptions(value, cleaned: dict) -> dict:
    """What each header, query field or variable is for: {section: {name: text}}, only for names the request has
    and texts that say something (kept apart from the values, which the engine sends as they are)."""
    if value in (None, ''):
        return {}
    if not isinstance(value, dict):
        raise InvalidValue('descriptions: se esperaba un objeto {headers|query|variables: {nombre: texto}}')
    found = {}
    for section in DESCRIBED:
        texts = value.get(section) or {}
        if not isinstance(texts, dict):
            raise InvalidValue(f'descriptions.{section}: se esperaba un objeto de nombre → texto')
        kept = {name: str(text).strip()[:500] for name, text in texts.items()
                if (name in cleaned[section] or name in (cleaned.get('disabled') or {}).get(section, {}))
                and str(text or '').strip()}
        if kept:
            found[section] = kept
    return found


def _ui(technical: dict) -> dict:
    action = str(technical.get('action') or '').strip()
    if not action:
        raise InvalidValue('Un paso de navegador necesita una acción')
    cleaned = {'action': action}
    locator = technical.get('locator')
    if isinstance(locator, dict) and str(locator.get('by') or '').strip():
        # by/value/role are what every locator has; the rest (exact, nth, first, frame…) is kept as given
        cleaned['locator'] = {**locator, 'by': str(locator['by']).strip(),
                              'value': str(locator.get('value') or '').strip(),
                              'role': str(locator.get('role') or '').strip()}
    for key in ('value', 'expected', 'url'):
        v = str(technical.get(key) or '').strip()
        if v:
            cleaned[key] = v
    return cleaned


def clean_technical(kind: StepKind, technical: dict | None) -> dict:
    """The technical part in its canonical shape for the step kind; assertion and extraction rules are checked
    against the catalog. A proof of a trial run is kept as given."""
    technical = dict(technical or {})
    if kind is StepKind.MANUAL:
        return {}
    proof = {k: technical[k] for k in PROOF_KEYS if k in technical}
    if kind is StepKind.HTTP:
        return {**_http(technical), **proof}
    if kind is StepKind.UI:
        return {**_ui(technical), **proof}
    chat = technical.get('chat')
    if chat is not None and not isinstance(chat, dict):
        raise InvalidValue('La configuración de la conversación debe ser un objeto')
    return {**_http(technical), 'chat': dict(chat or {}), **proof}   # a conversation turn travels over HTTP


@dataclasses.dataclass(frozen=True)
class ImplementationStep:
    id: str
    position: int
    test_step_id: str | None = None     # the TestStep it carries out, when it implements a specification
    kind: StepKind = StepKind.MANUAL
    technical: dict = dataclasses.field(default_factory=dict)

    def snapshot(self) -> dict:
        return {'id': self.id, 'position': self.position, 'test_step_id': self.test_step_id, 'kind': self.kind.value,
                'technical': self.technical}


@dataclasses.dataclass(frozen=True)
class TestImplementation:
    __test__ = False
    id: str
    project_id: str
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    title: str = ''                     # a specification's own implementation takes the specification's title
    specification_id: str | None = None
    specification_version: int | None = None
    environment_id: str | None = None   # where it runs by default (it may be deleted later)
    tags: tuple[str, ...] = ()
    settings: dict = dataclasses.field(default_factory=dict)      # how it runs: timeouts, recording
    attributes: dict = dataclasses.field(default_factory=dict)    # anything else it carries (origin, hints, notes)
    steps: tuple[ImplementationStep, ...] = ()

    @property
    def kind(self) -> StepKind:
        """The kind of its technical steps: MANUAL when there are none, the shared kind otherwise; a mixed
        implementation answers the kind of its first technical step."""
        technical = [s.kind for s in self.steps if s.kind is not StepKind.MANUAL]
        return technical[0] if technical else StepKind.MANUAL

    @property
    def automated(self) -> bool:
        return any(s.kind is not StepKind.MANUAL for s in self.steps)

    @property
    def standalone(self) -> bool:
        return self.specification_id is None

    def snapshot(self) -> dict:
        return {'title': self.title, 'specification_id': self.specification_id,
                'specification_version': self.specification_version, 'environment_id': self.environment_id,
                'tags': list(self.tags), 'settings': self.settings, 'attributes': self.attributes,
                'steps': [s.snapshot() for s in self.steps]}

    def content(self) -> dict:
        """The snapshot without the proofs of trial runs and the state of explorations: what makes a version."""
        snapshot = self.snapshot()
        snapshot['attributes'] = {k: v for k, v in snapshot['attributes'].items() if k not in EPHEMERAL_ATTRIBUTES}
        for step in snapshot['steps']:
            step['technical'] = {k: v for k, v in step['technical'].items() if k not in PROOF_KEYS}
        return snapshot

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'TestImplementation':
        """A new version when the content changes (implementing a newer version of the specification included);
        the same object when nothing changes. A new proof or exploration state is kept without a new version."""
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        if updated.content() == self.content():
            return dataclasses.replace(updated, updated_at=at)
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)


def clean_title(title) -> str:
    title = str(title or '').strip()
    if not title:
        raise InvalidValue('El nombre de la implementación es obligatorio')
    if len(title) > TITLE_MAX:
        raise InvalidValue(f'El nombre admite hasta {TITLE_MAX} caracteres')
    return title


def clean_tags(tags) -> tuple[str, ...]:
    if tags in (None, ''):
        return ()
    if not isinstance(tags, (list, tuple)):
        raise InvalidValue('tags: se esperaba una lista')
    seen = []
    for tag in tags:
        tag = str(tag or '').strip()
        if tag and tag not in seen:
            seen.append(tag)
    return tuple(seen)


def clean_object(value, where: str) -> dict:
    if value in (None, ''):
        return {}
    if not isinstance(value, dict):
        raise InvalidValue(f'{where}: se esperaba un objeto')
    return dict(value)
