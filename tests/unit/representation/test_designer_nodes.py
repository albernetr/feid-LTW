"""E5.4: the Designer's editing format — what it drops, and that an untouched template round-trips unchanged."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.entrypoints.web.representation.designer import nodes  # noqa: E402


def test_cleaning_a_design_drops_what_cannot_render():
    cleaned = nodes.clean_layout_region([
        {'kind': 'container', 'direction': 'row', 'children': [{'kind': 'text', 'value': 'Hola'}, {'kind': 'bogus'}]},
        {'kind': 'repeat', 'field_key': '', 'children': []},          # a repetition with no table field to repeat
    ])
    assert [n['kind'] for n in cleaned] == ['container']
    assert [c['kind'] for c in cleaned[0]['children']] == ['text']


def test_an_untouched_template_compares_equal_after_normalizing():
    raw = [{'kind': 'group', 'label': 'General', 'children': [{'kind': 'field', 'label': 'Impacto', 'field_type': 'radio',
                                                              'options': ['alto', 'bajo']}]}]
    once = nodes.normalize_template_body(raw, 'user_story')
    layout = nodes.layout_from_nodes(once)
    again = nodes.normalize_template_body(nodes.nodes_from_layout(layout), 'user_story')
    assert nodes.layout_from_nodes(again) == layout   # saving without changes must not look like a change


def test_a_story_template_is_never_saved_without_its_built_in_fields(monkeypatch):
    monkeypatch.setattr(nodes, 'BASE_FIELD_DEFS', [])
    with pytest.raises(RuntimeError):
        nodes.fields_from_nodes([], 'user_story')
    assert nodes.fields_from_nodes([], 'test_case') == []     # a test case schema has only its custom fields
