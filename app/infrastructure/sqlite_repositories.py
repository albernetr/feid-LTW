"""SQLite adapter for the domain's repository ports (`app/domain/ports.py`) — the only place in this package
that imports `core.py`. `categories`/`templates`/`regions`/`elements` have their OWN typed schema (real
columns, not `core.py`'s generic `(id, payload)` shape) — they're new, designed entities, so the columns
correspond to the domain model for real: `status`/`type`/`category_id`/`header_id`/etc. are actual typed SQL
columns, with `REFERENCES` documenting the relationships.

The `Element`/`ElementSlot` tree is NOT a JSON blob (it was, earlier in this same design -- reconsidered):
each `Element`+its `ElementSlot` (fused into one row, see `_ELEMENT_COLUMNS`) is its own row in `elements`,
linked by `parent_id` (NULL for a Region's direct children) and `region_id` (which Region's tree it belongs
to, even nested deep) -- real SQL columns a tool/query can inspect and filter directly (`WHERE kind='FIELD'`),
which also makes a future impact/binding query ("which elements reference field X") a plain `SELECT`, not a
full in-memory tree walk. `parent_id`/`region_id` exist ONLY as persistence plumbing -- neither `Element` nor
`ElementSlot` carries them in the domain layer; the nesting that used to be "free" (expressed by physical
JSON containment) now has to be explicit data, which is the real cost of this choice, paid once here.

`attributes` (on each `elements` row) and `templates.list_attributes`/`list_external_attributes` (`Attribute`'s
recursive `properties`/`metadata`) stay JSON text inside a column — genuinely variable/recursive shapes, not
relational rows.

`core._open()`/`core.DB` are reused for connection plumbing (WAL mode, timeout, "always closed") — this file
owns its own `CREATE TABLE`/`INSERT`/`SELECT`, it doesn't go through `core.save`/`core.get`/`list_items`/
`delete` for these three tables (those assume the generic 2-column shape). The Azure SQL backend does not
implement this schema yet — these repositories raise if it's enabled, rather than silently doing the wrong
thing (see `_ensure_domain_schema`).

Transitional note (explicit, user-approved tradeoff for the duration of the Plantillas/Reportería merge):
`entity_type` keeps its normal class-discriminator default (`'Category'`/`'Template'`) for anything created
fresh through this adapter. During the one-time migration of the existing `spec_templates`/`report_layouts`
rows, the migration script may instead set it to a legacy reference (e.g. `'spec_templates:<old id>'`) so the
still-unmigrated content (`body`/`header`/`body`/`footer`) can be found later — this adapter does not
interpret `entity_type` at all, it only stores whatever value the caller put there."""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
from typing import List, Optional

from .. import core
from ..domain.attribute import Attribute, AttributeType, ExternalAttribute, Metadata
from ..domain.category import Category, CategoryStatus
from feid_quality.modules.representation.domain.element import Element, ElementKind, ElementSlot
from ..domain.ports import CategoryRepository, RegionRepository
from feid_quality.modules.representation.domain.region import Region, RegionName
from ..domain.template import Template, TemplateStatus, TemplateType

_SCHEMA_READY = set()   # str(core.DB) ya inicializadas en este proceso -- mismo patrón que core._SEEDED_TEMPLATES_FOR


def _upsert_sql(table: str, columns: tuple) -> str:
    """INSERT ... ON CONFLICT(id) DO UPDATE -- nunca `INSERT OR REPLACE`: esa forma reemplaza la fila entera
    ante CUALQUIER violación UNIQUE de la sentencia (p. ej. `categories.code`), no solo la de `id` -- guardar
    una categoría nueva que por error reutiliza el `code` de otra la pisaría en silencio. Acá el upsert es
    estrictamente por `id`; un choque en cualquier otra columna `UNIQUE` (como `code`) sigue siendo un error
    real (`IntegrityError`), como corresponde."""
    placeholders = ','.join(['?'] * len(columns))
    updates = ','.join(f'{c}=excluded.{c}' for c in columns if c != 'id')
    return f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {updates}"


def _ensure_domain_schema() -> None:
    if core.azure_sql_backend.enabled():
        raise NotImplementedError(
            'El backend Azure SQL todavía no implementa el esquema tipado de categories/templates/regions -- '
            'pendiente, ver docs/design/plantillas-dominio.md.')
    core.initialize()
    key = str(core.DB)
    if key in _SCHEMA_READY:
        return
    with core._open() as con:
        con.execute('''CREATE TABLE IF NOT EXISTS categories (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            created_at TEXT,
            updated_at TEXT,
            version INTEGER NOT NULL DEFAULT 1,
            entity_type TEXT NOT NULL DEFAULT 'Category',
            status TEXT NOT NULL,
            project_id TEXT,
            is_builtin INTEGER NOT NULL DEFAULT 0,
            code TEXT UNIQUE
        )''')
        con.execute('''CREATE TABLE IF NOT EXISTS regions (
            id TEXT PRIMARY KEY,
            template_id TEXT NOT NULL REFERENCES templates(id),
            name TEXT NOT NULL,
            updated_at TEXT
        )''')
        con.execute('''CREATE TABLE IF NOT EXISTS elements (
            id TEXT PRIMARY KEY,
            region_id TEXT NOT NULL REFERENCES regions(id),
            parent_id TEXT REFERENCES elements(id),
            order_index INTEGER NOT NULL,
            kind TEXT NOT NULL,
            is_composite INTEGER NOT NULL DEFAULT 0,
            name TEXT,
            attributes TEXT NOT NULL DEFAULT '{}'
        )''')
        con.execute('CREATE INDEX IF NOT EXISTS idx_elements_region ON elements(region_id)')
        con.execute('CREATE INDEX IF NOT EXISTS idx_elements_parent ON elements(parent_id)')
        con.execute('''CREATE TABLE IF NOT EXISTS templates (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            created_at TEXT,
            updated_at TEXT,
            version INTEGER NOT NULL DEFAULT 1,
            entity_type TEXT NOT NULL DEFAULT 'Template',
            type TEXT NOT NULL,
            category_id TEXT NOT NULL REFERENCES categories(id),
            header_id TEXT REFERENCES regions(id),
            body_id TEXT NOT NULL REFERENCES regions(id),
            footer_id TEXT REFERENCES regions(id),
            status TEXT NOT NULL,
            project_id TEXT,
            is_builtin INTEGER NOT NULL DEFAULT 0,
            cloned_from TEXT,
            list_attributes TEXT NOT NULL DEFAULT '[]',
            list_external_attributes TEXT NOT NULL DEFAULT '[]'
        )''')
    _SCHEMA_READY.add(key)


def _iso(value: Optional[dt.datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _from_iso(value: Optional[str]) -> Optional[dt.datetime]:
    return dt.datetime.fromisoformat(value) if value else None


def _metadata_to_dict(meta: Metadata) -> dict:
    return {'name': meta.name, 'attribute_type': meta.attribute_type.value, 'value': meta.value}


def _dict_to_metadata(d: dict) -> Metadata:
    return Metadata(name=d['name'], attribute_type=AttributeType(d['attribute_type']), value=d.get('value'))


def _attribute_to_dict(attr: Attribute) -> dict:
    return {
        'id': attr.id, 'name': attr.name, 'description': attr.description,
        'created_at': _iso(attr.created_at), 'updated_at': _iso(attr.updated_at), 'version': attr.version,
        'entity_type': attr.entity_type, 'field_key': attr.field_key, 'attribute_type': attr.attribute_type.value,
        'length': attr.length, 'required': attr.required, 'allowed_values': attr.allowed_values,
        'item_type': attr.item_type.value if attr.item_type else None,
        'properties': [_attribute_to_dict(p) for p in attr.properties] if attr.properties else None,
        'metadata': [_metadata_to_dict(m) for m in attr.metadata],
    }


def _dict_to_attribute(d: dict) -> Attribute:
    return Attribute(
        id=d['id'], name=d['name'], description=d.get('description'),
        created_at=_from_iso(d.get('created_at')), updated_at=_from_iso(d.get('updated_at')),
        version=d.get('version', 1), entity_type=d.get('entity_type', 'Attribute'),
        field_key=d.get('field_key', ''), attribute_type=AttributeType(d.get('attribute_type', AttributeType.STRING.value)),
        length=d.get('length'), required=bool(d.get('required')), allowed_values=d.get('allowed_values'),
        item_type=AttributeType(d['item_type']) if d.get('item_type') else None,
        properties=[_dict_to_attribute(p) for p in d['properties']] if d.get('properties') else None,
        metadata=[_dict_to_metadata(m) for m in (d.get('metadata') or [])],
    )


def _external_attribute_to_dict(ext: ExternalAttribute) -> dict:
    return {'template_id': ext.template_id, 'attributes': [_attribute_to_dict(a) for a in ext.attributes]}


def _dict_to_external_attribute(d: dict) -> ExternalAttribute:
    return ExternalAttribute(template_id=d['template_id'],
                             attributes=[_dict_to_attribute(a) for a in (d.get('attributes') or [])])


# --- elements (Element + ElementSlot fusionados por fila -- relación 1 a 1, ver docs/design) ---------------
_ELEMENT_COLUMNS = ('id', 'region_id', 'parent_id', 'order_index', 'kind', 'is_composite', 'name', 'attributes')


def _flatten_slots(slots, region_id: str, parent_id: Optional[str], rows: list) -> None:
    for slot in slots:
        element = slot.element
        rows.append((element.id, region_id, parent_id, slot.order, element.kind.value,
                     int(slot.is_composite), slot.name, json.dumps(element.attributes, ensure_ascii=False)))
        _flatten_slots(element.children, region_id, element.id, rows)


def _group_rows_by_parent(rows: List[dict]) -> dict:
    groups: dict = {}
    for row in rows:
        groups.setdefault(row['parent_id'], []).append(row)
    return groups


def _slots_from_groups(groups: dict, parent_id: Optional[str]) -> List[ElementSlot]:
    children_rows = sorted(groups.get(parent_id, []), key=lambda r: r['order_index'])
    slots = []
    for row in children_rows:
        element = Element(id=row['id'], kind=ElementKind(row['kind']), attributes=json.loads(row['attributes']),
                          children=_slots_from_groups(groups, row['id']))
        slots.append(ElementSlot(order=row['order_index'], is_composite=bool(row['is_composite']),
                                 name=row['name'], element=element))
    return slots


# --- regions --------------------------------------------------------------------------------------------
# Region es propiedad de EXACTAMENTE un Template (`template_id`) -- Template la compone y la borra en
# cascada (ver SqliteTemplateRepository.save/delete abajo), sin ciclo de vida propio ni reuso entre Templates.
_REGION_COLUMNS = ('id', 'template_id', 'name', 'updated_at')


def _region_to_row(region: Region) -> tuple:
    return (region.id, region.template_id, region.name.value, core.now())


class SqliteRegionRepository:
    def get(self, region_id: str) -> Optional[Region]:
        _ensure_domain_schema()
        with core._open() as con:
            row = con.execute(f"SELECT {','.join(_REGION_COLUMNS)} FROM regions WHERE id=?", (region_id,)).fetchone()
            if row is None:
                return None
            element_rows = con.execute(
                f"SELECT {','.join(_ELEMENT_COLUMNS)} FROM elements WHERE region_id=?", (region_id,)).fetchall()
        rid, template_id, name, _updated_at = row
        groups = _group_rows_by_parent([dict(zip(_ELEMENT_COLUMNS, r)) for r in element_rows])
        return Region(id=rid, template_id=template_id, name=RegionName(name), children=_slots_from_groups(groups, None))

    def save(self, region: Region) -> Region:
        _ensure_domain_schema()
        rows = []
        _flatten_slots(region.children, region.id, None, rows)
        with core._open() as con:
            con.execute(_upsert_sql('regions', _REGION_COLUMNS), _region_to_row(region))
            # El árbol completo se reemplaza entero en cada guardado (borrar + reinsertar) -- son árboles
            # chicos, y evita tener que diferenciar a mano qué elemento cambió/se agregó/se quitó.
            con.execute('DELETE FROM elements WHERE region_id=?', (region.id,))
            if rows:
                con.executemany(
                    f"INSERT INTO elements ({','.join(_ELEMENT_COLUMNS)}) VALUES ({','.join(['?'] * len(_ELEMENT_COLUMNS))})",
                    rows)
        return region

    def delete(self, region_id: str) -> None:
        _ensure_domain_schema()
        with core._open() as con:
            con.execute('DELETE FROM elements WHERE region_id=?', (region_id,))
            con.execute('DELETE FROM regions WHERE id=?', (region_id,))


# --- categories -------------------------------------------------------------------------------------------
_CATEGORY_COLUMNS = ('id', 'name', 'description', 'created_at', 'updated_at', 'version', 'entity_type',
                    'status', 'project_id', 'is_builtin', 'code')


def _category_to_row(category: Category) -> tuple:
    return (category.id, category.name, category.description, _iso(category.created_at), core.now(),
           category.version, category.entity_type, category.status.value, category.project_id,
           int(category.is_builtin), category.code)


def _row_to_category(row: tuple) -> Category:
    d = dict(zip(_CATEGORY_COLUMNS, row))
    return Category(
        id=d['id'], name=d['name'], description=d['description'],
        created_at=_from_iso(d['created_at']), updated_at=_from_iso(d['updated_at']),
        version=d['version'], entity_type=d['entity_type'], status=CategoryStatus(d['status']),
        project_id=d['project_id'], is_builtin=bool(d['is_builtin']), code=d['code'],
    )


class SqliteCategoryRepository:
    def get(self, category_id: str) -> Optional[Category]:
        _ensure_domain_schema()
        with core._open() as con:
            row = con.execute(f"SELECT {','.join(_CATEGORY_COLUMNS)} FROM categories WHERE id=?", (category_id,)).fetchone()
        return _row_to_category(row) if row else None

    def get_by_code(self, code: str) -> Optional[Category]:
        """La referencia ESTABLE de una categoría del sistema (`code`, p. ej. `'category_user_story'`) --
        separada a propósito de `id` (que es opaco, ver docs/design/plantillas-dominio.md)."""
        _ensure_domain_schema()
        with core._open() as con:
            row = con.execute(f"SELECT {','.join(_CATEGORY_COLUMNS)} FROM categories WHERE code=?", (code,)).fetchone()
        return _row_to_category(row) if row else None

    def list(self) -> List[Category]:
        _ensure_domain_schema()
        with core._open() as con:
            rows = con.execute(f"SELECT {','.join(_CATEGORY_COLUMNS)} FROM categories ORDER BY rowid").fetchall()
        return [_row_to_category(r) for r in rows]

    def save(self, category: Category) -> Category:
        _ensure_domain_schema()
        with core._open() as con:
            con.execute(_upsert_sql('categories', _CATEGORY_COLUMNS), _category_to_row(category))
        return category

    def delete(self, category_id: str) -> None:
        _ensure_domain_schema()
        with core._open() as con:
            con.execute('DELETE FROM categories WHERE id=?', (category_id,))


# --- templates --------------------------------------------------------------------------------------------
_TEMPLATE_COLUMNS = ('id', 'name', 'description', 'created_at', 'updated_at', 'version', 'entity_type', 'type',
                    'category_id', 'header_id', 'body_id', 'footer_id', 'status', 'project_id', 'is_builtin',
                    'cloned_from', 'list_attributes', 'list_external_attributes')


def _template_to_row(template: Template) -> tuple:
    return (
        template.id, template.name, template.description, _iso(template.created_at), core.now(), template.version,
        template.entity_type, template.type.value, template.category.id,
        template.header.id if template.header else None, template.body.id,
        template.footer.id if template.footer else None, template.status.value, template.project_id,
        int(template.is_builtin), template.cloned_from,
        json.dumps([_attribute_to_dict(a) for a in template.list_attributes], ensure_ascii=False),
        json.dumps([_external_attribute_to_dict(r) for r in template.list_external_attributes], ensure_ascii=False),
    )


class SqliteTemplateRepository:
    def __init__(self, category_repository: CategoryRepository, region_repository: Optional[RegionRepository] = None):
        self._categories = category_repository
        self._regions = region_repository or SqliteRegionRepository()

    def _resolve_region(self, region_id: Optional[str], slot: str, template_name: str) -> Optional[Region]:
        if region_id is None:
            return None
        region = self._regions.get(region_id)
        if region is None:
            raise ValueError(f"La plantilla «{template_name}» referencia un {slot} inexistente ({region_id!r})")
        return region

    def _row_to_template(self, row: tuple) -> Template:
        d = dict(zip(_TEMPLATE_COLUMNS, row))
        category = self._categories.get(d['category_id'])
        if category is None:
            raise ValueError(f"La plantilla «{d.get('name')}» referencia una categoría inexistente ({d['category_id']!r})")
        body = self._resolve_region(d['body_id'], 'body', d['name'])
        if body is None:
            raise ValueError(f"La plantilla «{d.get('name')}» no tiene Cuerpo (body_id es nulo) -- body es obligatorio")
        return Template(
            id=d['id'], name=d['name'], description=d['description'],
            created_at=_from_iso(d['created_at']), updated_at=_from_iso(d['updated_at']),
            version=d['version'], entity_type=d['entity_type'],
            type=TemplateType(d['type']), category=category, body=body,
            header=self._resolve_region(d['header_id'], 'header', d['name']),
            footer=self._resolve_region(d['footer_id'], 'footer', d['name']),
            status=TemplateStatus(d['status']), project_id=d['project_id'], is_builtin=bool(d['is_builtin']),
            cloned_from=d['cloned_from'],
            list_attributes=[_dict_to_attribute(a) for a in json.loads(d['list_attributes'])],
            list_external_attributes=[_dict_to_external_attribute(r) for r in json.loads(d['list_external_attributes'])],
        )

    def get(self, template_id: str) -> Optional[Template]:
        _ensure_domain_schema()
        with core._open() as con:
            row = con.execute(f"SELECT {','.join(_TEMPLATE_COLUMNS)} FROM templates WHERE id=?", (template_id,)).fetchone()
        return self._row_to_template(row) if row else None

    def list(self, project_id: Optional[str] = None) -> List[Template]:
        _ensure_domain_schema()
        with core._open() as con:
            if project_id is None:
                rows = con.execute(f"SELECT {','.join(_TEMPLATE_COLUMNS)} FROM templates ORDER BY rowid").fetchall()
            else:
                rows = con.execute(f"SELECT {','.join(_TEMPLATE_COLUMNS)} FROM templates WHERE project_id=? ORDER BY rowid",
                                  (project_id,)).fetchall()
        return [self._row_to_template(r) for r in rows]

    def save(self, template: Template) -> Template:
        # Template COMPONE sus Regions (header/footer opcionales, body siempre) -- guardarlas acá, en
        # cascada, es lo que mantiene esa composición real en la base de datos: quien llama a este método
        # nunca tiene que acordarse de guardar las regiones por su cuenta. `region.template_id` se fuerza acá
        # (no se confía en que el caller lo haya puesto bien) para que siempre quede consistente con quién
        # la compone de verdad. Se guardan ANTES que la fila de template para que sus REFERENCES
        # (header_id/body_id/footer_id) apunten a filas que ya existen.
        if template.header is not None:
            self._regions.save(dataclasses.replace(template.header, template_id=template.id))
        self._regions.save(dataclasses.replace(template.body, template_id=template.id))
        if template.footer is not None:
            self._regions.save(dataclasses.replace(template.footer, template_id=template.id))
        _ensure_domain_schema()
        with core._open() as con:
            con.execute(_upsert_sql('templates', _TEMPLATE_COLUMNS), _template_to_row(template))
        return self.get(template.id)

    def delete(self, template_id: str) -> None:
        # Region es propiedad exclusiva de esta Template -- se borra en cascada con ella.
        template = self.get(template_id)
        _ensure_domain_schema()
        with core._open() as con:
            con.execute('DELETE FROM templates WHERE id=?', (template_id,))
        if template is not None:
            if template.header is not None:
                self._regions.delete(template.header.id)
            self._regions.delete(template.body.id)
            if template.footer is not None:
                self._regions.delete(template.footer.id)
