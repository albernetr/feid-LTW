"""The v1 side of the document engine (E5.3): a `Resolver` over the v1 data (`domain_resolve`, `core`) and the
translation of the Designer's v1 nodes (`{'kind': 'container', …}`) to `Element` dicts. The engine itself is
`feid_quality.modules.representation.application.rendering`. Everything here disappears with `app/`."""
from __future__ import annotations

from feid_quality.modules.representation.application import rendering

from feid_quality.entrypoints.web.representation.designer.nodes import element_from_node, node_from_element  # noqa: F401

from . import core, v2_bridge


def file_path(file_ref: dict) -> str:
    return str(core.ARTIFACTS / f'{file_ref["id"]}-{file_ref["filename"]}')


def snapshot(record=None, target=None, project_id=None, with_records=False) -> dict:
    """The photo of v1 data the document engine renders with (E5.4, option A): the chosen record, its related
    rows (a story's test cases) and, for listing tables, every record of the project."""
    related = v2_bridge.invoke('test_design.specifications.coverage', {'requirement_id': record['id']},
                               project_id=record['project_id'])['rows'] if record and target == 'user_story' else None
    table = {'user_story': 'user_stories', 'test_case': 'test_case_specs'}.get(target)
    records = core.list_project_items(table, project_id) if with_records and table and project_id else None
    return {'record': record, 'related': related or None, 'records': records}


def V1Resolver(record=None, target=None, project_id=None):
    data = snapshot(record, target, project_id, with_records=True)
    return rendering.SnapshotResolver(data['record'], data['related'], data['records'], file_path=file_path)


def layout_to_blocks(nodes, record=None, row=None, applies_to=None, project_id=None, related=None, field_types=None):
    """The Designer's v1 nodes rendered by the one engine (same arguments the v1 Designer always passed)."""
    ctx = rendering.RenderContext(resolver=V1Resolver(record, applies_to, project_id), record=record, project_id=project_id, target=applies_to,
                                  field_types=field_types, row=row, related=related)
    return rendering.elements_to_blocks([element_from_node(n) for n in nodes or []], ctx)
