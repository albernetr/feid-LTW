"""Capa de dominio (arquitectura hexagonal) — sin ninguna dependencia de infraestructura (sin NiceGUI, sin
core.py, sin sqlite). Ver docs/design/plantillas-dominio.md para el diseño completo.

NOTA (transitoria): el código de acá avanzó antes que el documento -- `docs/design/plantillas-dominio.md`
todavía no refleja `Region`/`Node`/`StructuralNode`/`FieldNode` como aprobados en su tabla "Control de
revisión". Se actualiza ese documento después de revisar esta implementación. `Source` (y sus 6 subclases,
y el puerto `FieldCalculator`) queda deliberadamente fuera de esta ronda -- `FieldNode.source` es un
placeholder sin tipar hasta entonces."""
from .category import Category, CategoryStatus
from .entity import Entity
from .field_node import FieldNode, FieldType
from .node import Node
from .ports import CategoryRepository, ContentRenderer, FieldValueValidator, TemplateRepository
from .region import Region, RegionName
from .structural_node import (Container, ContainerDirection, Group, Line, LineOrientation, Related, Repeat,
                              SemanticTag, StructuralNode)
from .template import Template, TemplateStatus, TemplateType

__all__ = ['Category', 'CategoryRepository', 'CategoryStatus', 'Container', 'ContainerDirection',
           'ContentRenderer', 'Entity', 'FieldNode', 'FieldType', 'FieldValueValidator', 'Group', 'Line',
           'LineOrientation', 'Node', 'Region', 'RegionName', 'Related', 'Repeat', 'SemanticTag',
           'StructuralNode', 'Template', 'TemplateRepository', 'TemplateStatus', 'TemplateType']
