"""A headless browser that loads pages as someone would see them (CR-6): it waits for the network to settle, so what
client-side routing draws is there, and reads the title, the visible text and the rendered links."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from ..domain.views import PageLoad
from .playwright_driver import use_system_browsers

TEXT_LIMIT = 3000
PageLoader = Callable[[str], PageLoad]


@contextmanager
def open_pages(timeout_ms: int) -> Iterator[PageLoader]:
    """One browser for several loads. A load that cannot navigate raises; the browser closes on leaving."""
    use_system_browsers()
    from playwright.sync_api import sync_playwright   # looked up on every call: tests replace it
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(timeout_ms)

            def load(url: str) -> PageLoad:
                response = page.goto(url, wait_until='networkidle')
                return PageLoad(status=response.status if response else None, title=page.title() or '',
                                text=_quietly(lambda: page.inner_text('body')[:TEXT_LIMIT], ''),
                                links=tuple(h for h in _quietly(lambda: page.eval_on_selector_all(
                                    'a[href]', 'els => els.map(e => e.getAttribute("href"))'), []) if h))
            yield load
        finally:
            browser.close()


def _quietly(read, fallback):
    try:
        return read()
    except Exception:
        return fallback
