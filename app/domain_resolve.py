"""Resuelve `Source` contra datos REALES de un proyecto (Historia de usuario / Caso de prueba) para un árbol
`Element`/`ElementSlot` -- el componente externo al modelo de dominio que `docs/design/plantillas-dominio.md`
deja explícitamente fuera de `Element`/`ElementSchema`/`Source` (ver esa sección: "es responsabilidad de
quien use el Element"). `domain_render.py` es ese "quien" -- llama a estas funciones ANTES de caer a
`elementData`/lorem ipsum; si no hay registro elegido (o el campo no tiene dato), el llamador ya sabe caer al
mismo respaldo que usaba sin resolutor.

Replica EXACTAMENTE la lógica que ya vivía (sin usarse) en `app/pages/report_designer.py`
(`_resolve_field_value`/`_resolve_related_value`/`_resolve_table_field_value`/`_resolve_listing_cell`/
`_listing_table_block`) -- se porta, no se reinventa: esas funciones quedaban ahí a propósito como
referencia para este momento (ver el plan de Fase 4/5). Única diferencia real: leen argumentos sueltos (no
un diccionario de nodo legacy), para que `domain_render.py` se los pase desde `Element.attributes`."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from . import core
from feid_quality.modules.representation.application import rendering

PREVIEW_TABLE_BY_APPLIES_TO = {'user_story': 'user_stories', 'test_case': 'test_case_specs'}


def resolve_field(field_key: Optional[str], source: Optional[str], record: Optional[dict],
                   row: Optional[list] = None, column_index: Optional[int] = None) -> Optional[str]:
    """Valor real de un `FIELD` simple (nunca de forma rica -- eso lo decide el llamador antes, mirando
    `field_type`/`field_types`). `source == 'row'` no mira `record` en absoluto: se resuelve contra `row`
    (una fila real o de ejemplo, ambas la misma forma: una lista de celdas) usando `column_index`."""
    if source == 'row':
        if row is None or column_index is None or column_index >= len(row):
            return None
        value = row[column_index]
        return str(value) if value not in (None, '') else None
    if record is None or not field_key:
        return None
    value = (record.get('custom_fields') or {}).get(field_key) if source == 'template' else record.get(field_key)
    if isinstance(value, (list, dict)) or value in (None, ''):
        return None
    return str(value)


def resolve_related(field_key: Optional[str], related: Optional[dict]) -> Optional[str]:
    """Valor real de un `FIELD` con `source == 'related'`: `related` es UN row de `core.story_coverage(hu_id)`
    (`{'spec', 'last_run', 'automated'}`) o un related de ejemplo con la misma forma -- None fuera de un
    `RELATED` (o si ese Caso de prueba no tiene corrida todavía, los 2 campos sintéticos de corrida devuelven
    un texto real igual, nunca None, porque "sin corridas" ES el dato real, no una ausencia de dato)."""
    if related is None or not field_key:
        return None
    if field_key in ('_last_run_status', '_last_run_at'):
        last_run = related.get('last_run')
        if not last_run:
            return 'Sin corridas'
        if field_key == '_last_run_status':
            return {'passed': 'Aprobado', 'failed': 'Fallido', 'error': 'Error'}.get(last_run.get('status'), last_run.get('status'))
        return last_run.get('started_at') or 'Sin corridas'
    value = (related.get('spec') or {}).get(field_key)
    if isinstance(value, (list, dict)) or value in (None, ''):
        return None
    return str(value)


def resolve_table_field(field_key: Optional[str], record: Optional[dict]) -> Optional[dict]:
    """Valor real de un campo propio tipo Tabla (`TABLE` modo `field`, o la tabla que expande un `REPEAT`) --
    `{'headers': [...], 'rows': [...]}` o `None` si el registro no lo tiene (o no hay registro)."""
    if record is None or not field_key:
        return None
    value = (record.get('custom_fields') or {}).get(field_key)
    if isinstance(value, dict) and isinstance(value.get('headers'), list) and value['headers']:
        return value
    return None


def repeat_rows(field_key: Optional[str], record: Optional[dict]) -> Optional[List[list]]:
    """Filas reales para expandir un `REPEAT` -- `None` si no hay dato real todavía (el llamador cae a
    `element_data` simulado, igual que sin resolutor)."""
    table_value = resolve_table_field(field_key, record)
    return table_value.get('rows') if table_value else None


def related_rows(applies_to: Optional[str], record: Optional[dict]) -> Optional[List[dict]]:
    """Casos de prueba reales asociados a la Historia de usuario del registro (vía `core.story_coverage`,
    el mismo que ya usa la Matriz de pruebas) -- `None` si no aplica (ni `applies_to == 'user_story'`, ni hay
    registro) o la Historia no tiene Casos de prueba asociados todavía."""
    if applies_to != 'user_story' or not record:
        return None
    rows = core.story_coverage(record['id'])['rows']
    return rows or None


def resolve_listing_cell(column: dict, record: dict) -> Optional[str]:
    """Valor de UNA celda de una Tabla-listado. Una columna `source == 'manual'` puede declarar cualquiera de
    los 8 Tipos -- pero una celda de tabla es siempre texto plano, así que un valor de forma rica (Lista/
    Tabla/Imagen/Adjunto) se vuelca como JSON (trade-off explícito, aceptado para no restringir qué Tipo
    puede usarse en una columna)."""
    if column.get('source') == 'manual':
        field_type = column.get('field_type') or 'text'
        raw_value = (record.get('custom_fields') or {}).get(column.get('field_key'))
        value = rendering.validate_custom_value(raw_value, field_type)
        if value is None:
            value = column.get('example')
        if value is None:
            return None
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return resolve_field(column.get('field_key'), column.get('source'), record)


def listing_rows(columns: List[dict], applies_to: Optional[str], project_id: Optional[str]) -> List[list]:
    """Una fila por cada registro REAL del proyecto (todas las Historias de usuario o Casos de prueba, según
    `applies_to` del DISEÑO) -- a diferencia de `field`/`REPEAT`/`RELATED` (los datos de UN registro elegido,
    o de ejemplo), acá siempre son los datos reales del proyecto completo. Lista vacía si el proyecto no
    tiene registros, o si `applies_to`/`project_id` no dan para listar -- nunca `None` (no hay "sin dato
    real" posible acá, el llamador no tiene un respaldo de ejemplo que ofrecer en su lugar)."""
    table = PREVIEW_TABLE_BY_APPLIES_TO.get(applies_to)
    if not table or not project_id:
        return []
    records = core.list_project_items(table, project_id)
    return [[resolve_listing_cell(c, record) or '—' for c in columns] for record in records]
