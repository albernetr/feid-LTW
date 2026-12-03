"""The agents' protocol, whatever the door (AGENTS.md, CR-28): checking and running an `ltw.spec/1`, why something failed
(`ltw.failure/1`) and the planning document (`ltw.spec_bundle/1`). The command line and the local API are two doors to
this; both act as the agent, through capabilities.

`invoke(capability_id, payload=None, project_id=None)` runs a capability as the agent."""
from __future__ import annotations

import datetime as dt
import time
import xml.etree.ElementTree as ET
from typing import Callable

from feid_quality.capabilities import CapabilityError
from feid_quality.entrypoints.worker.runs import run_to_end
from feid_quality.platform.observability.installation import product_version

Invoke = Callable[..., dict]
SPEC, REPORT, BUNDLE = 'ltw.spec/1', 'ltw.report/1', 'ltw.spec_bundle/1'
PROJECT = 'Agente'      # where a spec goes when it does not say
TOOL = {'name': 'local-test-workspace', 'version': product_version()}


class Rejected(Exception):
    """What was handed over does not hold: each error says where."""

    def __init__(self, errors: list[dict]) -> None:
        super().__init__('; '.join(f'{e["path"]}: {e["message"]}' for e in errors[:5]))
        self.errors = errors


def _named(invoke: Invoke, name: str | None) -> dict | None:
    wanted = (name or '').strip().casefold()
    return next((p for p in invoke('projects.list')['projects'] if p['name'].strip().casefold() == wanted), None)


def _project(invoke: Invoke, name: object) -> dict:
    """The project of that name, made if there is none."""
    name = (name if isinstance(name, str) else '').strip() or PROJECT
    found = _named(invoke, name)
    if found is None:
        return invoke('projects.create', {'name': name, 'description': 'Creado por el protocolo de agentes'})
    if found['lifecycle_status'] == 'ARCHIVED':
        raise Rejected([{'path': '$.project', 'message': f'El proyecto «{found["name"]}» está deshabilitado'}])
    return found


# --------------------------------------------------------------------------- ltw.spec/1

def schema(invoke: Invoke) -> dict:
    return invoke('agents.specs.schema')['json_schema']


def validate(invoke: Invoke, spec: object) -> dict:
    """{valid, errors, warnings}. An environment of the project it goes to counts as known."""
    project = _named(invoke, spec['project']) if isinstance(spec, dict) and isinstance(spec.get('project'), str) else None
    return invoke('agents.specs.validate', {'spec': spec}, project_id=project['id'] if project else None)


class _Run:
    """One run of a spec: what ran and what failed, as `ltw.report/1` tells it."""

    def __init__(self, invoke: Invoke, spec: dict, project: dict, imported: dict, rerun_command: str | None) -> None:
        self.invoke, self.spec, self.project, self.imported, self.rerun_command = invoke, spec, project, imported, rerun_command
        self.environments = {i: name for name, i in imported['environments'].items()}
        self.results: list[dict] = []
        self.failures: list[dict] = []

    def _ask(self, capability: str, payload: dict) -> dict:
        return self.invoke(capability, payload, project_id=self.project['id'])

    def _collect(self, record_id: str, flow: str | None = None, alias: str | None = None) -> None:
        entry = self._ask('execution.records.get', {'record_id': record_id})
        self.results.append({'case': entry['name'], 'alias': alias, 'status': entry['status'], 'http_status': entry['http_status'],
                             'duration_ms': entry['duration_ms'], 'environment': self.environments.get(entry['environment_id']),
                             'suite': flow, 'run_id': record_id})
        if entry['status'] != 'passed':
            self.failures.append(self._ask('execution.failure.get', {
                'record_id': record_id, 'rerun_command': self.rerun_command})['failure'])

    def flow(self, name: str) -> None:
        done = run_to_end(self.invoke, 'WORKFLOW', self.imported['suites'][name], project_id=self.project['id'], trigger='AGENT')
        for step in done['summary'].get('case_runs') or []:
            if step.get('run_id'):
                self._collect(step['run_id'], name, step.get('alias'))
            else:      # it never ran
                self.results.append({'case': step.get('case_name') or step.get('alias'), 'alias': step.get('alias'),
                                     'status': step.get('status'), 'http_status': None, 'duration_ms': None, 'environment': None,
                                     'suite': name, 'run_id': None})

    def case(self, name: str) -> None:
        self._collect(self._ask('execution.tests.run', {'implementation_id': self.imported['cases'][name],
                                                        'trigger': 'AGENT'})['execution_id'])


def run(invoke: Invoke, spec: object, *, project: str | None = None, base_url: str | None = None, only: list[str] | None = None,
        rerun_command: str | None = None) -> dict:
    """Imports the spec and runs it —its flows, then the cases that are in none— as `ltw.report/1`. `only`: the names of the
    cases to run (and of the flows, the ones that have one of them)."""
    started = time.perf_counter()
    if not isinstance(spec, dict):
        raise Rejected([{'path': '$', 'message': 'La especificación debe ser un objeto JSON'}])
    known = _named(invoke, project or spec.get('project') if isinstance(project or spec.get('project'), str) else PROJECT)
    checked = invoke('agents.specs.validate', {'spec': spec}, project_id=known['id'] if known else None)
    if not checked['valid']:
        raise Rejected(checked['errors'])
    inside = {s['case'] for flow in spec.get('suites', []) for s in flow['steps']}
    alone = [c for c in spec['cases'] if c['name'] not in inside]
    homeless = [c['name'] for c in alone if not c.get('environment') and not spec.get('default_environment') and not spec.get('environments')]
    if homeless:
        raise Rejected([{'path': '$.cases', 'message': f'El caso «{n}» no tiene ambiente: define environment o '
                         'default_environment'} for n in homeless])
    target = _project(invoke, project or spec.get('project'))
    try:
        imported = invoke('agents.specs.import', {'spec': spec, 'overrides': {'base_url': base_url}}, project_id=target['id'])
    except CapabilityError as exc:
        raise Rejected(exc.details.get('errors') or [{'path': '$', 'message': exc.message}]) from exc
    going, wanted = _Run(invoke, spec, target, imported, rerun_command), set(only or [])
    for flow in spec.get('suites', []):
        if not wanted or {s['case'] for s in flow['steps']} & wanted:
            going.flow(flow['name'])
    for case in alone:
        if not wanted or case['name'] in wanted:
            going.case(case['name'])
    counts = {s: sum(r['status'] == s for r in going.results) for s in ('passed', 'failed', 'error')}
    return {'format': REPORT, 'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'tool': TOOL,
            'spec': {'name': spec.get('name'), 'digest': invoke('agents.specs.digest', {'spec': spec})['digest']},
            'project': target['name'],
            'summary': {'status': 'passed' if going.results and not going.failures else 'failed', 'total': len(going.results),
                        **counts, 'duration_ms': round((time.perf_counter() - started) * 1000, 1)},
            'results': going.results, 'failures': going.failures, 'warnings': imported['warnings']}


def junit(report: dict) -> str:
    """The report as JUnit XML, for a CI."""
    summary, failed = report['summary'], {f['id']: f for f in report['failures']}
    root = ET.Element('testsuite', name=report['spec'].get('name') or 'ltw', tests=str(summary['total']),
                      failures=str(summary['failed']), errors=str(summary['error']),
                      time=str(round(summary['duration_ms'] / 1000, 3)))
    for result in report['results']:
        case = ET.SubElement(root, 'testcase', name=result['case'] or '?', classname=result.get('suite') or 'cases',
                             time=str(round((result.get('duration_ms') or 0) / 1000, 3)))
        if result['status'] == 'passed':
            continue
        failure = failed.get(result.get('run_id')) or {}
        kind = {'error': 'error', 'failed': 'failure'}.get(result['status'], 'skipped')
        node = ET.SubElement(case, kind, message=failure.get('title', str(result['status'])))
        node.text = failure.get('brief_markdown', str(result['status']))
    return ET.tostring(root, encoding='unicode', xml_declaration=True)


# --------------------------------------------------------------------------- ltw.failure/1

def failure(invoke: Invoke, record_id: str) -> dict:
    """Why an entry of the history failed, whatever its project; LookupError when there is no such entry."""
    for project in invoke('projects.list')['projects']:
        try:
            return invoke('execution.failure.get', {'record_id': record_id}, project_id=project['id'])['failure']
        except CapabilityError as exc:
            if exc.code.value != 'NOT_FOUND':
                raise LookupError(exc.message) from exc
    raise LookupError('Ejecución inexistente')


# --------------------------------------------------------------------------- ltw.spec_bundle/1

def bundle_schema(invoke: Invoke) -> dict:
    return invoke('agents.bundle.schema')['json_schema']


def import_bundle(invoke: Invoke, bundle: object, project: str | None = None) -> dict:
    errors = invoke('agents.bundle.validate', {'bundle': bundle})['errors']
    if errors:
        raise Rejected(errors)
    target = _project(invoke, project or bundle.get('project'))
    try:
        done = invoke('agents.bundle.import', {'bundle': bundle}, project_id=target['id'])
    except CapabilityError as exc:
        raise Rejected(exc.details.get('errors') or [{'path': '$', 'message': exc.message}]) from exc
    return {'format': BUNDLE, 'project': target['name'], **done}


def export_bundle(invoke: Invoke, project: str) -> dict:
    found = _named(invoke, project)
    if found is None:
        raise LookupError(f'Proyecto inexistente: {project}')
    bundle = invoke('agents.bundle.export', project_id=found['id'])['bundle']
    return {'format': bundle['format'], 'project': found['name'], 'stories': bundle['stories']}
