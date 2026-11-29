"""Reading a dataset from an uploaded file (txt, csv, json) (CR-19), moved from the v1 `core` as it was."""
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

MAX_DATASET_ROWS = 20_000


MAX_DATASET_BYTES = 10_000_000


def parse_dataset_file(filename, content_bytes):
    """(columnas, filas) desde un .txt/.csv/.json subido. .txt: un valor por línea -> una sola columna «valor».
    .csv: primera fila son los encabezados. .json: una lista de objetos (sus claves son las columnas) o una lista
    de valores sueltos -> una sola columna «valor». Nunca interpreta tipos: todo queda como texto."""
    if len(content_bytes) > MAX_DATASET_BYTES:
        raise ValueError(f'El archivo supera el máximo de {MAX_DATASET_BYTES // 1_000_000} MB.')
    try:
        text = content_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('El archivo debe estar en texto UTF-8.')
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext == 'json':
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ValueError(f'El JSON no es válido: {exc}')
        if not isinstance(data, list) or not data:
            raise ValueError('El JSON debe ser una lista no vacía de objetos o de valores.')
        if isinstance(data[0], dict):
            columns = sorted({k for row in data for k in row if isinstance(row, dict)})
            if not columns:
                raise ValueError('Los objetos de la lista no tienen campos.')
            rows = [{c: str(row.get(c, '')) for c in columns} for row in data if isinstance(row, dict)]
        else:
            columns, rows = ['valor'], [{'valor': str(v)} for v in data]
    elif ext == 'csv':
        parsed = list(csv.reader(io.StringIO(text)))
        parsed = [row for row in parsed if row]
        if not parsed:
            raise ValueError('El CSV está vacío.')
        columns = [c.strip() for c in parsed[0]]
        if not any(columns):
            raise ValueError('La primera fila del CSV debe traer los nombres de columna.')
        rows = [{columns[i]: (row[i].strip() if i < len(row) else '') for i in range(len(columns))} for row in parsed[1:]]
    else:   # .txt u otra extensión de texto: un valor por línea
        values = [line.strip() for line in text.splitlines() if line.strip()]
        columns, rows = ['valor'], [{'valor': v} for v in values]
    if not rows:
        raise ValueError('El archivo no tiene filas de datos (más allá del encabezado, si aplica).')
    if len(rows) > MAX_DATASET_ROWS:
        raise ValueError(f'El archivo supera el máximo de {MAX_DATASET_ROWS} filas.')
    return columns, rows
