"""The report of how one suite or one executable test has done (CR-14), as the sections an output document asks for.
It receives the figures (`execution.health_report`) and never learns where they came from."""
from __future__ import annotations

import datetime as dt

from ..domain import charts, document_blocks as rd
from . import rendering

FORMATS = {'suite': 'ltw.suite_group_report/1', 'case': 'ltw.case_report/1'}
DEFAULT_NAMES = {'suite': 'Suite (por defecto)', 'case': 'Caso ejecutable (por defecto)'}
DEFAULT_BODIES = {
    'suite': [{'field': 'suite_status', 'label': 'Estado'}, {'field': 'suite_kpis', 'label': 'Indicadores'},
              {'field': 'suite_trend', 'label': 'Ejecuciones por día'}, {'field': 'suite_members', 'label': 'Miembros'}],
    'case': [{'field': 'case_status', 'label': 'Estado'}, {'field': 'case_target', 'label': 'Método y ruta'},
             {'field': 'case_kpis', 'label': 'Indicadores'}, {'field': 'case_trend', 'label': 'Ejecuciones por día'},
             {'field': 'case_recent_runs', 'label': 'Corridas recientes'}]}


def _arrow(delta) -> str:
    return '—' if delta is None else (f'▲ +{delta}' if delta > 0 else (f'▼ {delta}' if delta < 0 else '= 0'))


def _when(iso: str) -> str:
    return dt.datetime.fromisoformat(iso).astimezone().strftime('%Y-%m-%d %H:%M')


def _ms(value) -> str:
    return f'{value} ms' if value is not None else '—'


def _status(status: str) -> str:
    return charts.STATUS_LABEL.get(status, 'Sin ejecutar')


def _resolve(field: str, data: dict):
    kind, _, what = (field or '').partition('_')
    if kind != data['kind']:
        return None
    if what == 'status':
        return {'kind': 'badge', 'label': _status(data['status']), 'color': charts.STATUS_COLOR.get(data['status'], '#6b7280')}
    if what == 'kpis':
        items = [{'value': f'{data["success_rate"]}%' if data['success_rate'] is not None else '—', 'label': 'Tasa de éxito'},
                 {'value': _arrow(data['delta']), 'label': 'vs. periodo anterior'},
                 {'value': data['runs'], 'label': 'Ejecuciones'}]
        if kind == 'case':
            items.append({'value': _ms(data['avg_duration_ms']), 'label': 'Respuesta media'})
        return {'kind': 'cards', 'items': items}
    if what == 'trend':
        return {'kind': 'trend_svg', 'markup': charts.trend_svg(data['trend']), 'caption': 'Verde: pasaron · Rojo: fallaron'}
    if what == 'members' and data.get('members'):
        return {'kind': 'table', 'columns': ['Miembro', 'Tipo', 'Estado'],
                'rows': [[m['name'], 'Flujo' if m['type'] == 'flow' else 'Caso', _status(m['status'])] for m in data['members']]}
    if what == 'target':
        return data.get('request') or None
    if what == 'recent_runs' and data.get('recent'):
        return {'kind': 'table', 'columns': ['Inicio', 'Estado', 'Duración', 'Detalle'],
                'rows': [[_when(r['started_at']), _status(r['status']), _ms(r['duration_ms']), r['detail'][:160]]
                         for r in data['recent']]}
    return None


def report(data: dict, body=None, name: str = '') -> dict:
    """The figures with the sections of `body` (an output document) or of the default one."""
    sections = rendering.build_sections(body or DEFAULT_BODIES[data['kind']], lambda f: _resolve(f, data), None)
    return {'format': FORMATS[data['kind']], **data, 'template_name': name or DEFAULT_NAMES[data['kind']],
            'sections': sections}


def document(data: dict, file_path=lambda ref: None) -> dict:
    return rd.doc(data['title'], rendering.sections_to_blocks(data['sections'], file_path=file_path),
                  meta=f'Últimos {data["period"]["days"]} días · generado {_when(data["generated_at"])}')
