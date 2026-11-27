"""Built-in document templates (E5.3): the v1 classic output templates (`app/default_spec_templates.json`), moved
here as `Element` trees. Global, read-only (clone to adapt), with stable ids. Each FIELD names a report field the
target's data source resolves (summary, coverage, criteria, matrix…)."""
from __future__ import annotations

import datetime as dt

from .document import DocumentStatus, DocumentTarget, DocumentTemplate

BUILTIN_ACTOR = 'feid-quality'
_EPOCH = dt.datetime(2026, 11, 27, tzinfo=dt.timezone.utc)


def _field(element_id: str, key: str, label: str) -> dict:
    """A report section: its label as heading, the resolved value below (the classic templates' only element)."""
    return {'id': element_id, 'kind': 'FIELD',
            'attributes': {'label': label, 'field_key': key, 'field_type': None, 'width': 'full', 'col_span': None,
                           'section': True},
            'children': []}


def _builtin(document_id: str, key: str, name: str, description: str, fields) -> DocumentTemplate:
    body = tuple(_field(f'{key}-{i}', field_key, label) for i, (field_key, label) in enumerate(fields))
    return DocumentTemplate(id=document_id, key=key, name=name, target=DocumentTarget.SPECIFICATION,
                            status=DocumentStatus.ACTIVE, body=body, version=1, created_by=BUILTIN_ACTOR,
                            created_at=_EPOCH, updated_by=BUILTIN_ACTOR, updated_at=_EPOCH, description=description,
                            is_builtin=True)


EXECUTIVE = _builtin('d0c00000-0000-4000-8000-000000000001', 'executive_report', 'Reporte ejecutivo',
                     'Resumen corto para quien no necesita el detalle completo.',
                     [('summary', 'Resumen'), ('coverage', 'Cobertura'), ('risks', 'Riesgos')])
DETAILED = _builtin('d0c00000-0000-4000-8000-000000000002', 'detailed_specification', 'Especificación detallada',
                    'Documento completo de nivel profesional: historia, criterios, reglas, casos de prueba y '
                    'trazabilidad.',
                    [('story', 'Historia de usuario'), ('criteria', 'Criterios de aceptación'),
                     ('definition_of_ready', 'Definición de Listo'), ('definition_of_done', 'Definición de Hecho'),
                     ('business_rules', 'Reglas de negocio'), ('assumptions', 'Supuestos'),
                     ('business_risks', 'Riesgos'), ('out_of_scope', 'Fuera de alcance'),
                     ('dependencies', 'Depende de'), ('test_cases', 'Casos de prueba'),
                     ('traceability', 'Trazabilidad')])
MATRIX = _builtin('d0c00000-0000-4000-8000-000000000003', 'traceability_matrix', 'Matriz de trazabilidad',
                  'Historias, sus casos de prueba y el estado de cada uno.',
                  [('matrix', 'Matriz HU → Casos de prueba → Estado')])

BUILTIN_DOCUMENTS = (EXECUTIVE, DETAILED, MATRIX)
