"""The v1 side of the document engine (E5.3): a `Resolver` over the v1 data (`domain_resolve`, `core`) and the
translation of the Designer's v1 nodes (`{'kind': 'container', …}`) to `Element` dicts. The engine itself is
`feid_quality.modules.representation.application.rendering`. Everything here disappears with `app/`."""
from __future__ import annotations

from feid_quality.modules.representation.application import rendering

from . import core, domain_resolve


def file_path(file_ref: dict) -> str:
    return str(core.ARTIFACTS / f'{file_ref["id"]}-{file_ref["filename"]}')


class V1Resolver:
    """Reads the record being rendered the way the v1 always did."""
    def field(self, field_key, source, record, row=None, column_index=None):
        return domain_resolve.resolve_field(field_key, source, record, row=row, column_index=column_index)

    def related_field(self, field_key, related):
        return domain_resolve.resolve_related(field_key, related)

    def custom_value(self, record, field_key):
        return (record.get('custom_fields') or {}).get(field_key) if record else None

    def table_field(self, field_key, record):
        return domain_resolve.resolve_table_field(field_key, record)

    def repeat_rows(self, field_key, record):
        return domain_resolve.repeat_rows(field_key, record)

    def related_rows(self, target, record):
        return domain_resolve.related_rows(target, record)

    def listing_rows(self, columns, target, project_id):
        return domain_resolve.listing_rows(columns, target, project_id)

    def file_path(self, file_ref):
        return file_path(file_ref)


def element_from_node(node: dict) -> dict:
    """A Designer v1 node as an `Element` dict, lossless: everything but id/kind/children is an attribute."""
    return {'id': node.get('id') or core.uid(), 'kind': (node.get('kind') or '').upper(),
            'attributes': {k: v for k, v in node.items() if k not in ('id', 'kind', 'children')},
            'children': [element_from_node(c) for c in node.get('children') or []]}


def node_from_element(element: dict) -> dict:
    node = dict(element.get('attributes') or {})
    node['id'] = element['id']
    node['kind'] = (element.get('kind') or '').lower()
    if element.get('children') or element.get('kind') in ('CONTAINER', 'REPEAT', 'RELATED'):
        node['children'] = [node_from_element(c) for c in element.get('children') or []]
    return node


def layout_to_blocks(nodes, record=None, row=None, applies_to=None, project_id=None, related=None, field_types=None):
    """The Designer's v1 nodes rendered by the one engine (same arguments the v1 Designer always passed)."""
    ctx = rendering.RenderContext(resolver=V1Resolver(), record=record, project_id=project_id, target=applies_to,
                                  field_types=field_types, row=row, related=related)
    return rendering.elements_to_blocks([element_from_node(n) for n in nodes or []], ctx)
