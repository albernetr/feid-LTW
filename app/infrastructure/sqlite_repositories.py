"""SQLite adapter for the domain's repository ports (`app/domain/ports.py`) — the only place in this package
that imports `core.py`. Pure persistence: translates a `Category`/`Template` to/from the plain-dict rows
`core.py`'s generic save/get/list_items/delete already knows how to store, nothing else.

Transitional note (explicit, user-approved tradeoff for the duration of the Plantillas/Reportería merge):
`entity_type` keeps its normal class-discriminator default (`'Category'`/`'Template'`) for anything created
fresh through this adapter. During the one-time migration of the existing `spec_templates`/`report_layouts`
rows, the migration script may instead set it to a legacy reference (e.g. `'spec_templates:<old id>'`) so the
still-unmigrated content (`body`/`header`/`body`/`footer`) can be found later — this adapter does not
interpret `entity_type` at all, it only stores whatever value the caller put there. Once that content is
migrated into the approved `Region`/`Node`/`Source` model, `entity_type` goes back to being a pure
discriminator and this note is removed."""
from __future__ import annotations

import datetime as dt
from typing import List, Optional

from .. import core
from ..domain.attribute import Attribute, AttributeType, ExternalAttribute, Metadata
from ..domain.category import Category, CategoryStatus
from ..domain.field_node import FieldNode, FieldType
from ..domain.node import Node
from ..domain.ports import CategoryRepository, RegionRepository
from ..domain.region import Region, RegionName
from ..domain.structural_node import Container, ContainerDirection, Group, Line, LineOrientation, Related, Repeat, SemanticTag, StructuralNode
from ..domain.template import Template, TemplateStatus, TemplateType

# Discriminador de Node (ver Node.kind en cada subclase concreta) -- la pieza que faltaba para poder
# reconstruir, al leer un dict, cuál subclase es cada nodo del árbol.
_NODE_CLASSES = {cls.kind: cls for cls in (Group, Container, Line, Repeat, Related, FieldNode)}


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


def _node_common_to_dict(node: Node) -> dict:
    return {'id': node.id, 'kind': node.kind, 'parent_id': node.parent_id, 'order': node.order,
           'label': node.label, 'width': node.width}


def _node_to_dict(node: Node) -> dict:
    d = _node_common_to_dict(node)
    if isinstance(node, StructuralNode):
        d['semantic_tag'] = node.semantic_tag.value if node.semantic_tag else None
        d['children'] = [_node_to_dict(c) for c in node.children]
        if isinstance(node, Group):
            d['as_tab'] = node.as_tab
        elif isinstance(node, Container):
            d['direction'] = node.direction.value
            d['background_color'] = node.background_color
            d['border'] = node.border
        elif isinstance(node, Line):
            d['orientation'] = node.orientation.value
            d['thickness'] = node.thickness
            d['color'] = node.color
        elif isinstance(node, Repeat):
            d['table_field_key'] = node.table_field_key
        elif isinstance(node, Related):
            d['related_entity_type'] = node.related_entity_type
    elif isinstance(node, FieldNode):
        if node.source is not None:
            raise NotImplementedError("Persistir el `source` de un FieldNode todavía no está soportado "
                                      "(Source sigue sin modelar) -- ver docs/design/plantillas-dominio.md")
        d['field_key'] = node.field_key
        d['field_type'] = node.field_type.value
        d['source'] = None
    return d


def _dict_to_node(d: dict) -> Node:
    cls = _NODE_CLASSES[d['kind']]
    common = dict(id=d['id'], parent_id=d.get('parent_id'), order=d.get('order', 0),
                 label=d.get('label', ''), width=d.get('width', 12))
    if issubclass(cls, StructuralNode):
        extra = dict(semantic_tag=SemanticTag(d['semantic_tag']) if d.get('semantic_tag') else None,
                    children=[_dict_to_node(c) for c in (d.get('children') or [])])
        if cls is Group:
            extra['as_tab'] = bool(d.get('as_tab'))
        elif cls is Container:
            extra['direction'] = ContainerDirection(d.get('direction', ContainerDirection.COLUMN.value))
            extra['background_color'] = d.get('background_color')
            extra['border'] = bool(d.get('border'))
        elif cls is Line:
            extra['orientation'] = LineOrientation(d.get('orientation', LineOrientation.HORIZONTAL.value))
            extra['thickness'] = d.get('thickness', 1)
            extra['color'] = d.get('color')
        elif cls is Repeat:
            extra['table_field_key'] = d.get('table_field_key', '')
        elif cls is Related:
            extra['related_entity_type'] = d.get('related_entity_type', '')
        return cls(**common, **extra)
    # FieldNode
    return cls(**common, field_key=d.get('field_key', ''),
              field_type=FieldType(d.get('field_type', FieldType.TEXT.value)), source=None)


def _region_to_dict(region: Region) -> dict:
    return {'id': region.id, 'name': region.name.value, 'root_nodes': [_node_to_dict(n) for n in region.root_nodes]}


def _dict_to_region(d: dict) -> Region:
    return Region(id=d['id'], name=RegionName(d['name']), root_nodes=[_dict_to_node(n) for n in (d.get('root_nodes') or [])])


class SqliteRegionRepository:
    _TABLE = 'regions'

    def get(self, region_id: str) -> Optional[Region]:
        row = core.get(self._TABLE, region_id)
        return _dict_to_region(row) if row else None

    def save(self, region: Region) -> Region:
        return _dict_to_region(core.save(self._TABLE, _region_to_dict(region)))

    def delete(self, region_id: str) -> None:
        core.delete(self._TABLE, region_id)


def _iso(value: Optional[dt.datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _from_iso(value: Optional[str]) -> Optional[dt.datetime]:
    return dt.datetime.fromisoformat(value) if value else None


def _category_to_row(category: Category) -> dict:
    return {
        'id': category.id,
        'name': category.name,
        'description': category.description,
        'created_at': _iso(category.created_at),
        'updated_at': _iso(category.updated_at),
        'version': category.version,
        'entity_type': category.entity_type,
        'status': category.status.value,
        'project_id': category.project_id,
        'is_builtin': category.is_builtin,
    }


def _row_to_category(row: dict) -> Category:
    return Category(
        id=row['id'], name=row['name'], description=row.get('description'),
        created_at=_from_iso(row.get('created_at')), updated_at=_from_iso(row.get('updated_at')),
        version=row.get('version', 1), entity_type=row.get('entity_type', 'Category'),
        status=CategoryStatus(row.get('status', CategoryStatus.DRAFT.value)),
        project_id=row.get('project_id'), is_builtin=bool(row.get('is_builtin')),
    )


class SqliteCategoryRepository:
    _TABLE = 'categories'

    def get(self, category_id: str) -> Optional[Category]:
        row = core.get(self._TABLE, category_id)
        return _row_to_category(row) if row else None

    def list(self) -> List[Category]:
        return [_row_to_category(row) for row in core.list_items(self._TABLE)]

    def save(self, category: Category) -> Category:
        return _row_to_category(core.save(self._TABLE, _category_to_row(category)))

    def delete(self, category_id: str) -> None:
        core.delete(self._TABLE, category_id)


def _template_to_row(template: Template) -> dict:
    return {
        'id': template.id,
        'name': template.name,
        'description': template.description,
        'created_at': _iso(template.created_at),
        'updated_at': _iso(template.updated_at),
        'version': template.version,
        'entity_type': template.entity_type,
        'type': template.type.value,
        'category_id': template.category.id,
        'header_id': template.header.id,
        'body_id': template.body.id,
        'footer_id': template.footer.id,
        'status': template.status.value,
        'project_id': template.project_id,
        'is_builtin': template.is_builtin,
        'cloned_from': template.cloned_from,
        'list_attributes': [_attribute_to_dict(a) for a in template.list_attributes],
        'list_external_attributes': [_external_attribute_to_dict(r) for r in template.list_external_attributes],
    }


class SqliteTemplateRepository:
    _TABLE = 'templates'

    def __init__(self, category_repository: CategoryRepository, region_repository: Optional[RegionRepository] = None):
        self._categories = category_repository
        self._regions = region_repository or SqliteRegionRepository()

    def _resolve_region(self, region_id: str, slot: str, template_name: str) -> Region:
        region = self._regions.get(region_id)
        if region is None:
            raise ValueError(f"La plantilla «{template_name}» referencia un {slot} inexistente ({region_id!r})")
        return region

    def _row_to_template(self, row: dict) -> Template:
        category = self._categories.get(row['category_id'])
        if category is None:
            raise ValueError(f"La plantilla «{row.get('name')}» referencia una categoría inexistente ({row['category_id']!r})")
        return Template(
            id=row['id'], name=row['name'], description=row.get('description'),
            created_at=_from_iso(row.get('created_at')), updated_at=_from_iso(row.get('updated_at')),
            version=row.get('version', 1), entity_type=row.get('entity_type', 'Template'),
            type=TemplateType(row['type']), category=category,
            header=self._resolve_region(row['header_id'], 'header', row['name']),
            body=self._resolve_region(row['body_id'], 'body', row['name']),
            footer=self._resolve_region(row['footer_id'], 'footer', row['name']),
            status=TemplateStatus(row.get('status', TemplateStatus.DRAFT.value)),
            project_id=row.get('project_id'), is_builtin=bool(row.get('is_builtin')),
            cloned_from=row.get('cloned_from'),
            list_attributes=[_dict_to_attribute(a) for a in (row.get('list_attributes') or [])],
            list_external_attributes=[_dict_to_external_attribute(r) for r in (row.get('list_external_attributes') or [])],
        )

    def get(self, template_id: str) -> Optional[Template]:
        row = core.get(self._TABLE, template_id)
        return self._row_to_template(row) if row else None

    def list(self, project_id: Optional[str] = None) -> List[Template]:
        return [self._row_to_template(row) for row in core.list_project_items(self._TABLE, project_id)]

    def save(self, template: Template) -> Template:
        # Template COMPONE sus 3 regiones (ver docs/design/plantillas-dominio.md) -- guardarlas acá, en
        # cascada, es lo que mantiene esa composición real en la base de datos: quien llama a este método
        # nunca tiene que acordarse de guardar las regiones por su cuenta.
        self._regions.save(template.header)
        self._regions.save(template.body)
        self._regions.save(template.footer)
        return self._row_to_template(core.save(self._TABLE, _template_to_row(template)))

    def delete(self, template_id: str) -> None:
        template = self.get(template_id)
        core.delete(self._TABLE, template_id)
        if template is not None:
            self._regions.delete(template.header.id)
            self._regions.delete(template.body.id)
            self._regions.delete(template.footer.id)
