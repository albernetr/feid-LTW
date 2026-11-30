"""Which output documents can give shape to each report (CR-24)."""
from __future__ import annotations

from ..domain.document import DocumentStatus, DocumentTarget, DocumentTemplate
from . import evidence_document, health_report, rendering, specification_report

KINDS = ('story', 'test_case', 'case', 'suite', 'evidence', 'matrix')
OWN_TARGET = {'story': DocumentTarget.USER_STORY, 'test_case': DocumentTarget.TEST_CASE,
              'case': DocumentTarget.EXECUTABLE_CASE, 'suite': DocumentTarget.SUITE,
              'evidence': DocumentTarget.EVIDENCE, 'matrix': DocumentTarget.TRACEABILITY_MATRIX}
FIELDS = {**specification_report.FIELDS, **health_report.FIELDS, 'evidence': evidence_document.FIELDS}


def is_design(document: DocumentTemplate) -> bool:
    """A visual design, drawn with the data of one record; the others are sections the report fills in."""
    return document.target in (DocumentTarget.USER_STORY, DocumentTarget.TEST_CASE)


def _says_something(elements, kind: str) -> bool:
    for element in elements or ():
        attributes = element.get('attributes') or {}
        if element.get('kind') == 'FIELD':
            key = attributes.get('field_key')
            if kind in ('story', 'test_case') if rendering.is_own_field(attributes) else key in FIELDS[kind]:
                return True
        if _says_something(element.get('children'), kind):
            return True
    return False


def serves(document: DocumentTemplate, kind: str) -> bool:
    """One of that report's own, or a common one with something that report knows."""
    if document.status is not DocumentStatus.ACTIVE:
        return False
    return document.target is OWN_TARGET[kind] or \
        (document.target is DocumentTarget.SPECIFICATION and _says_something(document.body, kind))


def widgets(schemas) -> dict[str, str]:
    """{field: widget} the capture layouts of those schemas declare; of a repeated one, the first."""
    found: dict[str, str] = {}

    def visit(elements):
        for element in elements or ():
            attributes = element.get('attributes') or {}
            if element.get('kind') == 'FIELD' and attributes.get('field_key') and attributes.get('field_type'):
                found.setdefault(attributes['field_key'], attributes['field_type'])
            visit(element.get('children'))
    for schema in schemas:
        visit((schema.capture_layout or {}).get('body'))
    return found
