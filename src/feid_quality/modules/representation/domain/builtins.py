"""Built-in schemas: the first entries of the catalog (2026-11-27). Global, read-only (clone to adapt), with
stable ids so every installation shares them. Their capture layouts come from the v1 built-in input templates
(`app/default_spec_templates.json`, moved here in E5.2) without the planning and team-process fields (definition
of ready / done, story points, assignee): a team that wants them adds them to its own schema."""
from __future__ import annotations

import datetime as dt

from feid_quality.shared_kernel.artifacts import ArtifactType

from .fields import FieldDefinition
from .schema import FieldSchema, SchemaStatus

BUILTIN_ACTOR = 'feid-quality'
_EPOCH = dt.datetime(2026, 11, 27, tzinfo=dt.timezone.utc)


def _text(field_id: str, key: str, label: str, description: str = '') -> FieldDefinition:
    return FieldDefinition(field_id=field_id, key=key, label=label, description=description)


# The base of every requirement: the context test design needs. Same field ids in every schema that has them.
BASE_FIELDS = (
    _text('f0b1a000-0000-4000-8000-000000000001', 'business_rules', 'Reglas de negocio',
          'De ahí salen las condiciones de prueba y los casos borde'),
    _text('f0b1a000-0000-4000-8000-000000000002', 'assumptions', 'Supuestos', 'Lo que la prueba da por cierto'),
    _text('f0b1a000-0000-4000-8000-000000000003', 'risks', 'Riesgos', 'Decide cuánto probar'),
    _text('f0b1a000-0000-4000-8000-000000000004', 'out_of_scope', 'Fuera de alcance', 'Lo que no se prueba'),
    _text('f0b1a000-0000-4000-8000-000000000005', 'source', 'Origen'),
)
STORY_FIELDS = (
    _text('f0b1a000-0000-4000-8000-000000000101', 'as_a', 'Como'),
    _text('f0b1a000-0000-4000-8000-000000000102', 'i_want', 'Quiero'),
    _text('f0b1a000-0000-4000-8000-000000000103', 'so_that', 'Para'),
)


# --------------------------------------------------------------------------- capture layouts

def _container(element_id: str, label: str, icon: str, *children) -> dict:
    return {'id': element_id, 'kind': 'CONTAINER',
            'attributes': {'label': label, 'icon': icon, 'as_tab': False, 'width': 'full', 'col_span': None},
            'children': list(children)}


def _field(element_id: str, key: str, label: str, width: str = 'full') -> dict:
    """A FIELD element. `field_key` is a schema field or a core field of the artifact (title, criteria…)."""
    return {'id': element_id, 'kind': 'FIELD',
            'attributes': {'label': label, 'field_key': key, 'field_type': None, 'width': width, 'col_span': None,
                           'options': None},
            'children': []}


def _general(prefix: str) -> dict:
    return _container(f'{prefix}-general', 'General', 'edit_note',
                      _field(f'{prefix}-title', 'title', 'Título'),
                      _field(f'{prefix}-feature', 'feature_id', 'Funcionalidad'),
                      _field(f'{prefix}-priority', 'priority', 'Prioridad', 'half'),
                      _field(f'{prefix}-status', 'status', 'Estado', 'half'),
                      _field(f'{prefix}-depends', 'depends_on', 'Depende de'))


def _business(prefix: str) -> dict:
    return _container(f'{prefix}-business', 'Negocio', 'business_center',
                      _field(f'{prefix}-rules', 'business_rules', 'Reglas de negocio'),
                      _field(f'{prefix}-assumptions', 'assumptions', 'Supuestos'),
                      _field(f'{prefix}-risks', 'risks', 'Riesgos'),
                      _field(f'{prefix}-out', 'out_of_scope', 'Fuera de alcance'))


def _tests(prefix: str) -> dict:
    return _container(f'{prefix}-tests', 'Casos de prueba', 'science',
                      _field(f'{prefix}-linked', 'linked_test_cases', 'Casos de prueba'))


USER_STORY_LAYOUT = {'body': [
    _general('us'),
    _container('us-summary', 'Resumen', 'description',
               _field('us-as-a', 'as_a', 'Como (rol)'),
               _field('us-i-want', 'i_want', 'Quiero (acción o funcionalidad)'),
               _field('us-so-that', 'so_that', 'Para (beneficio o razón)')),
    _container('us-criteria', 'Criterios de aceptación', 'checklist',
               _field('us-criteria-list', 'criteria', 'Criterios de aceptación')),
    _business('us'),
    _tests('us'),
]}

REQUIREMENT_LAYOUT = {'body': [
    _general('rq'),
    _container('rq-content', 'Contenido', 'description', _field('rq-content-text', 'content', 'Contenido (formato libre)')),
    _container('rq-criteria', 'Criterios de aceptación', 'checklist',
               _field('rq-criteria-list', 'criteria', 'Criterios de aceptación')),
    _business('rq'),
    _tests('rq'),
]}

GHERKIN_LAYOUT = {'body': [
    _general('gk'),
    _container('gk-criteria', 'Criterios', 'checklist',
               _field('gk-given', 'given', 'Dado (contexto inicial)'),
               _field('gk-when', 'when', 'Cuando (acción)'),
               _field('gk-then', 'then', 'Entonces (resultado esperado)')),
    _business('gk'),
]}


def _builtin(schema_id: str, key: str, name: str, fields, description: str, layout: dict) -> FieldSchema:
    return FieldSchema(id=schema_id, key=key, version=1, name=name, artifact_type=ArtifactType.REQUIREMENT,
                       status=SchemaStatus.ACTIVE, fields=tuple(fields), created_by=BUILTIN_ACTOR,
                       created_at=_EPOCH, updated_by=BUILTIN_ACTOR, updated_at=_EPOCH, description=description,
                       is_builtin=True, capture_layout=layout)


REQUIREMENT = _builtin('5c4e0000-0000-4000-8000-000000000001', 'requirement', 'Requisito (formato libre)', BASE_FIELDS,
                       'Base de todo requisito, de cualquier tipo, con su contenido en texto libre', REQUIREMENT_LAYOUT)
USER_STORY = _builtin('5c4e0000-0000-4000-8000-000000000002', 'user_story', 'Historia de usuario', (*STORY_FIELDS, *BASE_FIELDS),
                      'Requisito con la forma Como / Quiero / Para y sus criterios de aceptación', USER_STORY_LAYOUT)
GHERKIN = _builtin('5c4e0000-0000-4000-8000-000000000003', 'gherkin', 'Criterios de aceptación (Gherkin)', BASE_FIELDS,
                   'Dado / Cuando / Entonces, para criterios de aceptación ejecutables', GHERKIN_LAYOUT)

# The ISTQB test case (moved in E5.4): its fields are all core fields of a test specification.
TEST_CASE_LAYOUT = {'body': [
    _container('tc-general', 'General', 'edit_note',
               _field('tc-title', 'title', 'Título'), _field('tc-story', 'story_id', 'Historia de usuario'),
               _field('tc-feature', 'feature_id', 'Funcionalidad'), _field('tc-priority', 'priority', 'Prioridad', 'half'),
               _field('tc-type', 'type', 'Tipo', 'half'), _field('tc-linked', 'linked_case_id', 'Caso API/UI automatizado')),
    _container('tc-content', 'Contenido', 'science',
               _field('tc-pre', 'preconditions', 'Precondición'), _field('tc-steps', 'steps', 'Pasos de ejecución')),
]}
TEST_CASE = FieldSchema(id='5c4e0000-0000-4000-8000-000000000101', key='test_case_istqb', version=1,
                        name='Caso de prueba (ISTQB)', artifact_type=ArtifactType.TEST_SPECIFICATION,
                        status=SchemaStatus.ACTIVE, fields=(), created_by=BUILTIN_ACTOR, created_at=_EPOCH,
                        updated_by=BUILTIN_ACTOR, updated_at=_EPOCH, is_builtin=True, capture_layout=TEST_CASE_LAYOUT,
                        description='Precondición, pasos y resultado esperado, con prioridad.')

# The defect (E6.4a): its core (title, severity, priority, status, evidence) is fixed; these fields are what a
# report usually adds, and a project clones the schema to adapt them.
DEFECT_FIELDS = (
    _text('f0b1a000-0000-4000-8000-000000000201', 'steps_to_reproduce', 'Pasos para reproducir',
          'Lo que hay que hacer para verlo; la evidencia trae la petición exacta'),
    _text('f0b1a000-0000-4000-8000-000000000202', 'expected_result', 'Resultado esperado'),
    _text('f0b1a000-0000-4000-8000-000000000203', 'actual_result', 'Resultado obtenido'),
    _text('f0b1a000-0000-4000-8000-000000000204', 'impact', 'Impacto', 'A quién afecta y cuánto'),
    _text('f0b1a000-0000-4000-8000-000000000205', 'workaround', 'Solución temporal'),
)
DEFECT_LAYOUT = {'body': [
    _container('df-general', 'General', 'bug_report',
               _field('df-title', 'title', 'Título'), _field('df-severity', 'severity', 'Severidad', 'half'),
               _field('df-priority', 'priority', 'Prioridad', 'half'), _field('df-description', 'description', 'Descripción')),
    _container('df-detail', 'Detalle', 'description',
               _field('df-steps', 'steps_to_reproduce', 'Pasos para reproducir'),
               _field('df-expected', 'expected_result', 'Resultado esperado'),
               _field('df-actual', 'actual_result', 'Resultado obtenido'),
               _field('df-impact', 'impact', 'Impacto'), _field('df-workaround', 'workaround', 'Solución temporal')),
]}
DEFECT = FieldSchema(id='5c4e0000-0000-4000-8000-000000000201', key='defect', version=1, name='Defecto',
                     artifact_type=ArtifactType.DEFECT, status=SchemaStatus.ACTIVE, fields=DEFECT_FIELDS,
                     created_by=BUILTIN_ACTOR, created_at=_EPOCH, updated_by=BUILTIN_ACTOR, updated_at=_EPOCH,
                     is_builtin=True, capture_layout=DEFECT_LAYOUT,
                     description='Pasos para reproducir, resultado esperado y obtenido, impacto y solución temporal.')

BUILTINS = (REQUIREMENT, USER_STORY, GHERKIN, TEST_CASE, DEFECT)
DEFAULT_REQUIREMENT_SCHEMA = USER_STORY.key   # what the v1 always captured
