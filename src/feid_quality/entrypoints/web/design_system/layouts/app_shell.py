"""Level 0: generic application frame (header + collapsible drawer + content column). Everything product
specific (active project selector, user menu, navigation menu) comes in as injected callbacks."""
from contextlib import contextmanager
from typing import Callable, Optional, Sequence

from nicegui import ui

from ..components.preferences import remembered
from ..tokens import BORDER, SURFACE, TEXT, THEME_ICONS, THEMES, apply_theme, dark_value

# Mini drawer: icon only, label hidden (Tailwind's !important .block wins over display:none). `.layout-pane`
# is the scrollable pane of a wide screen.
MINI_CSS = '''<style>
.q-drawer--mini .q-btn__content .block{font-size:0 !important;width:0 !important;height:0 !important;overflow:hidden !important}
.q-drawer--mini .q-btn__content{justify-content:center !important}
.q-drawer--mini .q-btn__content .q-icon{margin:0 !important}
.layout-pane{width:100%;height:100%;overflow:auto} .q-splitter__separator{background:''' + BORDER + '''}
.layout-pane .q-tab-panel{min-width:0} .layout-pane pre{white-space:pre-wrap !important;word-break:break-word}
.layout-pane .nicegui-code{max-width:100%}
</style>'''


@contextmanager
def app_shell(
    title: str,
    *,
    app_name: str = 'App',
    wide: bool = False,
    doc_style: bool = False,
    full_width: bool = False,
    header_right: Optional[Callable[[], None]] = None,
    drawer_content: Optional[Callable[[], None]] = None,
    extra_head_html: Sequence[str] = (),
    doc_css: str = '',
    doc_class: str = 'layout-doc',
):
    """- `wide`: mini drawer (icons, expands on hover) and full-width content without a page title.
    - `full_width`: full-width content without a page title, normal drawer.
    - `doc_style`: injects `doc_css` (if not empty) and wraps the content in `doc_class` ("document air").
    - `header_right`: called INSIDE `ui.header()`, after the title.
    - `drawer_content`: called INSIDE `ui.left_drawer()`.
    - `extra_head_html`: `<script>`/`<style>` strings the caller needs on this page."""
    theme, set_theme = remembered('theme', 'auto')      # per person: light, dark or the system's (WB-24)
    dark = apply_theme(theme)
    for html in extra_head_html:
        ui.add_head_html(html)
    if doc_style and doc_css:
        ui.add_head_html(doc_css)
    ui.page_title(f'{title} · {app_name}')
    drawer = ui.left_drawer(value=True, bordered=True).classes('bg-gray-50 pt-4')
    if wide:
        ui.add_head_html(MINI_CSS)
        drawer.props('mini mini-to-overlay mini-width=64 width=240')
        drawer.on('mouseenter', lambda: drawer.props(remove='mini'))
        drawer.on('mouseleave', lambda: drawer.props('mini'))
    # its colors are tokens (not bg-white: Quasar's is !important in a layer, so no dark rule could undo it)
    with ui.header(elevated=False).classes('border-b items-center gap-3 px-4')             .style(f'background:{SURFACE};color:{TEXT}'):
        ui.button(icon='menu', on_click=drawer.toggle).props('flat round dense').tooltip('Mostrar u ocultar el menú')
        ui.label(app_name).classes('text-lg font-semibold')
        ui.space()
        _theme_button(theme, set_theme, dark)
        if header_right:
            header_right()
    with drawer:
        if drawer_content:
            drawer_content()
    if wide or full_width:
        with ui.column().classes('w-full gap-0 p-0'):
            yield
        return
    with ui.column().classes('w-full p-4 gap-4' + (f' max-w-7xl mx-auto {doc_class}' if doc_style else ' max-w-6xl mx-auto')):
        ui.label(title).classes(f'{doc_class}-title text-2xl font-semibold' if doc_style else 'text-2xl font-semibold')
        yield


def _theme_button(theme: str, set_theme, dark) -> None:
    """Light, dark or the system's: changes at once and is remembered for the person."""
    def choose(value: str, button) -> None:
        set_theme(value)
        dark.set_value(dark_value(value))
        button.props(f'icon={THEME_ICONS[value]}')
    with ui.button(icon=THEME_ICONS.get(theme, THEME_ICONS['auto'])).props('flat round dense')             .tooltip('Tema: claro, oscuro o como el sistema').mark('theme-menu') as button:
        with ui.menu():
            for value, label in THEMES.items():
                ui.menu_item(label, on_click=lambda _, v=value: choose(v, button)).mark(f'theme-{value}')
