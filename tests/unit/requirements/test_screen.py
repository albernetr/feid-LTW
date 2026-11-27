"""E5.5: how the requirements screen draws a schema field and what it sends back."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.entrypoints.web.design_system.components.schema_form import declared_values, widget_of  # noqa: E402
from feid_quality.entrypoints.web.requirements.screen import _criteria_payload, _criteria_state  # noqa: E402


def test_a_field_is_edited_with_the_layouts_widget_or_what_its_type_implies():
    assert widget_of({'type': 'STRING'}, {'field_type': 'text'}) == 'text'
    assert widget_of({'type': 'STRING'}, {}) == 'textarea'
    assert widget_of({'type': 'STRING', 'allowed_values': ['a']}, {}) == 'radio'
    assert widget_of({'type': 'INTEGER'}, {}) == 'number'
    checklist = {'type': 'ARRAY', 'item_type': 'DICTIONARY', 'properties': [{'key': 'text'}, {'key': 'done'}]}
    assert widget_of(checklist, {}) == 'checklist'


def test_only_what_the_schema_declares_travels_and_criteria_round_trip():
    assert declared_values([{'key': 'as_a'}], {'as_a': 'x', 'other': 1, 'legacy': {'v': 1}}) == {'as_a': 'x', 'legacy': {'v': 1}}
    stored = [{'id': 'c1', 'code': 'CA-1', 'text': '', 'format': 'GHERKIN',
               'attributes': {'given': 'g', 'when': 'w', 'then': 't', 'legacy': {'status': 'met'}}},
              {'id': 'c2', 'text': 'libre', 'format': 'FREE_TEXT', 'attributes': {}}]
    assert _criteria_payload(_criteria_state(stored)) == [
        {'text': '', 'given': 'g', 'when': 'w', 'then': 't', 'id': 'c1', 'legacy': {'status': 'met'}},
        {'text': 'libre', 'id': 'c2'}]
