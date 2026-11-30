"""Checking a view and finding views with a real browser (CR-6). `pages(timeout_ms)` is the browser port: a context
that yields a loader of one URL (`PageLoad`), raising when it cannot navigate."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager

from ..domain.views import Crawl, PageLoad, origin_of, view_verdict

Pages = Callable[[int], AbstractContextManager[Callable[[str], PageLoad]]]
CHECK_TIMEOUT_MS = 10000
CRAWL_TIMEOUT_MS = 8000


def check_view(url: str, pages: Pages, timeout_ms: int = CHECK_TIMEOUT_MS) -> dict:
    """{ok, status, looks_missing, title, detail}; a browser that cannot load the page is a failed check, not an error."""
    try:
        with pages(timeout_ms) as load:
            return view_verdict(load(url))
    except Exception as exc:
        return {'ok': False, 'status': None, 'looks_missing': False, 'title': '', 'detail': str(exc) or type(exc).__name__}


def crawl(walk: Crawl, base_url: str, max_pages: int, batch: int, pages: Pages,
          timeout_ms: int = CRAWL_TIMEOUT_MS) -> Crawl:
    """Walks up to `batch` more pages with one browser. A page that does not load is skipped; a browser that cannot
    start raises."""
    origin = origin_of(base_url)
    with pages(timeout_ms) as load:
        for _ in range(batch):
            if walk.done(max_pages):
                break
            path = walk.next_path()
            try:
                page = load(origin + path)
            except Exception:
                continue
            walk.visited(origin, path, page)
    return walk
