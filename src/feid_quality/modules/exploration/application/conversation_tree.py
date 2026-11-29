"""The map of paths of a bot (CR-15), moved from the v1 `core` as it was: merging an explored path into the tree and the
branches still pending."""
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


def _match_tree_child(node, step):
    for child in node['children']:
        if child['message'] == step['message'] and child.get('option') == step.get('option'):
            return child
    return None


def _merge_exploration_path(node, path):
    """Inserta/reusa, turno a turno, la secuencia `path` (lista de {message, option, bot_reply, options_offered},
    en orden desde el primer turno) dentro del árbol que cuelga de `node` — un turno ya presente (mismo mensaje y
    misma opción en el mismo punto) se reusa tal cual, conservando lo que ya colgaba de él (sus propios hijos,
    su `suite_id`); uno nuevo se agrega como hijo. Devuelve el nodo hoja donde terminó este camino — las ramas
    PENDIENTES en cualquier punto del árbol son, en cualquier momento, `options_offered` del nodo menos las
    opciones que ya tienen un hijo propio (no hace falta guardar un `explored` aparte: se deduce de los datos)."""
    current = node
    for step in path:
        child = _match_tree_child(current, step)
        if child is None:
            child = {'message': step['message'], 'option': step.get('option'), 'bot_reply': step.get('bot_reply') or '',
                      'options_offered': step.get('options_offered') or [], 'suite_id': None, 'children': []}
            current['children'].append(child)
        else:
            # la respuesta del bot a un mismo mensaje puede variar de una corrida a otra (no es determinístico) —
            # se actualiza con la más reciente, sin tocar lo que ya colgaba de este nodo.
            child['bot_reply'] = step.get('bot_reply') or child['bot_reply']
            child['options_offered'] = step.get('options_offered') or child['options_offered']
        current = child
    return current


def pending_branches(node):
    """[(camino_hasta_el_padre, opción_pendiente), ...] — todo punto de decisión del árbol, en cualquier
    profundidad, donde el bot ofreció una opción que ningún hijo tomó todavía. `camino_hasta_el_padre` es la
    lista de nodos desde la raíz (sin incluir la raíz) hasta (e incluyendo) el nodo cuya respuesta ofreció esas
    opciones — reproducir esos turnos tal cual, y mandar la opción pendiente, es cómo se arranca esa rama."""
    found = []

    def walk(current, path):
        taken = {child.get('option') for child in current['children']}
        for option in current.get('options_offered') or []:
            if option not in taken:
                found.append((path, option))
        for child in current['children']:
            walk(child, path + [child])
    walk(node, [])
    return found
