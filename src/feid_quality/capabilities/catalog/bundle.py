"""The planning document as `ltw.spec_bundle/1` (AGENTS.md, CR-28): an agent reads what a project specifies and hands over
requirements with their criteria and test cases. Importing upserts in one transaction, through the same handlers as a
person; what the bundle does not bring stays as it is."""
from __future__ import annotations

import contextlib

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.traceability import api as traceability
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import DomainError, InvalidValue

from ..context import CapabilityContext
from ..descriptor import Capability
from . import requirements as _requirements
from . import test_design as _test_design
from .drafting import default_schema
from .specification_records import REQUIREMENT, VERIFIES, Specifications, requirement_record

STORY_FIELDS = ('as_a', 'i_want', 'so_that')


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SchemaOutput(BaseModel):
    json_schema: dict


def _schema(ctx: CapabilityContext, data: _Input) -> SchemaOutput:
    return SchemaOutput(json_schema=requirements.BUNDLE_SCHEMA)


# --------------------------------------------------------------------------- import

class ImportInput(_Input):
    bundle: object = Field(..., description='Un ltw.spec_bundle/1')


class ValidationOutput(BaseModel):
    errors: list[dict] = Field(description='[{path, message}]')


def _validate(ctx: CapabilityContext, data: ImportInput) -> ValidationOutput:
    return ValidationOutput(errors=requirements.bundle_problems(data.bundle))


class Item(BaseModel):
    code: str = Field(description='Vacío si el proyecto no numera')
    title: str


class ImportOutput(BaseModel):
    stories: list[Item]
    test_cases: list[Item]


def _known(wanted: dict, all_of_them: list, by_title: list):
    """The one it names: by its code in the project or, without one that is of this project, by its title; None for a new one
    (a code is never taken from a bundle: the application gives it)."""
    code = wanted.get('code')
    return next((i for i in all_of_them if code and i.code == code), None) or \
        next((i for i in by_title if i.title == wanted['title'].strip()), None)


def _criteria(current: requirements.Requirement | None, wanted: list[dict]) -> list[dict]:
    """Those of the bundle, keeping the identity (and what verifies it) of one whose text is the same."""
    left = list(current.criteria) if current else []
    result = []
    for entry in wanted:
        same = next((c for c in left if c.text == entry['text'].strip()), None)
        if same is None:
            result.append({'text': entry['text']})
            continue
        left.remove(same)
        kept = {k: same.attributes.get(k) or '' for k in ('given', 'when', 'then')}
        result.append({'id': same.id, 'text': same.text, **kept})
    return result


def _story(ctx: CapabilityContext, wanted: dict, existing: list):
    current = _known(wanted, existing, existing)
    fields = {k: wanted[k] for k in STORY_FIELDS if k in wanted}
    common: dict = {'title': wanted['title'].strip()}
    if 'priority' in wanted:
        common['priority'] = wanted['priority'].upper()
    if 'criteria' in wanted:
        common['criteria'] = _criteria(current, wanted['criteria'])
    if current is not None:
        if fields:
            common['attributes'] = {**current.attributes, **fields}
        out = _requirements._update(ctx, _requirements.UpdateInput(requirement_id=current.id, **common))
    else:
        schema = default_schema(ctx, 'user_story')
        declared = {f.key for f in schema.fields}
        attributes = {k: v for k, v in fields.items() if k in declared or v}
        if 'source' in declared:
            attributes['source'] = 'agent'
        out = _requirements._create(ctx, _requirements.CreateInput(schema_ref=schema.key, attributes=attributes, **common))
    return requirements.get_requirement(ctx.connection, out.id)


def _steps(current: test_design.TestSpecification | None, wanted: list[dict]) -> list[dict]:
    """Those of the bundle, keeping the identity of the one that says the same or is in the same place: how it is carried
    out, its data and what runs it stay with it."""
    steps = list(current.steps) if current else []
    texts = [(s.get('action', '').strip(), s.get('expected', '').strip()) for s in wanted]
    taken: dict[int, object] = {}
    for i, text in enumerate(texts):
        same = next((s for s in steps if (s.action, s.expected) == text and s not in taken.values()), None)
        if same is not None:
            taken[i] = same
    for i in range(len(texts)):
        if i not in taken and i < len(steps) and steps[i] not in taken.values():
            taken[i] = steps[i]
    return [{'action': action, 'expected': expected, **({'id': taken[i].id, 'data': dict(taken[i].data),
                                                         'mapping': dict(taken[i].mapping)} if i in taken else {})}
            for i, (action, expected) in enumerate(texts)]


def _case(ctx: CapabilityContext, wanted: dict, story, existing: list, verifying: set[str]):
    current = _known(wanted, existing, [s for s in existing if s.id in verifying])
    common: dict = {'title': wanted['title'].strip()}
    if 'preconditions' in wanted:
        common['preconditions'] = wanted['preconditions']
    if 'priority' in wanted:
        common['priority'] = wanted['priority'].upper()
    if 'type' in wanted:
        common['test_type'] = wanted['type'].upper()
    if 'steps' in wanted:
        common['steps'] = _steps(current, wanted['steps'])
    if current is None:
        return _test_design._create(ctx, _test_design.CreateInput(
            schema_ref=default_schema(ctx, 'test_case').key, source='AGENT', feature_id=story.feature_id,
            verifies={'requirement_id': story.id}, **common))
    if current.id not in verifying:      # named by its code: it now verifies this one
        common['verifies'] = {'requirement_id': story.id}
    return _test_design._update(ctx, _test_design.UpdateInput(specification_id=current.id, **common))


@contextlib.contextmanager
def _at(path: str):
    """Where in the bundle what it brings could not be kept."""
    try:
        yield
    except DomainError as exc:
        raise InvalidValue(f'{path}: {exc.message}', errors=[{'path': path, 'message': exc.message}]) from exc


def _import(ctx: CapabilityContext, data: ImportInput) -> ImportOutput:
    errors = requirements.bundle_problems(data.bundle)
    if errors:
        raise InvalidValue('; '.join(f'{e["path"]}: {e["message"]}' for e in errors[:5]), errors=errors)
    stories, cases = [], []
    for i, wanted in enumerate(data.bundle['stories']):
        with _at(f'$.stories[{i}]'):
            story = _story(ctx, wanted, requirements.list_requirements(ctx.connection, ctx.project_id))
        stories.append(Item(code=story.code or '', title=story.title))
        for j, case in enumerate(wanted.get('test_cases', [])):
            verifying = {l.source_id for l in traceability.incoming_links(ctx.connection, REQUIREMENT, story.id, VERIFIES)}
            with _at(f'$.stories[{i}].test_cases[{j}]'):
                out = _case(ctx, case, story, test_design.list_specifications(ctx.connection, ctx.project_id), verifying)
            cases.append(Item(code=out.code or '', title=out.title))
    return ImportOutput(stories=stories, test_cases=cases)


# --------------------------------------------------------------------------- export

class ExportOutput(BaseModel):
    bundle: dict = Field(description='ltw.spec_bundle/1; un criterio está «met» si lo que lo verifica corrió y todo pasó')


def _export(ctx: CapabilityContext, data: _Input) -> ExportOutput:
    specifications = Specifications(ctx.connection, ctx.project_id)
    stories = []
    for found in requirements.list_requirements(ctx.connection, ctx.project_id):
        story, rows = requirement_record(ctx.connection, found), specifications.verifying(found.id)

        def met(criterion_id: str) -> bool:
            covering = [r for r in rows if criterion_id in r['spec']['criteria_ids']]
            return bool(covering) and all((r['last_run'] or {}).get('status') == 'passed' for r in covering)
        stories.append({
            'title': story['title'], 'code': story.get('code', ''), **{k: story[k] for k in STORY_FIELDS},
            'priority': story['priority'],
            'criteria': [{'text': c['text'], 'status': 'met' if met(c['id']) else 'pending'} for c in story['criteria'] if c['text']],
            'test_cases': [{'title': s['title'], 'code': s.get('code', ''), 'preconditions': s['preconditions'],
                            'steps': [{'action': p['action'], 'expected': p['expected']} for p in s['steps']],
                            'priority': s['priority'], 'type': s['type']} for s in (r['spec'] for r in rows)]})
    return ExportOutput(bundle={'format': requirements.BUNDLE_FORMAT, 'stories': stories})


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('agents.bundle.schema', 'El JSON Schema de ltw.spec_bundle/1.', EffectClass.READ, _Input, SchemaOutput, _schema),
    Capability('agents.bundle.validate', 'Valida un ltw.spec_bundle/1: cada error con la ruta exacta para corregirlo.',
               EffectClass.READ, ImportInput, ValidationOutput, _validate),
    Capability('agents.bundle.import', 'Importa un ltw.spec_bundle/1 al proyecto: historias, criterios y casos de prueba, '
               'actualizando los que ya existen. Todo o nada; lo que no trae no cambia.', EffectClass.WRITE, ImportInput,
               ImportOutput, _import, events=('requirement.created', 'requirement.updated', 'test_specification.created',
                                              'test_specification.updated'), **_REF),
    Capability('agents.bundle.export', 'Lo que especifica el proyecto como ltw.spec_bundle/1.', EffectClass.READ, _Input,
               ExportOutput, _export, **_REF),
]
