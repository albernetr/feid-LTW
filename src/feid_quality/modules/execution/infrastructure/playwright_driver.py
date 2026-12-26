"""`UiDriver` over Playwright (E6.3b).

- Headless: an isolated browser per test, with the captured session of the environment if there is one (a login
  behind SSO/MFA cannot be scripted), tracing kept only on failure and video only when the test asks for it.
- Live: a real browser someone left open and logged in on purpose (identity providers that bind the session to
  the browser, not only to the cookie). A NEW tab is opened in it and only that tab is closed afterwards.

Navigations to a host outside the allowed ones are blocked at network level."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from ..domain.environment_configuration import DEFAULT_LIVE_PORT
from ..domain.ui import resolve_url


def use_system_browsers() -> None:
    """Frozen (PyInstaller) builds look for Chromium inside the bundle; use the standard Playwright cache."""
    if not getattr(sys, 'frozen', False) or os.environ.get('PLAYWRIGHT_BROWSERS_PATH'):
        return
    if sys.platform == 'win32':
        cache = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local'),
                             'ms-playwright')
    elif sys.platform == 'darwin':
        cache = os.path.expanduser('~/Library/Caches/ms-playwright')
    else:
        cache = os.path.expanduser('~/.cache/ms-playwright')
    os.environ['PLAYWRIGHT_BROWSERS_PATH'] = cache


def build_locator(page, spec: dict):
    locator = _base_locator(page, spec)
    if spec.get('first'):
        return locator.first
    if spec.get('nth') is not None:
        return locator.nth(int(spec['nth']))
    return locator


def _base_locator(page, spec: dict):
    frame_selector = spec.get('frame')
    if frame_selector:
        page = page.frame_locator(frame_selector)   # a FrameLocator exposes the same get_by_* methods as a Page
    kind = spec.get('by')
    value = spec.get('value', '')
    exact = bool(spec.get('exact', False))   # Playwright default: case-insensitive substring match
    if kind == 'label':
        return page.get_by_label(value, exact=exact)
    if kind == 'text':
        return page.get_by_text(value, exact=exact)
    if kind == 'role':
        return page.get_by_role(spec['role'], name=spec.get('name') or None, exact=exact)
    if kind == 'testid':
        return page.get_by_test_id(value)
    if kind == 'placeholder':
        return page.get_by_placeholder(value, exact=exact)
    raise ValueError('Locator no soportado: ' + str(kind))


def _wait_until(read, done, timeout_ms: int):
    deadline = time.monotonic() + timeout_ms / 1000
    value = read()
    while not done(value) and time.monotonic() < deadline:
        time.sleep(0.1)
        value = read()
    return value


def _act(page, step: dict, base: str, hosts: set[str], timeout_ms: int) -> None:
    action = step['action']
    if action == 'navigate':
        page.goto(resolve_url(base, step['url'], hosts), wait_until='domcontentloaded')
        return
    if action == 'assert_url':
        if step['expected'] not in page.url:
            raise AssertionError(f'URL actual «{page.url}» no contiene «{step["expected"]}»')
        return
    loc = build_locator(page, step['locator'])
    if action == 'click':
        loc.click()
    elif action == 'fill':
        loc.fill(str(step['value']))
    elif action == 'press':
        loc.press(str(step['value']))
    elif action == 'check':
        loc.check()
    elif action == 'uncheck':
        loc.uncheck()
    elif action == 'select_option':
        loc.select_option(str(step['value']))
    elif action in ('wait_visible', 'assert_visible'):
        loc.wait_for(state='visible')
    elif action == 'assert_not_visible':
        loc.wait_for(state='hidden')
    elif action == 'assert_text':
        text = _wait_until(loc.inner_text, lambda t: step['expected'] in t, timeout_ms)
        if step['expected'] not in text:
            raise AssertionError(f'Texto esperado «{step["expected"]}» no encontrado en «{text[:80]}»')
    elif action == 'assert_value':
        expected = str(step['expected'])
        if _wait_until(loc.input_value, lambda v: v == expected, timeout_ms) != expected:
            raise AssertionError('Valor distinto del esperado')


class PlaywrightDriver:
    def __init__(self, evidence_dir: Callable[[], Path], session_state: Callable[[str], dict | None],
                 live: bool = False, live_port: int = DEFAULT_LIVE_PORT) -> None:
        self._evidence_dir, self._session_state = evidence_dir, session_state
        self._live, self._live_port = live, live_port

    def run(self, execution_id, steps, base, hosts, settings, environment, record) -> None:
        use_system_browsers()
        from playwright.sync_api import sync_playwright   # looked up on every run: tests replace it
        evidence = self._evidence_dir()
        timeout_ms = int(settings.get('timeout_ms', 10000))
        browser = context = None
        video_dir = None
        try:
            with sync_playwright() as p:
                if self._live:
                    port = environment.get('ui_live_port') or self._live_port
                    try:
                        browser = p.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
                    except Exception as exc:
                        raise ValueError(f'No se pudo conectar al navegador en vivo (puerto {port}): ábrelo primero '
                                         f'desde Ambientes → «Navegador en vivo». ({exc})') from exc
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    page = context.new_page()
                else:
                    browser = p.chromium.launch(headless=True)
                    state = self._session_state(environment['id']) if environment.get('id') else None
                    video_dir = tempfile.mkdtemp(prefix='ltw-video-') if settings.get('record_video') else None
                    options = {'accept_downloads': False, 'storage_state': state}
                    if video_dir:
                        options['record_video_dir'] = video_dir
                        options['record_video_size'] = {'width': 1280, 'height': 720}
                    context = browser.new_context(**options)
                    context.tracing.start(screenshots=True, snapshots=True)
                    page = context.new_page()
                page.set_default_timeout(timeout_ms)

                def guard(route):
                    if route.request.is_navigation_request() and urlparse(route.request.url).hostname not in hosts:
                        route.abort()
                    else:
                        route.continue_()
                page.route('**/*', guard)
                self._steps(page, execution_id, steps, base, hosts, settings, timeout_ms, evidence, record)
                try:
                    record['page'] = {'url': page.url, 'title': page.title()}   # where the run ended (the failure brief)
                except Exception:
                    pass
                shot = evidence / f'{execution_id}.png'
                try:
                    page.screenshot(path=str(shot), full_page=True)
                    record['screenshot'] = shot.name
                except Exception:
                    pass
                if self._live:
                    page.close()   # the browser and its other tabs belong to the person: never touched
                else:
                    self._close(context, page, execution_id, evidence, video_dir, record)
                    browser.close()
                browser = None
        finally:
            if browser is not None and not self._live:
                try:
                    browser.close()
                except Exception:
                    pass
            if video_dir:
                shutil.rmtree(video_dir, ignore_errors=True)

    @staticmethod
    def _steps(page, execution_id, steps, base, hosts, settings, timeout_ms, evidence, record) -> None:
        try:
            for index, step in enumerate(steps):
                outcome = {'index': index, 'action': step['action']}
                record['steps'].append(outcome)
                try:
                    _act(page, step, base, hosts, timeout_ms)
                    outcome['passed'] = True
                finally:
                    # on demand: one more capture per step, including the one that broke the run
                    if settings.get('record_step_screenshots'):
                        step_shot = evidence / f'{execution_id}-step{index}.png'
                        try:
                            page.screenshot(path=str(step_shot))
                            outcome['screenshot'] = step_shot.name
                        except Exception:
                            pass
            record['status'] = 'passed'
        except Exception as exc:
            if record['steps']:
                record['steps'][-1]['passed'] = False
            record['status'] = 'failed'
            record['error'] = f'{type(exc).__name__}: {str(exc)}'[:700]

    @staticmethod
    def _close(context, page, execution_id, evidence, video_dir, record) -> None:
        if record.get('status') != 'passed':
            trace = evidence / f'{execution_id}-trace.zip'
            try:
                context.tracing.stop(path=str(trace))
                record['trace'] = trace.name
            except Exception:
                pass
        else:
            context.tracing.stop()
        context.close()
        if video_dir:
            try:
                source = Path(page.video.path())   # written only once the context is closed
                target = evidence / f'{execution_id}.webm'
                if source.exists():
                    shutil.move(str(source), str(target))
                    record['video'] = target.name
            except Exception:
                pass
