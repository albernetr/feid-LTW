"""The same top of every editor of the workbench (API, UI, conversation, flow and suite), so that they all read
alike: the name row (kind icon, name, the tab's environment, extras, state) and the request bar (method in colour,
protocol and address, and the main action at its end). What each editor puts in them stays its own."""
from __future__ import annotations

from typing import Callable

from nicegui import ui

from feid_quality.entrypoints.web.design_system.components import highlighted_input
from feid_quality.entrypoints.web.design_system.tokens import BORDER
from feid_quality.shared_kernel.http import HTTP_METHODS

METHOD_COLORS = {'GET': '#16a34a', 'POST': '#2563eb', 'PUT': '#d97706', 'PATCH': '#7c3aed', 'DELETE': '#dc2626'}
ENV_TIP = 'Dónde se ejecuta esta pestaña. Una prueba guardada cuenta solo en un ambiente de su proyecto.'


def method_color(method: str) -> str:
    return METHOD_COLORS.get(method, '#6b7280')


TAG_WIDTH = 'width:46px'     # the same column for a method or a kind icon, so the names line up (as in Bruno)


def method_tag(method: str | None) -> ui.label:
    """The method as coloured text in a list (tree, history, collections): no box, less space."""
    method = (method or '—').upper()
    return ui.label(method).classes('text-xs font-semibold shrink-0') \
        .style(f'{TAG_WIDTH};color:{method_color(method)};letter-spacing:.02em')


def kind_tag(icon: str) -> ui.element:
    """A kind (browser test, conversation) in the same column as the methods."""
    with ui.element('div').classes('shrink-0 flex items-center').style(TAG_WIDTH) as box:
        ui.icon(icon, color='primary', size='xs')
    return box


def name_row(draft: dict, placeholder: str, icon: str, env_options: dict | None, *, env_label: str = 'Ambiente',
             env_tip: str = ENV_TIP, extras: Callable[[], None] | None = None,
             status: Callable[[], None] | None = None, name_mark: str = 'wb-name', env_mark: str = 'wb-env') -> None:
    """Kind icon, name and, right after it, the environment of the tab (it decides where it runs and whether a run
    counts); at the right, what the editor adds (`extras`) and the state of the tab (`status`)."""
    with ui.row().classes('w-full items-center gap-2 no-wrap px-3 pt-2'):
        ui.icon(icon, color='primary', size='sm').classes('shrink-0')
        ui.input(placeholder=placeholder).props('borderless dense').classes('text-lg font-medium') \
            .style('flex:0 1 auto;width:40%;min-width:160px').bind_value(draft, 'name').mark(name_mark)
        if env_options is not None:
            if draft.get('env_id') not in env_options:
                draft['env_id'] = ''
            ui.select(env_options, label=env_label).props('dense options-dense borderless').classes('text-sm wb-env-select') \
                .style('min-width:160px;max-width:280px').bind_value(draft, 'env_id').mark(env_mark).tooltip(env_tip)
        ui.space()
        if extras:
            extras()
        if status:
            status()


def method_menu(draft: dict, mark: str = 'wb-method') -> None:
    """The method as coloured text; a click opens the list to change it."""
    @ui.refreshable
    def view():
        method = draft.get('method') or 'GET'
        with ui.button(method).props('flat dense no-caps icon-right=arrow_drop_down') \
                .classes('font-semibold text-sm px-1').style(f'color:{method_color(method)} !important').mark(mark):
            with ui.menu().props('auto-close'):
                for name in HTTP_METHODS:
                    ui.menu_item(name, on_click=lambda _, m=name: (draft.__setitem__('method', m), view.refresh())) \
                        .classes('font-semibold text-sm').style(f'color:{method_color(name)}').mark(f'{mark}-{name}')
    view()


def request_bar(target: dict, placeholder: str, *, method: bool = True, scheme_follows_env: dict | None = None,
                url_key: str = 'url', url_mark: str = 'wb-url', method_mark: str = 'wb-method',
                actions: Callable[[], None] | None = None, highlight_key: str | None = None) -> ui.input:
    """One bar, as in the API clients people already know: the method (when it has one), the protocol, the address;
    then the main action(s) of the editor. `target` holds `method`, `scheme` and the address; the protocol hides when
    `scheme_follows_env` (the draft) has an environment. Returns the address input."""
    with ui.row().classes('w-full items-center gap-2 no-wrap px-3 pt-1'):
        with ui.row().classes('items-center gap-0 no-wrap grow rounded').style(
                f'border:1px solid {BORDER};min-height:40px;padding-left:4px'):
            if method:
                method_menu(target, method_mark)
            scheme = ui.select(['https', 'http']).props('dense borderless options-dense') \
                .classes('text-sm text-gray-500').style('width:64px').bind_value(target, 'scheme') \
                .tooltip('Protocolo')
            if scheme_follows_env is not None:
                scheme.bind_visibility_from(scheme_follows_env, 'env_id', backward=lambda v: not v)
            url = ui.input(placeholder=placeholder).props('dense borderless').classes('grow px-2 font-mono text-sm') \
                .bind_value(target, url_key).mark(url_mark)
            if highlight_key:     # its {{variables}} and :parameters coloured inside it (WB-22)
                highlighted_input.highlight(url, highlight_key)
        if actions:
            actions()
    return url


def params_row():
    """The row under the bar for what the editor configures besides the address (thread, policy, retries…)."""
    return ui.row().classes('w-full items-center gap-2 no-wrap px-3 pt-1')
