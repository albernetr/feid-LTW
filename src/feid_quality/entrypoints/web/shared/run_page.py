"""What the pages of flows and of suites share (CR-13, CR-14): the list one works from — mark, run one, the marked or
all, delete — drawn again when something ends. Dialogs open in `self.stage`, outside the list, so the list can be
drawn again while they are open."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web.design_system.components import confirm, guard
from feid_quality.entrypoints.web.shared import execution_detail, people, run_follow


class RunPage:
    target_type = ''                 # WORKFLOW | SUITE
    labels: dict[str, str] = {}      # none (nothing marked), all, selected, remove, blocked, removed, one_removed

    def __init__(self, project_id: str) -> None:
        self.project_id = project_id
        self.selected: dict[str, bool] = {}
        self.items: list[dict] = []
        self.stage = ui.element('div')
        self.view = ui.refreshable(self._draw)

    # what each page says
    def load(self) -> list[dict]: raise NotImplementedError
    def remove(self, item: dict) -> None: raise NotImplementedError
    def new_button(self) -> None: raise NotImplementedError
    def empty(self) -> None: raise NotImplementedError
    def describe(self, item: dict, creator: str) -> None: raise NotImplementedError
    def actions(self, item: dict) -> None: raise NotImplementedError

    # ------------------------------------------------------------------ running

    async def follow(self, item: dict, title: str, **options) -> None:
        with self.stage:
            finished = await run_follow.run_and_follow(self.target_type, item['id'], title, project_id=self.project_id, **options)
            self.view.refresh()
            execution_detail.show(self.project_id, finished['id'])

    async def batch(self, targets: list[tuple[str, str]], title: str) -> None:
        """Each (id, label) once, one after another."""
        with self.stage:
            summary = await run_follow.run_batch([(self.target_type, i, label) for i, label in targets], title,
                                                 project_id=self.project_id)
            self.view.refresh()
            run_follow.show_batch(summary, self.project_id)

    async def run_one(self, item: dict) -> None:
        await self.follow(item, item['title'])

    async def run_all(self) -> None:
        await self.batch([(i['id'], i['title']) for i in self.items], self.labels['all'].format(len(self.items)))

    async def run_selected(self) -> None:
        picked = self.picked()
        await self.batch([(i['id'], i['title']) for i in picked], self.labels['selected'].format(len(picked)))

    def picked(self) -> list[dict]:
        found = [i for i in self.items if self.selected.get(i['id'])]
        if not found:
            raise ValueError(self.labels['none'])
        return found

    # ------------------------------------------------------------------ deleting

    def delete(self, items: list[dict], question: str) -> None:
        blocked = [f'«{i["title"]}» ({i["used_by"]})' for i in items if i.get('used_by')]
        if blocked:
            raise ValueError('No se puede eliminar, lo usan: ' + ', '.join(blocked))

        def accept():
            for item in items:
                self.remove(item)
                self.selected.pop(item['id'], None)
            ui.notify(self.labels['one_removed'] if len(items) == 1 else self.labels['removed'].format(len(items)), type='positive')
            self.view.refresh()
        with self.stage:
            confirm(question, accept)

    def delete_selected(self) -> None:
        picked = self.picked()
        self.delete(picked, self.labels['remove'].format(len(picked)))

    # ------------------------------------------------------------------ drawing

    def _draw(self) -> None:
        self.items = self.load()
        with ui.row().classes('items-center gap-2'):
            self.new_button()
            if self.items:
                for label, icon, color, action in (
                        (self.labels['all_button'], 'playlist_play', 'positive', self.run_all),
                        (self.labels['selected_button'], 'play_arrow', 'positive', self.run_selected),
                        (self.labels['remove_button'], 'delete', 'negative', self.delete_selected)):
                    ui.button(label, icon=icon, on_click=guard(action)).props(f'outline color={color} no-caps')
        if not self.items:
            self.empty()
            return
        name_of = people.namer()
        for item in self.items:
            self._card(item, name_of(item['created_by']))

    def _card(self, item: dict, creator: str) -> None:
        with ui.card().classes('w-full'), ui.row().classes('items-center gap-3 w-full no-wrap'):
            ui.checkbox(value=self.selected.get(item['id'], False),
                        on_change=lambda e: self.selected.__setitem__(item['id'], e.value)) \
                .props('dense').tooltip(f'Marcar para «{self.labels["selected_button"]}»')
            with ui.column().classes('gap-0 grow'):
                self.describe(item, creator)
            self.actions(item)

    def title_row(self, item: dict, badge: str | None = None) -> None:
        with ui.row().classes('items-center gap-2'):
            ui.label(item['title']).classes('font-semibold')
            if item['last_run']:
                execution_detail.status_badge(item['last_run']['status'])
            if badge:
                ui.badge(badge, color='pink')

    def action(self, icon: str, tip: str, handler, color: str | None = None) -> None:
        ui.button(icon=icon, on_click=guard(handler)).props('flat round' + (f' color={color}' if color else '')).tooltip(tip)
