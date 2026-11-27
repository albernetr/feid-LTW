"""E5.3: one store of document templates and one engine for them."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.bootstrap.runtime import build_runtime  # noqa: E402
from feid_quality.capabilities import CapabilityError, ErrorCode  # noqa: E402
from feid_quality.modules.governance.api import Actor, ActorKind  # noqa: E402
from feid_quality.modules.representation.application import rendering  # noqa: E402
from feid_quality.platform.persistence.engine import memory_url  # noqa: E402

HUMAN = Actor('human-1', ActorKind.HUMAN, 'Tester')


@pytest.fixture
def rt():
    runtime = build_runtime(memory_url())
    runtime.pid = runtime.pipeline.invoke('projects.create', {'name': 'P'}, actor=HUMAN)['id']
    return runtime


def call(rt, capability, payload=None):
    return rt.pipeline.invoke(capability, payload, actor=HUMAN, project_id=rt.pid)


def test_builtin_documents_are_read_only_and_a_copy_is_editable(rt):
    keys = {d['key'] for d in call(rt, 'representation.documents.list')['documents']}
    assert {'executive_report', 'detailed_specification', 'traceability_matrix'} <= keys
    with pytest.raises(CapabilityError) as refused:
        call(rt, 'representation.documents.update', {'key': 'executive_report', 'name': 'Otro'})
    assert refused.value.code is ErrorCode.PRECONDITION_FAILED
    copy = call(rt, 'representation.documents.clone', {'key': 'executive_report'})
    footer = [{'id': 'f', 'kind': 'TEXT', 'attributes': {'value': 'pie'}, 'children': []}]
    assert call(rt, 'representation.documents.update', {'key': copy['key'], 'footer': footer})['version'] == 2
    with pytest.raises(CapabilityError) as invalid:   # a TEXT never has children
        call(rt, 'representation.documents.update', {'key': copy['key'], 'body': [dict(footer[0], children=footer)]})
    assert invalid.value.code is ErrorCode.VALIDATION_ERROR


def test_section_mode_leaves_out_what_a_record_does_not_have():
    body = [{'id': 'a', 'kind': 'FIELD', 'attributes': {'label': 'Resumen', 'field_key': 'summary', 'section': True}},
            {'id': 'b', 'kind': 'FIELD', 'attributes': {'label': 'Riesgos', 'field_key': 'risks', 'section': True}}]
    sections = rendering.build_sections(body, {'summary': 'Todo en verde'}.get, None)
    assert [s['label'] for s in sections] == ['Resumen']
    assert rendering.sections_to_blocks(sections) == [{'kind': 'heading', 'text': 'Resumen', 'level': 2},
                                                      {'kind': 'text', 'text': 'Todo en verde'}]


def test_layout_mode_falls_back_to_the_example_and_then_to_a_placeholder():
    field = {'id': 'f', 'kind': 'FIELD', 'attributes': {'field_key': 'as_a'}}
    assert rendering.elements_to_blocks([field]) == [{'kind': 'text', 'text': rendering.LOREM}]
    with_example = dict(field, attributes={'field_key': 'as_a', 'element_data': 'Como tester'})
    [block] = rendering.elements_to_blocks([with_example])
    assert (block['kind'], block['children']) == ('group', [{'kind': 'text', 'text': 'Como tester'}])
