"""What a view of the system under test looks like to a real browser (CR-6): whether a loaded page is there or only
says «not found», and how a crawl of a site advances. A single-page app with client-side routing usually answers 200
for any path (it always serves the same `index.html`) even when the app draws a «page not found», so the verdict
also reads the title and the visible text. Heuristic: it points, it does not prove."""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

NOT_FOUND_MARKERS = ('404', 'página no encontrada', 'pagina no encontrada', 'page not found', 'not found',
                     'no encontrada', 'no existe', 'no fue encontrada')
SKIPPED_LINKS = ('#', 'mailto:', 'tel:', 'javascript:')
TITLE_LIMIT = 120


@dataclass(frozen=True)
class PageLoad:
    """What the browser saw of one page once its scripts ran."""
    status: int | None
    title: str
    text: str = ''
    links: tuple[str, ...] = ()


def view_verdict(page: PageLoad) -> dict:
    """{ok, status, looks_missing, title, detail} of a loaded page."""
    haystack = f'{page.title} {page.text}'.lower()
    looks_missing = any(marker in haystack for marker in NOT_FOUND_MARKERS)
    ok = bool(page.status) and page.status < 400 and not looks_missing
    if looks_missing:
        detail = 'La página muestra un estado de «no encontrado»'
    elif not ok:
        detail = f'HTTP {page.status}' if page.status else 'No se pudo cargar'
    else:
        detail = f'Carga correctamente (HTTP {page.status})'
    return {'ok': ok, 'status': page.status, 'looks_missing': looks_missing, 'title': page.title[:TITLE_LIMIT],
            'detail': detail}


def origin_of(base_url: str) -> str:
    parsed = urlparse(base_url)
    return f'{parsed.scheme}://{parsed.netloc}'


def view_url(base_url: str, path: str) -> str:
    """The full address of a catalogued view in an environment."""
    return base_url.rstrip('/') + '/' + (path or '').lstrip('/')


@dataclass
class Crawl:
    """A walk through a site's rendered links, from one path, inside one origin. Plain data: whoever drives it can
    keep it between calls, so the walk can show its progress and be stopped between pages."""
    queue: list[str]
    seen: list[str]
    found: list[dict] = field(default_factory=list)   # [{path, title}]

    @classmethod
    def starting(cls, base_url: str, start_path: str | None) -> Crawl:
        path = (start_path or '').strip() or urlparse(base_url).path or '/'
        path = path if path.startswith('/') else '/' + path
        return cls(queue=[path], seen=[path])

    def done(self, max_pages: int) -> bool:
        return not self.queue or len(self.found) >= max_pages

    def next_path(self) -> str:
        return self.queue.pop(0)

    def visited(self, origin: str, path: str, page: PageLoad) -> None:
        """A page loaded: it is a view, and its same-origin links not yet seen are walked later."""
        self.found.append({'path': path, 'title': page.title[:TITLE_LIMIT]})
        for href in page.links:
            linked = _same_origin_path(origin, path, href)
            if linked is not None and linked not in self.seen:
                self.seen.append(linked)
                self.queue.append(linked)


def _same_origin_path(origin: str, current_path: str, href: str) -> str | None:
    if not href or href.startswith(SKIPPED_LINKS):
        return None
    parsed = urlparse(urljoin(origin + current_path, href))
    if f'{parsed.scheme}://{parsed.netloc}' != origin:
        return None
    return parsed.path or '/'
