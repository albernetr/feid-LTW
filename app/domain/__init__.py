"""Capa de dominio (arquitectura hexagonal) — sin ninguna dependencia de infraestructura (sin NiceGUI, sin
core.py, sin sqlite). Ver docs/design/plantillas-dominio.md para el diseño completo.

`Element` (único, discriminado por `kind`) reemplaza a la jerarquía anterior `Node`/`StructuralNode`/
`Group`/`Container`/`Line`/`Repeat`/`Related`/`FieldNode`. `Source` (y el puerto `FieldCalculator`) queda
deliberadamente fuera de alcance -- `Element.attributes['source_data']` es la instrucción de origen, sin
resolver todavía, ver la nota de `Source` en el documento."""
from .attribute import Attribute, AttributeType, ExternalAttribute, Metadata
from .category import Category, CategoryStatus
from feid_quality.modules.representation.domain.element import Element, ElementKind, ElementSlot  # moved (E5.1)
from feid_quality.modules.representation.domain.element_schema import (AttributeSpec, ContainerDirection, ELEMENT_SCHEMA, ElementKindSchema, FieldType,
                             LineOrientation, RenderSpec, SemanticTag)
from .entity import Entity
from .ports import CategoryRepository, FieldCalculator, FieldValueValidator, RegionRepository, TemplateRepository
from feid_quality.modules.representation.domain.region import Region, RegionName
from .template import Template, TemplateStatus, TemplateType

__all__ = ['ELEMENT_SCHEMA', 'Attribute', 'AttributeSpec', 'AttributeType', 'Category', 'CategoryRepository',
          'CategoryStatus', 'ContainerDirection', 'Element', 'ElementKind', 'ElementKindSchema', 'ElementSlot',
          'Entity', 'ExternalAttribute', 'FieldCalculator', 'FieldType', 'FieldValueValidator', 'LineOrientation',
          'Metadata', 'Region', 'RegionName', 'RegionRepository', 'RenderSpec', 'SemanticTag', 'Template',
          'TemplateRepository', 'TemplateStatus', 'TemplateType']
