"""Running saved flows and suites from any screen (CR-3): each run starts (`execution.runs.start`), the app's worker
drives it step by step, and a dialog follows it (what finishes, as it finishes) with a button to stop after the step
in course. A run of something saved always counts: it is in the history from its first step."""
from __future__ import annotations

import asyncio

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.worker.runs import runs as worker

from .execution_detail import show as show_detail, status_badge

POLL_SECONDS = 0.4


def status_of(run: dict) -> str | None:
    """The run's outcome in the words the screens show (passed, failed, …); None while it goes."""
    return run['outcome'].lower() if run.get('outcome') else None


def entries_of(run: dict) -> list[dict]:
    """What a run ran: the steps of a flow or the members of a suite."""
    summary = run.get('summary') or {}
    return summary.get('case_runs') or summary.get('item_runs') or []


def name_of(run: dict) -> str:
    attributes = run.get('attributes') or {}
    return attributes.get('suite_name') or attributes.get('group_name') or ''


class _Following:
    """The dialog: a line per thing finished and the button that stops after the step in course."""

    def __init__(self, title: str) -> None:
        self.client = ui.context.client   # what follows an await still belongs to this page
        self.cancelled = False
        self.run_id: str | None = None
        # at the root of the page: whoever starts it may be redrawn meanwhile («Guardar y ejecutar» saves first)
        with self.client.layout, ui.dialog().props('persistent') as self.dialog,                 ui.card().classes('w-96').mark('run-follow'):
            ui.label(title).classes('text-lg font-semibold')
            ui.linear_progress(show_value=False).props('indeterminate')
            self.count = ui.label('Iniciando…').classes('text-xs text-gray-500')
            self.listing = ui.column().classes('w-full gap-1 max-h-64 overflow-auto')
            self.stop = ui.button('Cancelar tras el paso en curso', icon='stop', on_click=self._cancel) \
                .props('outline color=negative no-caps').mark('run-cancel')
        self.dialog.open()

    def line(self, status: str | None, text: str) -> None:
        with self.listing, ui.row().classes('items-center gap-2 no-wrap'):
            status_badge(status)
            ui.label(text or '—').classes('text-sm truncate')

    def _cancel(self) -> None:
        self.cancelled = True
        if self.run_id:
            worker.cancel(self.run_id)
        self.stop.disable()
        self.stop.text = 'Cancelando…'

    async def follow(self, target_type: str, target_id: str, project_id: str, *, steps: bool,
                     only_aliases: list[str] | None = None):
        """Starts one run and waits for its end; with `steps`, each step or member is listed as it finishes."""
        payload = {'target_type': target_type, 'target_id': target_id}
        if only_aliases is not None:
            payload['only_aliases'] = list(only_aliases)
        started = session.invoke('execution.runs.start', payload, project_id=project_id)
        self.run_id = run_id = started['run']['id']
        ref = {'run_id': run_id}
        worker.drive(started, session.in_background('execution.runs.advance', ref, project_id=project_id),
                     session.in_background('execution.runs.cancel', ref, project_id=project_id))
        if self.cancelled:
            worker.cancel(run_id)
        shown = 0
        try:
            while True:
                progress = worker.progress(run_id)
                if steps:
                    for entry in progress.entries[shown:]:
                        self.line(entry.get('status'), entry.get('alias') or entry.get('name') or entry.get('case_name'))
                    shown = len(progress.entries)
                    self.count.text = f'{shown} terminado(s)'
                if progress.done:
                    break
                await asyncio.sleep(POLL_SECONDS)
        finally:
            worker.forget(run_id)
            self.run_id = None
        if progress.error:
            with self.client:
                ui.notify(f'La corrida se detuvo: {progress.error}', type='negative', multi_line=True)
        return progress.run

    def close(self) -> None:
        self.dialog.close()
        self.dialog.delete()      # one per run: they never pile up on the page


async def run_and_follow(target_type: str, target_id: str, title: str, *, project_id: str,
                         only_aliases: list[str] | None = None) -> dict:
    """One saved flow (WORKFLOW) or suite (SUITE). Answers the finished run (RunModel). Raises ValueError when it
    cannot start (it no longer exists, a flow without environment…)."""
    following = _Following(f'Ejecutando «{title}»')
    try:
        return await following.follow(target_type, target_id, project_id, steps=True, only_aliases=only_aliases)
    finally:
        following.close()


async def run_batch(targets: list[tuple[str, str, str]], title: str, *, project_id: str) -> dict:
    """Each (target_type, target_id, label) once, in order, one after another: «run all», «run selected», «run N
    times». Cancelling stops the run in course and the ones after it. Answers {total, completed, passed, failed,
    runs: [(label, RunModel)]}."""
    following = _Following(title)
    runs = []
    try:
        for target_type, target_id, label in targets:
            if following.cancelled:
                break
            try:
                finished = await following.follow(target_type, target_id, project_id, steps=False)
            except ValueError as exc:   # it no longer exists, or cannot run: the next one goes
                following.line('error', f'{label}: {exc}')
                continue
            runs.append((label, finished))
            following.line(status_of(finished), label)
            following.count.text = f'{len(runs)} de {len(targets)} terminada(s)'
    finally:
        following.close()
    passed = sum(1 for _, r in runs if status_of(r) == 'passed')
    return {'total': len(targets), 'completed': len(runs), 'passed': passed, 'failed': len(runs) - passed, 'runs': runs}


def show_batch(summary: dict, project_id: str) -> None:
    """What a batch left: how many passed, and each run with its detail."""
    with ui.dialog() as dialog, ui.card().classes('w-[520px] max-w-full').mark('run-batch'):
        completed, total = summary['completed'], summary['total']
        ok = summary['passed'] == completed == total
        note = f' (se canceló tras {completed} de {total})' if completed < total else ''
        ui.label(f'{summary["passed"]} de {completed} pasaron{note}') \
            .classes('text-lg font-semibold ' + ('text-positive' if ok else 'text-negative'))
        with ui.column().classes('w-full gap-1').style('max-height:300px;overflow:auto'):
            for label, run in summary['runs']:
                with ui.row().classes('items-center gap-2'):
                    status_badge(status_of(run))
                    ui.label(label).classes('text-sm')
                    ui.button('Ver', on_click=lambda _, r=run: show_detail(project_id, r['id'])) \
                        .props('flat dense size=sm')
        ui.button('Cerrar', on_click=dialog.close).props('color=primary')
    dialog.open()
