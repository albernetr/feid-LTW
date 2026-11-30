"""The v1 hosts the template Designer, which moved to `feid_quality.entrypoints.web.representation.designer` (E5.4):
this module only supplies what the Designer asks of its host (`DesignerHost`) with the v1's data and mounts its
routes. Everything here disappears with `app/`."""
from contextlib import contextmanager

from feid_quality.entrypoints.web.representation.designer import editor
from feid_quality.entrypoints.web.representation.designer.host import set_host

from .. import core, v2_bridge, v2_render
from .common import frame, protected_page, require_project

# Kept for the v1 tests that render Designer nodes directly.
layout_to_blocks = v2_render.layout_to_blocks
_LOREM = 'Lorem ipsum dolor sit amet, consectetur adipiscing elit.'


class V1DesignerHost:
    def invoke(self, capability_id, payload=None, *, project_id=None):
        return v2_bridge.invoke(capability_id, payload, project_id=project_id)

    def active_project_id(self):
        return core.get_active_project_id()

    @contextmanager
    def frame(self, title, route, **options):
        with frame(title, route, **options):
            yield

    def require_project(self):
        return require_project()

    def preview_records(self, target, project_id):
        if target == 'user_story':
            return [{'id': s['id'], 'title': s.get('title') or s['id'][:8]} for s in core.list_stories(project_id)]
        if target == 'test_case':
            return [{'id': t['id'], 'title': t.get('title') or t['id'][:8]}
                    for t in core.list_project_items('test_case_specs', project_id)]
        return []

    def preview_record(self, target, record_id):
        if target == 'user_story':
            return core.get_story(record_id)
        if target == 'test_case':
            return core.get_test_case_spec(record_id)
        return None

    def snapshot(self, record, target, project_id):
        return v2_render.snapshot(record, target, project_id, with_records=True)

    def input_preview_html(self, draft_template):
        return v2_bridge.invoke('representation.specification_reports.preview', {
            'applies_to': draft_template.get('applies_to', 'report'), 'name': draft_template.get('name') or '',
            'body': draft_template.get('body') or []})['html']

    def serve_html(self, owner_id, name, html):
        filename = f'{owner_id}-{name}'
        (core.ARTIFACTS / filename).write_text(html, encoding='utf-8')
        return f'/evidence/{owner_id}/{filename}'


set_host(V1DesignerHost())


@protected_page(editor.ROUTE)
def report_designer_list():
    editor.designer_list()


@protected_page(f'{editor.ROUTE}/edit')
def report_designer_edit(doc: str = '', schema: str = ''):
    editor.designer_edit(doc, schema)
