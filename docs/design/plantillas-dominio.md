# Plantillas unificadas — modelo de dominio

## Control de revisión

| Elemento | Estado |
|---|---|
| `Entity` | ✅ Aprobado |
| `Template` | ✅ Aprobado |
| `Category` | ✅ Aprobado |
| `TemplateType` | ✅ Aprobado |
| `TemplateStatus` | ✅ Aprobado |
| `CategoryStatus` | ✅ Aprobado |
| `Region` | ⏳ Pendiente de revisión |
| `Node` | ⏳ Pendiente de revisión |
| `StructuralNode` (+ `Group`/`Container`/`Line`/`Repeat`/`Related`) | ⏳ Pendiente de revisión |
| `FieldNode` | ⏳ Pendiente de revisión -- `source` es un placeholder sin tipar hasta que `Source` se revise |
| `Source` (+ sus 6 subclases) | ⏳ Pendiente de revisión |
| `FieldType` | ⏳ Pendiente de revisión |
| `ContainerDirection` | ⏳ Pendiente de revisión |
| `LineOrientation` | ⏳ Pendiente de revisión |
| `RegionName` | ⏳ Pendiente de revisión |
| `SemanticTag` | ⏳ Pendiente de revisión |
| `Attribute` | ✅ Aprobado |
| `AttributeType` | ✅ Aprobado |
| `Metadata` | ⏳ Pendiente de revisión |
| `ExternalAttribute` | ⏳ Pendiente de revisión |
| `CategoryRepository` (puerto) | ✅ Aprobado |
| `RegionRepository` (puerto) | ⏳ Pendiente de revisión |
| `TemplateRepository` (puerto) | ✅ Aprobado |
| `FieldCalculator`/`FieldValueValidator`/`ContentRenderer` (puertos) | ⏳ Pendiente de revisión |

## Diagrama de clases

```mermaid
classDiagram
    class Entity {
      <<abstract>>
      +id
      +name
      +description
      +createdAt
      +updatedAt
      +version : int
      +entityType : string
    }
    class Category {
      +status : CategoryStatus
      +projectId
      +isBuiltin : bool
    }
    class Template {
      +type : TemplateType
      +status : TemplateStatus
      +projectId
      +isBuiltin : bool
      +clonedFrom
    }
    class Attribute {
      +fieldKey
      +attributeType : AttributeType
      +length
      +required : bool
      +allowedValues
      +itemType : AttributeType
    }
    class Metadata {
      +name
      +attributeType : AttributeType
      +value
    }
    class ExternalAttribute {
      +templateId
      +attributes : List~Attribute~
    }
    class Region {
      +id
      +name : RegionName
    }
    class Node {
      <<abstract>>
      +id
      +parentId
      +order
      +label
      +width
    }
    class StructuralNode {
      <<abstract>>
      +semanticTag : SemanticTag
    }
    class Group {
      +asTab : bool
    }
    class Container {
      +direction : ContainerDirection
      +backgroundColor
      +border
    }
    class Line {
      +orientation : LineOrientation
      +thickness
      +color
    }
    class Repeat {
      +tableFieldKey
    }
    class Related
    class FieldNode {
      +fieldKey
      +fieldType : FieldType
    }
    class Source {
      <<abstract>>
    }
    class InputSource
    class FixedSource
    class CustomSource {
      +associatedTemplateId
    }
    class ComputedSource {
      +computation
      +parameters
    }
    class RelatedSource {
      +relatedFieldKey
    }
    class ManualSource {
      +exampleValue
    }

    Entity <|-- Category
    Entity <|-- Template
    Entity <|-- Attribute

    Category "1" --> "0..*" Template : classifies
    Template "1" *-- "1" Region : header
    Template "1" *-- "1" Region : body
    Template "1" *-- "1" Region : footer
    Template "1" *-- "0..*" Attribute : listAttributes
    Template "1" *-- "0..*" ExternalAttribute : listExternalAttributes
    Attribute "0..1" *-- "0..*" Attribute : properties (recursivo)
    Attribute "1" *-- "0..*" Metadata : metadata
    ExternalAttribute ..> Template : references (templateId)
    ExternalAttribute "1" *-- "0..*" Attribute : attributes
    Region "1" *-- "0..*" Node : composes (roots)
    StructuralNode "1" *-- "0..*" Node : composes (children)
    FieldNode "1" *-- "1" Source : composes

    Node <|-- StructuralNode
    Node <|-- FieldNode
    StructuralNode <|-- Group
    StructuralNode <|-- Container
    StructuralNode <|-- Line
    StructuralNode <|-- Repeat
    StructuralNode <|-- Related

    Source <|-- InputSource
    Source <|-- FixedSource
    Source <|-- CustomSource
    Source <|-- ComputedSource
    Source <|-- RelatedSource
    Source <|-- ManualSource

    CustomSource ..> Template : references
```

## Diccionario de datos

### `Entity` (abstracta — raíz común)
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `id` | Identifier | Identificador único | `"tpl_8f3a"` | |
| `name` | string | Nombre visible | `"Historia de usuario — Negocio"` | |
| `description` | string (opcional) | Descripción libre | `"Plantilla para HUs de valor de negocio"` | |
| `createdAt` | timestamp | Fecha de creación | `2026-11-24T10:00:00Z` | |
| `updatedAt` | timestamp | Fecha de última modificación | `2026-11-24T12:30:00Z` | |
| `version` | int | Se incrementa en cada guardado | `1`, `2`, `3` | útil para migraciones futuras de `regions`/`Node` |
| `entityType` | string | Clasificador técnico de qué CLASE es esta instancia (discriminador, nada de negocio) | `"Template"`, `"Category"` | Cada subclase sobreescribe su valor por defecto |

### `Category` (extiende `Entity`)
Una instancia por cada "sección" de negocio (Historia de usuario, Caso de prueba, Suite, Caso ejecutable,
Evidencia, Matriz de trazabilidad, ...). Es el punto de extensión real del modelo: agregar una sección de
negocio nueva (para cualquier otro dominio, no solo LTW) es una fila nueva acá, no una clase nueva.

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `status` | `CategoryStatus` | Estado de ciclo de vida | `DRAFT`, `ACTIVE`, `ARCHIVED` | misma semántica que `TemplateStatus`, enum propia para no acoplar ambas entidades |
| `projectId` | Identifier (opcional) | Alcance | `null`, `"prj_01"` | solo puede ser `null` si la categoría está en la biblioteca global; si no, debe tener un proyecto asociado — misma invariante que `Template.projectId` |
| `isBuiltin` | bool | Si es "Del sistema" | `true` | nunca editable — mismo patrón que `Template.isBuiltin` |

### `Template` (extiende `Entity`)
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `type` | `TemplateType` | Rol de la plantilla | `INPUT`, `OUTPUT`, `MIXED` | validación contra qué `type` es válido para cada `category` -- pendiente |
| `status` | `TemplateStatus` | Estado de ciclo de vida | `DRAFT`, `ACTIVE`, `ARCHIVED` | `ARCHIVED` deja de ofrecerse para uso nuevo, pero sigue válida para lo que ya la usa -- reemplaza el bloqueo actual de "no se puede eliminar si hay uso" |
| `category` | `Category` (asociación) | Sección de negocio a la que pertenece | `Category("Historia de usuario")` | muchas `Template` comparten la misma `Category` |
| `projectId` | Identifier (opcional) | Alcance | `null`, `"prj_01"` | solo puede ser `null` si la plantilla está en la biblioteca global; si no, debe tener un proyecto asociado |
| `isBuiltin` | bool | Si es "Del sistema" | `true` | nunca editable |
| `clonedFrom` | referencia opcional a `Template` | Linaje de adoptar/promover | | |
| `header` | `Region` (composición) | Encabezado | — | tres campos fijos (no una lista): "dos bodys" es imposible por construcción |
| `body` | `Region` (composición) | Cuerpo | — | |
| `footer` | `Region` (composición) | Pie de página | — | |
| `listAttributes` | `List<Attribute>` (composición) | Campos propios que ESTA Template declara | — | solo tiene sentido llenarla para `INPUT`/`MIXED`; reemplaza a `core.custom_field_catalog` |
| `listExternalAttributes` | `List<ExternalAttribute>` (composición) | Attributes traídos de OTRAS Templates, agrupados por Template de origen | — | generaliza `linked_story_fields` (hoy solo Historia de usuario → Caso de prueba) a cualquier par de Templates |

### `Region`
NO extiende `Node` (a propósito): una Región es siempre la raíz, nunca un hijo de otra cosa — no tiene
padre, no compite por posición con nada, no tiene ancho. Heredar de `Node` le pegaría tres propiedades
(`parentId`/`order`/`width`) que no significan nada acá. Es su propia clase, sin ancestro.

`Template` la referencia con tres campos fijos (`header`/`body`/`footer`), nunca una lista — así "dos
`body`" es imposible por construcción, en vez de algo que haya que validar.

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `id` | Identifier | Identificador | | |
| `name` | `RegionName` | Clave de la región | `HEADER`, `BODY`, `FOOTER` | una `Template` de tipo `INPUT` normalmente solo usa `BODY` |
| `rootNodes` | `List<Node>` (composición) | Nodos raíz de esta región | — | |

### `Node` (abstracta)
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `id` | Identifier | Identificador | | |
| `parentId` | referencia opcional a otro `Node` | Nodo padre | `null` (si es raíz) | |
| `order` | entero | Posición entre hermanos | `0`, `1`, `2` | |
| `label` | string | Etiqueta visible, desacoplada de `fieldKey` | `"Prioridad"` | |
| `width` | entero (1-12) | Ancho tipo grilla (`colSpan`) | `12` (completo), `6` (mitad) | |

### `StructuralNode` (abstracta, extiende `Node`)
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `children` | `List<Node>` (composición, recursiva) | Nodos hijos | — | |
| `semanticTag` | `SemanticTag` (opcional) | Qué etiqueta HTML5 toma al exportar | `NAV`, `ASIDE`, `MAIN` | "subregiones" (barra de menú, panel lateral, panel central) salen gratis anidando `StructuralNode` con `semanticTag`, sin necesitar una clase `Subregion` aparte |

Otras subclases de `StructuralNode` (compactas, todavía sin sección propia — `Container` ya tiene la suya, más abajo):

| Subclase | Atributos propios | Ejemplos |
|---|---|---|
| `Group` | `asTab: bool` | `true` = aparece como pestaña propia en el visor |
| `Line` | `orientation: LineOrientation`, `thickness`, `color` | `orientation`: `HORIZONTAL`, `VERTICAL` |
| `Repeat` | `tableFieldKey` | `"risk_matrix"` |
| `Related` | `relatedEntityType: string` | `"Caso de prueba"` (desde una Historia de usuario) — pendiente: a qué apunta exactamente sin `EntityType`, ver abajo |

### `Container` (extiende `StructuralNode`)
El contenedor en fila/columna (estilo CSS flex) — el bloque más usado del árbol visual, para organizar
contenido DENTRO de una `Region` (no la `Region` misma — se evaluó y se descartó, ver la nota en `Region`
arriba: una `Region` no tiene padre/orden/ancho, no debe heredar de `Node`/`StructuralNode`/`Container`).

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `direction` | `ContainerDirection` | Hijos en fila o columna | `ROW`, `COLUMN` | |
| `backgroundColor` | string (opcional) | Color de fondo | `"#f3f4f6"` | útil para una banda de encabezado con color |
| `border` | bool | Si dibuja borde | `true` | |

(hereda de `StructuralNode`: `children`, `semanticTag`)

### `FieldNode` (extiende `Node`)
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `fieldKey` | string | Clave del campo | `"priority"`, `"risk_level"` | |
| `fieldType` | `FieldType` | Forma del valor | `TEXT`, `TABLE`, `RADIO` | |
| `source` | `Source` (composición) | De dónde sale el valor | — | |

### `Source` (abstracta)
| Subclase | Atributos propios | Ejemplos / Notas |
|---|---|---|
| `InputSource` | — | lo tipea la persona que llena el registro |
| `FixedSource` | — | uno de los campos fijos conocidos de ese `entityType` — catálogo pendiente, sin `EntityType` no tiene dónde vivir todavía |
| `CustomSource` | `associatedTemplateId` | campo propio declarado por otra `Template` de tipo `INPUT` |
| `ComputedSource` | `computation`, `parameters: Map` | `computation`: `"successRate"`; `parameters`: `{"days": 14}` |
| `RelatedSource` | `relatedEntityType: string`, `relatedFieldKey` | `relatedEntityType`: `"Historia de usuario"` |
| `ManualSource` | `exampleValue` | valor de ejemplo, forma validada por `fieldType` |

### `Attribute` (extiende `Entity`)
Un campo definido por el usuario — propio de una `Template` (`listAttributes`) o referenciado desde otra
(`ExternalAttribute`). Separa la forma del dato (acá) de cómo se ve (`FieldNode`, que solo referencia un
`Attribute` por `fieldKey`, nunca repite su tipo).

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `fieldKey` | string | Clave estable del campo | `"business_value"` | única dentro de su `Template` |
| `attributeType` | `AttributeType` | Tipo primitivo universal | `STRING`, `ARRAY` | nunca una elección de presentación (eso es de `FieldNode`) |
| `length` | int (opcional) | Largo máximo | `255` | solo aplica según `attributeType` (ej. `STRING`) |
| `required` | bool | Si el valor es obligatorio | `true` | |
| `allowedValues` | `List<string>` (opcional) | Conjunto cerrado de valores válidos | `["Alta","Media","Baja"]` | |
| `itemType` | `AttributeType` (opcional) | De qué tipo es cada elemento | `DICTIONARY` | solo aplica si `attributeType == ARRAY` |
| `properties` | `List<Attribute>` (opcional, recursivo) | Claves propias | — | solo aplica si `attributeType == DICTIONARY` (o `ARRAY` de `DICTIONARY`) — ej. una dirección (`DICTIONARY`) o una tabla (`ARRAY` de `DICTIONARY`) |
| `metadata` | `List<Metadata>` (composición) | Info descriptiva libre | — | |

### `Metadata`
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `name` | string | Clave de la metadata | `"unit"` | |
| `attributeType` | `AttributeType` | Tipo de su valor | `STRING` | |
| `value` | según `attributeType` | Valor | `"kg"` | |

### `ExternalAttribute`
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `templateId` | referencia a `Template` | De qué Template vienen estos campos | | |
| `attributes` | `List<Attribute>` | Los `Attribute`s traídos de esa Template | | generaliza `linked_story_fields` (hoy solo Historia de usuario → Caso de prueba) a cualquier par de Templates |

## Enumeraciones

### `TemplateType`
| Valor | Descripción |
|---|---|
| `INPUT` | La persona llena los valores |
| `OUTPUT` | Los valores se leen/calculan de datos reales |
| `MIXED` | Conviven nodos `InputSource` y de otros orígenes en el mismo árbol |

### `FieldType`
| Valor | Descripción |
|---|---|
| `TEXT` | Texto corto |
| `LONG_TEXT` | Texto largo |
| `LIST` | Viñetas simples |
| `CHECK` | Checklist |
| `TABLE` | Tabla |
| `IMAGE` | Imagen |
| `ATTACHMENT` | Adjunto |
| `RADIO` | Selección única, opciones fijas |

### `TemplateStatus`
| Valor | Descripción |
|---|---|
| `DRAFT` | En edición, no se ofrece todavía para uso nuevo |
| `ACTIVE` | Uso normal |
| `ARCHIVED` | Retirada para uso nuevo, pero sigue válida para lo que ya la usa |

### `CategoryStatus`
| Valor | Descripción |
|---|---|
| `DRAFT` | En edición, no se ofrece todavía para uso nuevo |
| `ACTIVE` | Uso normal |
| `ARCHIVED` | Retirada para uso nuevo, pero sigue válida para lo que ya la usa |

### `AttributeType`
Conjunto fijo y universal — el mismo que ya ofrece cualquier lenguaje/base de datos, sin nada de presentación.

| Valor | Descripción |
|---|---|
| `STRING` | Texto |
| `INTEGER` | Entero |
| `DECIMAL` | Número con decimales |
| `BOOLEAN` | Verdadero/falso |
| `DATE` | Fecha (sin hora) |
| `TIME` | Hora (sin fecha) |
| `DATETIME` | Fecha y hora |
| `ARRAY` | Colección homogénea con `itemType` declarado (ej. una tabla: `ARRAY` de `DICTIONARY`) |
| `LIST` | Lista simple de valores sueltos, sin `itemType` (ej. viñetas) |
| `DICTIONARY` | Una ocurrencia con forma fija (`properties`), ej. una dirección |
| `FILE` | Adjunto/imagen |
| `JSON` | Catch-all sin estructura declarada |

### `ContainerDirection`
| Valor | Descripción |
|---|---|
| `ROW` | Hijos en fila |
| `COLUMN` | Hijos en columna |

### `LineOrientation`
| Valor | Descripción |
|---|---|
| `HORIZONTAL` | Línea horizontal |
| `VERTICAL` | Línea vertical |

### `RegionName`
| Valor | Descripción |
|---|---|
| `HEADER` | Encabezado |
| `BODY` | Cuerpo |
| `FOOTER` | Pie de página |

### `SemanticTag`
Etiquetas de sección de HTML5 — qué elemento semántico toma un `StructuralNode` al exportar.

| Valor | Descripción |
|---|---|
| `HEADER` | Cabecera de una sección (no confundir con `RegionName.HEADER`, que es de paginación) |
| `NAV` | Barra de menú/navegación |
| `ASIDE` | Panel lateral |
| `MAIN` | Panel central/contenido principal |
| `SECTION` | Sección genérica |
| `ARTICLE` | Bloque de contenido autocontenido |
| `FOOTER` | Pie de una sección |

## Puertos (interfaces)

| Puerto | Firma (conceptual) |
|---|---|
| `CategoryRepository` | save / get / list / delete `Category` |
| `RegionRepository` | save / get / delete `Region` -- `TemplateRepository` guarda/borra sus 3 Regions en cascada, nunca hace falta llamarlo aparte |
| `TemplateRepository` | save / get / list(`projectId`) / delete `Template` |
| `FieldCalculator` | `compute(source: ComputedSource, record) -> Content` |
| `FieldValueValidator` | `validate(value, fieldType) -> Content \| null` |
| `ContentRenderer` | `render(value, fieldType) -> Blocks` |
