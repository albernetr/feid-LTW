"""How a template lays out its groups and fields in a grid (moved from the v1 `core` as it was)."""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlparse
from . import rendering


def _is_schema_key(template_id):
    """Schema keys are snake_case; v1 template ids are UUIDs (always with dashes)."""
    return bool(template_id) and '-' not in template_id


def template_top_level_groups(body):
    """Normaliza el PRIMER NIVEL de un `body` ya limpio a una lista de grupos — cada uno garantizado
    `{'id', 'kind': 'group', 'label', 'icon', 'children'}` — para que una página (Historia de usuario, Caso de
    prueba) pueda construir un riel de pestañas dinámico, una por grupo de primer nivel. Los campos sueltos de
    la raíz (una plantilla vieja, o cualquiera que no envuelva sus campos en secciones) se AGRUPAN consecutivos
    en un único grupo implícito «General» — no uno por campo — para que una plantilla totalmente plana siga
    viéndose como un solo panel, igual que el comportamiento de siempre; solo una plantilla que de verdad
    declara varias secciones (`kind: 'group'`) obtiene varias pestañas. Los grupos ANIDADOS (no de primer
    nivel) no se tocan: siguen siendo subtítulos visuales dentro de su pestaña, vía render_template_tree."""
    groups = []
    pending = []

    def flush():
        if pending:
            groups.append({'id': f'__implicit_{len(groups)}__', 'kind': 'group', 'label': 'General',
                           'icon': None, 'children': list(pending)})
            pending.clear()

    for node in (body or []):
        if not isinstance(node, dict):
            continue
        if node.get('kind') == 'group':
            flush()
            groups.append({'id': node.get('id'), 'kind': 'group', 'label': node.get('label') or 'Sección',
                           'icon': node.get('icon'), 'children': node.get('children') or []})
        elif node.get('kind') == 'field':
            pending.append(node)
    flush()
    return groups


def pair_rows(nodes):
    """Agrupa nodos HERMANOS consecutivos con `width == 'half'` de dos en dos (fila de 2 columnas); el resto,
    uno por fila — layout compartido por el documento EXPORTADO (spec_report._render_sections_html) y por el
    panel de Campos en vivo (pages/common.render_template_tree): el mismo `width` de un nodo decide lo mismo
    en los dos lugares, no son dos conceptos separados."""
    rows, i = [], 0
    while i < len(nodes):
        node = nodes[i]
        if node.get('width') == 'half' and i + 1 < len(nodes) and nodes[i + 1].get('width') == 'half':
            rows.append([node, nodes[i + 1]])
            i += 2
        else:
            rows.append([node])
            i += 1
    return rows


# The 12-column grid moved to the document engine (E5.3); the v1 keeps these names.
def node_col_span(node):
    return rendering.col_span(node)


def pack_grid_rows(nodes, columns=12):
    return rendering.pack_grid_rows(nodes, columns)


def _clean_custom_fields(custom_fields):
    """Valores de los campos custom definidos por la plantilla de entrada activa — el tipo con el que se
    editaron viaja implícito en la FORMA del valor (string/lista/tabla/referencia de archivo), nunca se vuelve a
    inferir de ninguna plantilla en particular al leer: si una plantilla distinta define esa misma field_key con
    otro tipo, el renderer que la lee es quien decide tratar una forma inesperada como vacía (ver spec_report.py
    y render_template_tree en pages/common.py) — nunca asume la forma, nunca revienta."""
    result = {}
    for key, value in (custom_fields or {}).items():
        key = (key or '').strip()
        if key:
            result[key] = value
    return result
