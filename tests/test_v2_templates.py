"""E5.2: a v1 story input template becomes a FieldSchema without losing its form."""
from app import v2_templates

V1_BODY = [
    {'id': 'g1', 'kind': 'group', 'label': 'General', 'icon': 'edit_note', 'as_tab': False, 'width': 'full', 'col_span': None,
     'children': [
         {'id': 'f1', 'kind': 'field', 'label': 'Título', 'field_key': 'title', 'field_type': None, 'width': 'full',
          'col_span': None, 'options': None},
         {'id': 'f2', 'kind': 'field', 'label': 'Story points', 'field_key': 'story_points', 'field_type': None,
          'width': 'half', 'col_span': None, 'options': None},
         {'id': 'f3', 'kind': 'field', 'label': 'Como', 'field_key': 'as_a', 'field_type': None, 'width': 'full',
          'col_span': None, 'options': None}]},
    {'id': 'f4', 'kind': 'field', 'label': 'Impacto', 'field_key': 'impacto', 'field_type': 'radio', 'width': 'full',
     'col_span': 6, 'options': ['alto', 'bajo']},
]


def test_the_form_round_trips_exactly():
    assert v2_templates.nodes_from_layout(v2_templates.layout_from_nodes(V1_BODY)) == V1_BODY


def test_fields_are_typed_and_core_fields_stay_out_of_the_schema():
    fields = {f['key']: f for f in v2_templates.fields_from_nodes(V1_BODY)}
    assert 'title' not in fields                                    # a core field of the requirement
    assert {'as_a', 'i_want', 'so_that', 'business_rules', 'risks'} <= set(fields)
    assert fields['story_points']['type'] == 'INTEGER'              # shown by the template: a real field
    assert (fields['impacto']['type'], fields['impacto']['allowed_values'], fields['impacto']['field_id']) == \
        ('STRING', ['alto', 'bajo'], 'f4')
