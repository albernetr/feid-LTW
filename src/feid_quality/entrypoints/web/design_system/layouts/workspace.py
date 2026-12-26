"""Level 1: the "workspace" layout (document/center splitter vs. side panel with a vertical icon rail; any rail
tab can be dragged to the center; the center shows tabs or a split view). It is called INSIDE `app_shell`,
it does not replace it."""
import dataclasses
from typing import Callable, List, Optional

from nicegui import app, ui

from ..tokens import BORDER
from ._types import Panel, RailAction

FILLING = 'flex:1 1 0;min-height:0'


@dataclasses.dataclass
class WorkspaceHandle:
    """What `workspace_layout()` returns, so the host page can trigger by code the same actions the user does
    with the mouse (e.g. a menu button "move this panel to the center")."""
    add_to_center: Callable[[str], bool]
    remove_from_center: Callable[[str], None]
    toggle_center_mode: Callable[[], None]
    in_center: Callable[[str], bool]


def _default_get_pref(key, default):
    """Persistence fallback when the caller injects no `get_pref`/`set_pref`."""
    try:
        storage = app.storage.user
    except Exception:
        return default
    return storage.get(key, default) if hasattr(storage, 'get') else default


def _default_set_pref(key, value):
    try:
        app.storage.user[key] = value
    except Exception:
        pass


def workspace_layout(
    side_panels: List[Panel],
    center_anchors: List[Panel],
    *,
    prefix: str,
    get_pref: Optional[Callable[[str, object], object]] = None,
    set_pref: Optional[Callable[[str, object], None]] = None,
    rail_width: int = 56,
    center_share: int = 75,
    split_limits: tuple = (40, 96),
    max_center_panels: int = 3,
    collapsible: bool = True,
    fallback_key: str = '',
    side_title: str = 'Fields',
    side_icon: str = 'tune',
    side_extra: Optional[Callable[[], None]] = None,
    side_footer: Optional[Callable[[], None]] = None,
    center_footer: Optional[Callable[[], None]] = None,
    rail_actions: Optional[List[RailAction]] = None,
    fill_height: bool = True,
    single_mount: bool = False,
) -> WorkspaceHandle:
    """Draws the whole layout (call it directly inside the page, not as a context manager: all content comes
    from each panel's `Panel.render`).

    - `side_panels`: shown in the right rail AND as a side panel tab; draggable to the center (a live copy,
      not a move) when `draggable=True`.
    - `center_anchors`: always available in the center, NEVER in the rail. The first one (or `fallback_key`)
      can never be closed, and the center falls back to it when everything else is closed.
    - `prefix`: REQUIRED namespace of the persisted keys (`{prefix}_split_value`, `{prefix}_center_mode`).
    - `get_pref`/`set_pref`: both or neither; signatures `(key, default) -> value` / `(key, value) -> None`.
      Without them, `nicegui.app.storage.user` is used. Only the splitter position and the center mode are
      persisted, on purpose: open center panels and the active rail tab are not.
    - `center_share`: percent of the width the center has until the person drags the splitter.
    - `rail_actions`: ACTION icons at the bottom of the rail column, which never hides, so they stay usable
      with the side panel collapsed. The page owns their logic.
    - `side_extra`: fixed content, ALWAYS visible, between the side panel title and the rail tabs.
    - `side_footer`: separate content below the side panel card.
    - `center_footer`: fixed content at the end of the center column (needs `fill_height=True`).
    - `fill_height`: True assumes the surroundings give a definite height and makes splitter and panels fill
      it, each with its own scroll. Use False when there is no definite height (the whole page scrolls);
      forcing height:100% there collapses everything to 0px.
    - `single_mount`: a panel taken to the center leaves its place in the rail (which says where it is) instead of
      being drawn twice: for panels with fields, where two copies would not know what the other one says."""
    if (get_pref is None) != (set_pref is None):
        raise ValueError('get_pref y set_pref deben darse juntos, o ninguno de los dos')
    if get_pref is None:
        get_pref, set_pref = _default_get_pref, _default_set_pref

    all_panels = {panel.key: panel for panel in list(center_anchors) + list(side_panels)}
    effective_fallback = fallback_key or (center_anchors[0].key if center_anchors else
                                          (side_panels[0].key if side_panels else ''))

    split_value = get_pref(f'{prefix}_split_value', center_share)

    S = {
        'center_mode': get_pref(f'{prefix}_center_mode', 'tabs'),
        'center_open': [effective_fallback] if effective_fallback else [],
        'collapsed': False,
        'active_tab': side_panels[0].key if side_panels else '',
        'split_before_collapse': split_value,
    }
    drag_state = {'key': None}
    field_panels = None
    main_split = None

    def handle_rail_click(key):
        """Clicking the ALREADY active rail icon collapses/expands the side panel (VS Code style); clicking
        another icon switches tab and leaves it expanded. The splitter only moves when the collapsed state
        really changes, so a plain tab switch never overrides a width the user dragged by hand."""
        was_collapsed = S['collapsed']
        if not collapsible:
            S['active_tab'] = key
            return
        if S['active_tab'] == key:
            S['collapsed'] = not S['collapsed']
        else:
            S['active_tab'] = key
            S['collapsed'] = False
        field_panels.set_visibility(not S['collapsed'])
        if S['collapsed'] == was_collapsed:
            return
        if S['collapsed']:
            # `or split_value`: a first click before the client synced `main_split.value` could read None/0.
            S['split_before_collapse'] = main_split.value or split_value
            main_split.set_value(95)
        else:
            main_split.set_value(S.get('split_before_collapse') or split_value)

    def add_to_center(key):
        if not key or key not in all_panels:
            return False
        if key in S['center_open']:
            return True
        if len(S['center_open']) >= max_center_panels:
            ui.notify(f'Ya tienes {max_center_panels} paneles abiertos en el centro — cierra uno primero', type='warning')
            return False
        S['center_open'].append(key)
        center_area.refresh()
        moved(key)
        return True

    def moved(key):
        if single_mount and any(panel.key == key for panel in side_panels):
            fields_section.refresh()

    def remove_from_center(key):
        if key == effective_fallback or key not in S['center_open']:
            return
        panel = all_panels.get(key)
        S['center_open'].remove(key)
        center_area.refresh()
        moved(key)
        if panel and panel.on_remove:
            panel.on_remove()

    def toggle_center_mode():
        S['center_mode'] = 'split' if S['center_mode'] == 'tabs' else 'tabs'
        set_pref(f'{prefix}_center_mode', S['center_mode'])
        center_area.refresh()

    def panel_card(key):
        panel = all_panels[key]
        with ui.card().classes('w-full').mark(f'{prefix}-center-{key}').style('height:100%;overflow:auto' if fill_height else ''):
            if key != effective_fallback:
                with ui.row().classes('items-center justify-between w-full'):
                    with ui.row().classes('items-center gap-1'):
                        ui.icon(panel.icon, size='xs', color='grey')
                        ui.label(panel.label).classes('text-xs text-gray-500')
                    ui.button(icon='close', on_click=lambda k=key: remove_from_center(k)) \
                        .props('flat round dense size=sm').mark(f'{prefix}-center-close-{key}')
            panel.render()

    def nested_split(keys):
        if len(keys) == 1:
            panel_card(keys[0])
            return
        with ui.splitter(value=round(100 / len(keys))).classes('w-full').style('height:100%' if fill_height else '') as sp:
            with sp.before:
                panel_card(keys[0])
            with sp.after:
                nested_split(keys[1:])

    @ui.refreshable
    def center_area():
        open_keys = [k for k in S['center_open'] if k in all_panels] or ([effective_fallback] if effective_fallback else [])
        with ui.column().classes('w-full gap-0').style(f'{FILLING};overflow:hidden' if fill_height else '') \
                .on('dragover.prevent', lambda: None) \
                .on('drop', lambda: add_to_center(drag_state['key'])):
            if not open_keys:
                return
            # what is open takes the height the footer leaves, never more: the footer must stay in sight
            with ui.element('div').classes('w-full').style(f'{FILLING};display:flex;flex-direction:column' if fill_height else ''):
                if S['center_mode'] == 'split' and len(open_keys) >= 2:
                    nested_split(open_keys[:max_center_panels])
                elif len(open_keys) == 1:
                    panel_card(open_keys[0])
                else:
                    with ui.tabs().props('dense no-caps').classes('w-full') as center_tabs:
                        for key in open_keys:
                            panel = all_panels[key]
                            ui.tab(key, label=panel.label, icon=panel.icon)
                    with ui.tab_panels(center_tabs, value=open_keys[0]).classes('w-full').style(FILLING if fill_height else ''):
                        for key in open_keys:
                            with ui.tab_panel(key).classes('p-0').style('height:100%'):
                                panel_card(key)
            if center_footer and fill_height:
                center_footer()

    @ui.refreshable
    def fields_section():
        nonlocal field_panels
        if not any(panel.key == S['active_tab'] for panel in side_panels):
            S['active_tab'] = side_panels[0].key if side_panels else ''
        with ui.row().classes('w-full no-wrap gap-0').style('min-height:420px;justify-content:flex-end'):
            with ui.tab_panels(None, value=S['active_tab']).props('vertical').style('flex:1 1 0;min-width:0;padding:16px') as field_panels:
                for panel in side_panels:
                    with ui.tab_panel(panel.key).classes('gap-3 p-0'):
                        if single_mount and panel.key in S['center_open']:
                            ui.label(f'«{panel.label}» está en el centro.').classes('text-sm text-gray-500')
                            ui.button('Traerlo aquí', icon='keyboard_double_arrow_right',
                                      on_click=lambda k=panel.key: remove_from_center(k)) \
                                .props('outline dense no-caps').mark(f'{prefix}-bring-back-{panel.key}')
                        else:
                            panel.render()
            # The whole column (tabs + rail_actions) is a SIBLING of `field_panels` and never hides on collapse,
            # which is why an action icon placed here stays reachable with the panel collapsed.
            with ui.column().classes('shrink-0 gap-0').style(f'width:{rail_width}px;border-left:1px solid {BORDER}'):
                # Dual-wired on purpose: raw `ondragstart` because some browsers need a synchronous
                # dataTransfer.setData() to start dragging; `.on('dragstart', ...)` because that raw prop cannot
                # call back into Python, it only records the key in `drag_state`.
                with ui.tabs().props('vertical dense no-caps').classes('w-full') as field_rail:
                    for panel in side_panels:
                        tip = f'{panel.label} (arrastrable al centro)' if panel.draggable else panel.label
                        tab = ui.tab(panel.key, label='', icon=panel.icon).tooltip(tip).mark(f'{prefix}-rail-{panel.key}')
                        if panel.draggable:
                            tab.props(f'draggable=true ondragstart="event.dataTransfer.setData(\'text/plain\',\'{panel.key}\')"') \
                               .on('dragstart', lambda gid=panel.key: drag_state.__setitem__('key', gid))
                        tab.on('click', lambda gid=panel.key: handle_rail_click(gid))
                if rail_actions:
                    ui.separator()
                    with ui.column().classes('w-full items-center gap-1 py-2'):
                        for action in rail_actions:
                            ui.button(icon=action.icon, on_click=action.on_click) \
                                .props(f'flat round dense color={action.color}' + (' disable' if action.disabled else '')) \
                                .tooltip(action.tooltip).mark(action.mark or f'{prefix}-rail-action-{action.icon}')
            field_panels.bind_value_from(field_rail, 'value')
            field_rail.set_value(S['active_tab'])
            field_panels.set_visibility(not S['collapsed'])

    def on_split_change(e):
        # Never persist the 95 forced by collapsing (nor anything while collapsed): otherwise the next visit
        # would open the side panel permanently narrow.
        if not S['collapsed']:
            set_pref(f'{prefix}_split_value', e.value)

    with ui.splitter(value=split_value, limits=split_limits, on_change=on_split_change) \
            .classes('w-full').style('height:100%' if fill_height else '').mark(f'{prefix}-main-split') as main_split:
        with main_split.after:
            with ui.column().classes('w-full gap-4').style('height:100%;overflow:auto' if fill_height else ''):
                if side_panels:
                    with ui.card().classes('w-full p-0').style('overflow:visible' if fill_height else ''):
                        if side_title:
                            with ui.row().classes('items-center gap-2 p-4 pb-0'):
                                ui.icon(side_icon, color='primary').classes('text-2xl')
                                ui.label(side_title).classes('text-xl font-semibold')
                        if side_extra:
                            with ui.column().classes('w-full gap-3 px-4 pt-2'):
                                side_extra()
                        fields_section()
                if side_footer:
                    side_footer()
        with main_split.before:
            with ui.column().classes('w-full gap-4 min-w-0').style('height:100%' if fill_height else ''):
                center_area()

    return WorkspaceHandle(add_to_center=add_to_center, remove_from_center=remove_from_center, toggle_center_mode=toggle_center_mode,
                           in_center=lambda key: key in S['center_open'])
