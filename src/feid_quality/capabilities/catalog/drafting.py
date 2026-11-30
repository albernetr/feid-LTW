"""Drafting requirements and their test cases with the connected AI model (CR-8/CR-9): from a description, from a
source (text, image or page), refining one, checking a case against its criteria, or just talking. Nothing is saved by
asking: a person reviews the draft and `requirements.drafts.save` keeps what they accept, in one transaction."""
from __future__ import annotations

from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.http.page_text import fetch_url_text
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed
from feid_quality.shared_kernel.model_text import clip, json_object

from ..context import CapabilityContext
from ..descriptor import Capability
from . import requirements as _requirements
from . import test_design as _test_design
from .specification_records import requirement_record

drafting = test_design.drafting
ATTEMPTS = 2   # the second one repairs what the first got wrong
REFINABLE = {'requirement': 'Historia de usuario', 'test_case': 'Caso de prueba'}
DEFAULT_SCHEMAS = {'user_story': representation.DEFAULT_REQUIREMENT_SCHEMA, 'test_case': _test_design.DEFAULT_SCHEMA}


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


def _ask(ctx: CapabilityContext, system: str, user: str, **image) -> str:
    try:
        return governance.ask_model(ctx.connection, system, governance.redact_secrets(ctx.connection, user), **image)
    except governance.ModelUnavailable as exc:
        raise PreconditionFailed(str(exc)) from exc


def _draft(ctx: CapabilityContext, messages: tuple[str, str], problems: Callable[[object], list[str]], **image):
    """The model's JSON answer once it has no problems, with one round to repair it."""
    system, user = messages
    found: list[str] = []
    for _ in range(ATTEMPTS):
        raw = _ask(ctx, system, user, **image)
        try:
            data = json_object(raw)
            found = problems(data)
        except ValueError as exc:
            data, found = None, [f'JSON no válido: {exc}']
        if not found:
            return data
        user = clip(user.split('\n\nTu respuesta anterior')[0] +
                    '\n\nTu respuesta anterior tenía estos problemas; devuelve el JSON completo corregido:\n' +
                    '\n'.join(f'- {e}' for e in found))
    raise PreconditionFailed('; '.join(found))


def _requirement(ctx: CapabilityContext, requirement_id: str) -> requirements.Requirement:
    found = requirements.get_requirement(ctx.connection, requirement_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Requisito inexistente', requirement_id=requirement_id)
    return found


# --------------------------------------------------------------------------- asking for a draft

class RequirementDraft(BaseModel):
    title: str
    as_a: str = ''
    i_want: str = ''
    so_that: str = ''
    criteria: list[dict] = []
    definition_of_ready: list[str] = []
    definition_of_done: list[str] = []
    business_rules: str = ''
    assumptions: str = ''
    risks: str = ''
    out_of_scope: str = ''


class TestCaseDraft(BaseModel):
    __test__ = False

    title: str = Field(..., max_length=250)
    preconditions: str = ''
    steps: list[dict] = Field([], description='[{action, expected}]')
    priority: Literal['low', 'medium', 'high', 'critical'] = 'medium'
    type: Literal['functional', 'regression', 'smoke', 'exploratory'] = 'functional'


class GenerateInput(_Input):
    description: str = Field(..., max_length=20000)
    feature_id: str | None = Field(None, max_length=36)


class RequirementDraftOutput(BaseModel):
    draft: RequirementDraft


def _generate(ctx: CapabilityContext, data: GenerateInput) -> RequirementDraftOutput:
    feature = projects.get_feature(ctx.connection, data.feature_id) if data.feature_id else None
    context = {'name': feature.name, 'description': feature.attributes.get('description') or ''} if feature else None
    answer = _draft(ctx, requirements.story_messages(data.description, context), requirements.story_problems)
    return RequirementDraftOutput(draft=requirements.read_story(answer))


class CasesInput(_Input):
    requirement_id: str | None = Field(None, max_length=36)
    description: str = Field('', max_length=20000, description='Sin requisito: lo que debe verificarse')


class CasesOutput(BaseModel):
    test_cases: list[TestCaseDraft]


def _generate_cases(ctx: CapabilityContext, data: CasesInput) -> CasesOutput:
    story = requirement_record(ctx.connection, _requirement(ctx, data.requirement_id)) if data.requirement_id else None
    criteria = None if story else [{'text': data.description}]
    environments = execution.list_environments(ctx.connection, ctx.project_id)
    environment = {'name': environments[0].name, 'base_url': environments[0].base_url} if environments else None
    answer = _draft(ctx, drafting.cases_messages(story, criteria, environment), drafting.cases_problems)
    return CasesOutput(test_cases=[drafting.read_case(c) for c in answer['test_cases']])


class RefineInput(_Input):
    kind: Literal['requirement', 'test_case']
    item: dict = Field(..., description='El elemento como está en el formulario')
    instruction: str = Field(..., max_length=20000)


class RefineOutput(BaseModel):
    draft: dict


def _refine(ctx: CapabilityContext, data: RefineInput) -> RefineOutput:
    problems, read = (requirements.story_problems, requirements.read_story) if data.kind == 'requirement' else (
        drafting.case_problems, drafting.read_case)
    answer = _draft(ctx, drafting.refine_messages(REFINABLE[data.kind], data.item, data.instruction), problems)
    return RefineOutput(draft=read(answer))


class SourceInput(_Input):
    text: str = Field('', max_length=2_000_000)
    image_base64: str | None = Field(None, max_length=30_000_000)
    image_media_type: str = Field('image/png', max_length=100)


class SourceOutput(BaseModel):
    requirement: RequirementDraft
    test_cases: list[TestCaseDraft]


def _from_source(ctx: CapabilityContext, data: SourceInput) -> SourceOutput:
    answer = _draft(ctx, drafting.source_messages(data.text, bool(data.image_base64)),
                    lambda found: drafting.source_problems(found, requirements.story_problems),
                    image_b64=data.image_base64, image_media_type=data.image_media_type)
    return SourceOutput(requirement=requirements.read_story(answer['story']),
                        test_cases=[drafting.read_case(c) for c in (answer.get('test_cases') or [])
                                    if isinstance(c, dict) and str(c.get('title') or '').strip()])


class PageInput(_Input):
    url: str = Field(..., max_length=4000)


class TextOutput(BaseModel):
    text: str


def _page_text(ctx: CapabilityContext, data: PageInput) -> TextOutput:
    try:
        return TextOutput(text=fetch_url_text(data.url))
    except ValueError as exc:
        raise PreconditionFailed(str(exc)) from exc


class ReplyInput(_Input):
    kind: Literal['requirement', 'test_case']
    current: dict = Field({}, description='El elemento abierto')
    history: list[dict] = Field([], description='[{who, text}]')
    text: str = Field(..., max_length=20000)


def _reply(ctx: CapabilityContext, data: ReplyInput) -> TextOutput:
    return TextOutput(text=_ask(ctx, *drafting.chat_messages(REFINABLE[data.kind].lower(), data.current, data.history,
                                                             data.text)))


class CoherenceInput(_Input):
    requirement_id: str | None = Field(None, max_length=36)
    criterion_ids: list[str] = []
    preconditions: str = ''
    steps: list[dict] = []
    instruction: str = Field('', max_length=20000)


def _coherence(ctx: CapabilityContext, data: CoherenceInput) -> TextOutput:
    if not data.requirement_id or not data.criterion_ids:
        raise InvalidValue('Para validar coherencia primero elige el requisito que verifica y marca al menos un criterio.')
    story = requirement_record(ctx.connection, _requirement(ctx, data.requirement_id))
    criteria = [c for c in story['criteria'] if c['id'] in data.criterion_ids]
    return TextOutput(text=_ask(ctx, *drafting.coherence_messages(criteria, data.preconditions, data.steps,
                                                                  data.instruction)))


# --------------------------------------------------------------------------- keeping what the person accepted

class SaveInput(_Input):
    requirement: RequirementDraft | None = Field(None, description='El requisito nuevo')
    requirement_id: str | None = Field(None, max_length=36, description='…o uno que ya existe')
    test_cases: list[TestCaseDraft] = []
    source: Literal['ai', 'import']


class SaveOutput(BaseModel):
    requirement_id: str
    specification_ids: list[str]


def _schema(ctx: CapabilityContext, kind: str) -> representation.FieldSchema:
    """The project's default schema for that kind of record."""
    project = projects.get_project(ctx.connection, ctx.project_id)
    key = ((project.settings or {}).get('default_templates') or {}).get(kind) or DEFAULT_SCHEMAS[kind]
    return representation.resolve_schema(ctx.connection, ctx.project_id, key)


def _save(ctx: CapabilityContext, data: SaveInput) -> SaveOutput:
    if bool(data.requirement) == bool(data.requirement_id):
        raise InvalidValue('Indica el requisito nuevo, o uno que ya existe')
    feature_id = None
    if data.requirement:
        schema, draft = _schema(ctx, 'user_story'), data.requirement.model_dump()
        declared = {f.key for f in schema.fields}
        attributes = requirements.draft_attributes(draft, declared)
        if 'source' in declared:
            attributes['source'] = data.source
        requirement_id = _requirements._create(ctx, _requirements.CreateInput(
            title=draft['title'], schema_ref=schema.key, attributes=attributes,
            criteria=[{k: c.get(k) or '' for k in ('text', 'given', 'when', 'then')} for c in draft['criteria']])).id
    else:
        found = _requirement(ctx, data.requirement_id)
        requirement_id, feature_id = found.id, found.feature_id
    created = []
    for case in data.test_cases:
        steps = [{'action': str(s.get('action') or ''), 'expected': str(s.get('expected') or '')} for s in case.steps]
        created.append(_test_design._create(ctx, _test_design.CreateInput(
            title=case.title.strip(), preconditions=case.preconditions.strip(), priority=case.priority.upper(),
            test_type=case.type.upper(), feature_id=feature_id, schema_ref=_schema(ctx, 'test_case').key,
            source=data.source.upper(), steps=[s for s in steps if s['action'] or s['expected']],
            verifies={'requirement_id': requirement_id})).id)
    return SaveOutput(requirement_id=requirement_id, specification_ids=created)


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('requirements.drafts.generate', 'Una historia de usuario redactada por el modelo de IA desde una '
               'descripción. No guarda nada.', EffectClass.SUGGEST, GenerateInput, RequirementDraftOutput, _generate, **_REF),
    Capability('requirements.drafts.from_source', 'Un requisito y sus casos de prueba redactados por el modelo de IA '
               'desde un texto o una imagen. No guarda nada.', EffectClass.SUGGEST, SourceInput, SourceOutput,
               _from_source, **_REF),
    Capability('requirements.drafts.page_text', 'El texto visible de una página web, para usarlo como fuente.',
               EffectClass.READ, PageInput, TextOutput, _page_text),
    Capability('requirements.drafts.save', 'Guarda lo que la persona aceptó de un borrador: un requisito nuevo o uno que '
               'ya existe, y sus casos de prueba.', EffectClass.WRITE, SaveInput, SaveOutput, _save,
               events=('requirement.created', 'test_specification.created'), **_REF),
    Capability('test_design.drafts.generate', 'Casos de prueba redactados por el modelo de IA desde un requisito o una '
               'descripción. No guarda nada.', EffectClass.SUGGEST, CasesInput, CasesOutput, _generate_cases, **_REF),
    Capability('test_design.drafts.refine', 'Un requisito o un caso de prueba del formulario, refinado por el modelo de '
               'IA según una instrucción. No guarda nada.', EffectClass.SUGGEST, RefineInput, RefineOutput, _refine, **_REF),
    Capability('test_design.drafts.reply', 'Lo que el modelo de IA responde sobre el requisito o caso de prueba abierto.',
               EffectClass.SUGGEST, ReplyInput, TextOutput, _reply, **_REF),
    Capability('test_design.drafts.coherence', 'Si los pasos de un caso de prueba verifican los criterios que dice '
               'cubrir, según el modelo de IA.', EffectClass.SUGGEST, CoherenceInput, TextOutput, _coherence, **_REF),
]
