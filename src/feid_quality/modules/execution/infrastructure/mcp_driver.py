"""`UiDriver` over the person's own Chrome, through the Playwright MCP bridge opened from Ambientes. The tools take the
same locators as Playwright, so a step means the same here as in the Playwright driver. Two differences: no trace or video
is kept, and a navigation to a host outside the allowed ones cannot be blocked, so the run stops as soon as the page is
outside, before doing anything else there."""
from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from feid_quality.platform.mcp.bridge import bridge_url
from feid_quality.platform.mcp.client import McpError, McpSession, McpToolError, image_of, text_of

from ..domain.environment_configuration import DEFAULT_BRIDGE_PORT
from ..domain.ui import resolve_url

ANSWER_TIMEOUT = 90.0       # seconds: a navigation may take 60 in the server
POLL = 0.2
MISSING = 'does not match any elements'
VISIBLE = ('(el) => { const box = el.getBoundingClientRect(); return box.width > 0 && box.height > 0 '
           '&& getComputedStyle(el).visibility !== "hidden" }')
_NOISE = re.compile(r'\x1b\[[0-9;]*m|^#+ Error\s*|browserBackend\.callTool:\s*')


def _text(value) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _call(method: str, first, **options) -> str:
    given = ', '.join(f'{name}: {"true" if value is True else _text(value)}' for name, value in options.items())
    return f'{method}({_text(first)}, {{ {given} }})' if given else f'{method}({_text(first)})'


def locator(spec: dict) -> str:
    """The step's locator as the Playwright expression the tools take."""
    by, value, exact = spec.get('by'), spec.get('value', ''), {'exact': True} if spec.get('exact') else {}
    if by == 'role':
        found = _call('getByRole', spec['role'], **({'name': spec['name']} if spec.get('name') else {}), **exact)
    elif by == 'testid':
        found = _call('getByTestId', value)
    elif by in ('label', 'text', 'placeholder'):
        found = _call(f'getBy{by.capitalize()}', value, **exact)
    else:
        raise ValueError(f'Locator no soportado: {by}')
    if spec.get('frame'):
        found = f'{_call("frameLocator", spec["frame"])}.{found}'
    if spec.get('first'):
        return f'{found}.first()'
    return f'{found}.nth({int(spec["nth"])})' if spec.get('nth') is not None else found


def _called(spec: dict) -> str:
    return str(spec.get('name') or spec.get('value') or spec.get('role') or 'elemento')


class _Page:
    """The tab the bridge drives."""

    def __init__(self, session: McpSession, timeout_ms: int) -> None:
        self._session, self._timeout = session, timeout_ms / 1000

    def tool(self, name: str, **arguments) -> dict:
        return self._session.call_tool(name, arguments)

    def waiting(self, name: str, **arguments) -> dict:
        """The element may take a while to be there, or to be ready to be acted on."""
        deadline = time.monotonic() + self._timeout
        while True:
            try:
                return self.tool(name, **arguments)
            except McpToolError as exc:
                if not (MISSING in str(exc) or 'TimeoutError' in str(exc)) or time.monotonic() >= deadline:
                    raise
            time.sleep(POLL)

    def read(self, function: str, spec: dict | None = None, *, wait: bool = True):
        target = {'target': locator(spec), 'element': _called(spec)} if spec else {}
        answered = text_of((self.waiting if wait and spec else self.tool)('browser_evaluate', function=function, **target))
        found = re.search(r'^### Result\n(.*)$', answered, re.M)
        return json.loads(found.group(1)) if found else None

    def until(self, read: Callable, done: Callable[[object], bool]):
        deadline = time.monotonic() + self._timeout
        value = read()
        while not done(value) and time.monotonic() < deadline:
            time.sleep(POLL)
            value = read()
        return value

    def url(self) -> str:
        return self.read('() => location.href') or ''

    def visible(self, spec: dict) -> bool:
        try:
            return bool(self.read(VISIBLE, spec, wait=False))
        except McpToolError as exc:
            if MISSING in str(exc):
                return False
            raise

    def stay_inside(self, hosts: set[str]) -> None:
        url = self.url()
        if urlparse(url).hostname not in hosts:
            raise ValueError(f'La página está fuera del host autorizado ({url[:200]}).')

    def capture(self, path: Path, *, full: bool) -> bool:
        try:
            image = image_of(self.tool('browser_take_screenshot', type='png', scale='css', **({'fullPage': True} if full else {})))
        except McpError:
            return False
        if image:
            path.write_bytes(base64.b64decode(image))
        return bool(image)


def _act(page: _Page, step: dict, base: str, hosts: set[str]) -> None:
    action, spec = step['action'], step.get('locator')
    if action == 'navigate':
        page.tool('browser_navigate', url=resolve_url(base, step['url'], hosts))
        return
    page.stay_inside(hosts)
    if action == 'assert_url':
        url = page.url()
        if step['expected'] not in url:
            raise AssertionError(f'URL actual «{url}» no contiene «{step["expected"]}»')
    elif action in ('wait_visible', 'assert_visible', 'assert_not_visible'):
        wanted = action != 'assert_not_visible'
        if page.until(lambda: page.visible(spec), lambda found: found == wanted) != wanted:
            raise AssertionError(f'El elemento «{_called(spec)}» no quedó {"visible" if wanted else "oculto"} a tiempo')
    elif action == 'assert_text':
        text = page.until(lambda: page.read('(el) => el.innerText', spec) or '', lambda t: step['expected'] in t)
        if step['expected'] not in text:
            raise AssertionError(f'Texto esperado «{step["expected"]}» no encontrado en «{text[:80]}»')
    elif action == 'assert_value':
        expected = str(step['expected'])
        if page.until(lambda: page.read('(el) => el.value', spec), lambda v: v == expected) != expected:
            raise AssertionError('Valor distinto del esperado')
    else:
        _use(page, action, {'target': locator(spec), 'element': _called(spec)}, step)


def _use(page: _Page, action: str, at: dict, step: dict) -> None:
    if action == 'click':
        page.waiting('browser_click', **at)
    elif action == 'fill':
        page.waiting('browser_type', **at, text=str(step['value']))
    elif action == 'press':
        page.read('(el) => { el.focus(); return true }', step['locator'])
        page.tool('browser_press_key', key=str(step['value']))
    elif action in ('check', 'uncheck'):
        page.waiting('browser_fill_form', fields=[{**at, 'name': at['element'], 'type': 'checkbox',
                                                   'value': 'true' if action == 'check' else 'false'}])
    elif action == 'select_option':
        page.waiting('browser_select_option', **at, values=[str(step['value'])])
    else:
        raise ValueError(f'Acción no soportada: {action}')


class McpDriver:
    def __init__(self, evidence_dir: Callable[[], Path]) -> None:
        self._evidence_dir = evidence_dir

    def run(self, execution_id, steps, base, hosts, settings, environment, record) -> None:
        port = environment.get('ui_mcp_port') or DEFAULT_BRIDGE_PORT
        session = McpSession(bridge_url(port), timeout=ANSWER_TIMEOUT)
        try:
            session.open()
        except McpError as exc:
            session.close()
            raise ValueError(f'No se pudo conectar al puente MCP (puerto {port}): ábrelo primero desde Ambientes → '
                             f'«Extensión de Chrome (MCP)». ({exc})') from exc
        try:
            page = _Page(session, int(settings.get('timeout_ms', 10000)))
            self._steps(page, execution_id, steps, base, hosts, settings, record)
            shot = self._evidence_dir() / f'{execution_id}.png'
            if page.capture(shot, full=True):
                record['screenshot'] = shot.name
        finally:
            session.close()      # the tab belongs to the person: it stays open

    def _steps(self, page: _Page, execution_id, steps, base, hosts, settings, record) -> None:
        try:
            for index, step in enumerate(steps):
                outcome = {'index': index, 'action': step['action']}
                record['steps'].append(outcome)
                try:
                    _act(page, step, base, hosts)
                    outcome['passed'] = True
                finally:
                    if settings.get('record_step_screenshots'):
                        shot = self._evidence_dir() / f'{execution_id}-step{index}.png'
                        if page.capture(shot, full=False):
                            outcome['screenshot'] = shot.name
            page.stay_inside(hosts)
            record['status'] = 'passed'
        except Exception as exc:
            if record['steps']:
                record['steps'][-1]['passed'] = False
            record['status'] = 'failed'
            message = _NOISE.sub('', str(exc)).strip() if isinstance(exc, McpToolError) else str(exc)
            record['error'] = f'{type(exc).__name__}: {message}'[:700]
