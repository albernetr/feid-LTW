"""A defect as a file (CR-22): its data (JSON), its brief (Markdown) or a document (HTML, PDF, Word)."""
from __future__ import annotations

import base64
import json
from typing import Literal

from pydantic import BaseModel, Field

from feid_quality.modules.defects import api as defects
from feid_quality.modules.representation import api as representation
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability
from .defects import DEFECT, DefectRef
from .history import MEDIA

rd = representation.blocks
BODY_MAX = 20_000


def field_labels(ctx: CapabilityContext, d: defects.Defect) -> dict[str, str]:
    """The labels of its schema's fields, in order."""
    schema = representation.resolve_schema(ctx.connection, ctx.project_id, d.schema_ref, d.schema_version)
    return {f.key: f.label for f in schema.fields}


def _code(value) -> dict:
    return rd.code(json.dumps(value, indent=2, ensure_ascii=False, default=str), 'json')


def body_text(body) -> str:
    return body if isinstance(body, str) else '' if body is None else json.dumps(body, indent=2, ensure_ascii=False)


def document(d: defects.Defect, labels: dict[str, str]) -> dict:
    """What it is, what its schema's fields say, its frozen evidence and how its fix was verified, as blocks."""
    blocks = [rd.kv([('Estado', defects.STATUS_LABELS[d.status]), ('Severidad', defects.SEVERITY_LABELS[d.severity]),
                     ('Prioridad', defects.PRIORITY_LABELS[d.priority.value]),
                     ('Detectado', defects.DETECTION_LABELS[d.detection.kind])]
                    + ([('Nota', d.status_note)] if d.status_note else []))]
    if d.description:
        blocks.append(rd.text(d.description))
    values = defects.shown_attributes(d, labels)
    if values:
        blocks += [rd.heading('Detalle', 2), rd.kv(values)]
    brief = d.failure_brief
    if brief:
        blocks += [rd.heading('Evidencia', 2), rd.text(brief.get('title') or '')]
        failed = (brief.get('expected') or {}).get('failed') or []
        if failed:
            blocks.append(rd.bullet_list([f'{f.get("assertion")} → {json.dumps(f.get("actual"), ensure_ascii=False)[:300]}'
                                          for f in failed]))
        if brief.get('error'):
            blocks.append(rd.text(f'Error: {brief["error"]}'))
        if brief.get('request'):
            blocks += [rd.heading('Petición', 3), _code(brief['request'])]
        if brief.get('response'):
            response = brief['response']
            blocks += [rd.heading(f'Respuesta · HTTP {response.get("status") or "—"}', 3),
                       rd.code(body_text(response.get('body'))[:BODY_MAX], 'json')]
        if (brief.get('repro') or {}).get('curl'):
            blocks += [rd.heading('Cómo reproducirlo', 3), rd.code(brief['repro']['curl'], 'bash')]
    if d.verifications:
        blocks += [rd.heading('Verificaciones', 2), rd.bullet_list([
            f'{"Pasó" if v.passed else "Falló"} · {v.at.astimezone():%Y-%m-%d %H:%M}' for v in d.verifications])]
    return rd.doc(f'{d.code or ""} {d.title}'.strip(), blocks,
                  meta=f'Defecto · generado {utc_now().astimezone():%Y-%m-%d %H:%M}')


def as_file(ctx: CapabilityContext, d: defects.Defect, kind: str) -> tuple[str, bytes]:
    """(file name, content) in `kind`: json, md, html, pdf or docx."""
    stem = d.code or d.id[:8]
    if kind == 'json':
        payload = {'format': 'ltw.defect/1', 'code': d.code, 'title': d.title, 'status': d.status.value,
                   'severity': d.severity.value, 'priority': d.priority.value, 'description': d.description,
                   'attributes': d.attributes, 'failure': d.failure_brief}
        return f'{stem}.ltw.json', json.dumps(payload, indent=2, ensure_ascii=False, default=str).encode('utf-8')
    if kind == 'md':
        text = f'# {d.code or ""} {d.title}'.replace('#  ', '# ') + \
            f'\n\nEstado: {defects.STATUS_LABELS[d.status]} · Severidad: {defects.SEVERITY_LABELS[d.severity]}\n\n' \
            f'{d.description}\n\n{d.failure_brief.get("brief_markdown") or ""}'.rstrip() + '\n'
        return f'{stem}.md', text.encode('utf-8')
    return f'{stem}.{kind}', representation.export_report(document(d, field_labels(ctx, d)), kind)


class ExportInput(DefectRef):
    format: Literal['json', 'md', 'html', 'pdf', 'docx'] = Field('json', description='json: sus datos con su '
                                                                 'ltw.failure/1; md: su brief; los demás: un documento')


class ExportOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str


def _export(ctx: CapabilityContext, data: ExportInput) -> ExportOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    ctx.touch(DEFECT, found.id, found.version)
    filename, content = as_file(ctx, found, data.format)
    return ExportOutput(filename=filename, media_type={'json': 'application/json', **MEDIA}[data.format],
                        content_base64=base64.b64encode(content).decode('ascii'))


CAPABILITIES = [
    Capability('defects.export', 'Un defecto como archivo: sus datos con su ltw.failure/1 (JSON), su brief (Markdown) o '
               'un documento (HTML, PDF, Word).', EffectClass.READ, ExportInput, ExportOutput, _export,
               requires_project=True),
]
