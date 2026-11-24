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
| `Region` | ✅ Aprobado |
| `Element` | ✅ Aprobado -- reemplaza a `Node`/`StructuralNode`/`Group`/`Container`/`Line`/`Repeat`/`Related`/`FieldNode`: una sola clase (`id`+`kind`+`attributes`+`children`), igual que `Element` en el DOM |
| `ElementSchema` (+ `AttributeSpec`/`RenderSpec`) | ✅ Aprobado -- el "content model" por `kind`: valida, informa el panel de propiedades y dirige el render, todo desde el mismo registro |
| `ElementSlot` | ✅ Aprobado -- la posición de un `Element` dentro de su padre, separada de qué es el `Element` |
| `ElementKind` | ✅ Aprobado -- el discriminador de `Element`, equivalente a `tagName` |
| `Source` | ⏳ Pendiente de revisión -- fuera de alcance a propósito: es `attributes.sourceData` de cualquier `Element` que lo declare, su resolución es trabajo de un componente externo a este modelo |
| `FieldType` | ⏳ Pendiente de revisión |
| `ContainerDirection` | ⏳ Pendiente de revisión |
| `LineOrientation` | ⏳ Pendiente de revisión |
| `RegionName` | ✅ Aprobado |
| `SemanticTag` | ✅ Aprobado |
| `Attribute` | ✅ Aprobado |
| `AttributeType` | ✅ Aprobado |
| `Metadata` | ⏳ Pendiente de revisión |
| `ExternalAttribute` | ⏳ Pendiente de revisión |
| `CategoryRepository` (puerto) | ✅ Aprobado |
| `RegionRepository` (puerto) | ⏳ Pendiente de revisión |
| `TemplateRepository` (puerto) | ✅ Aprobado |
| `FieldCalculator`/`FieldValueValidator` (puertos) | ⏳ Pendiente de revisión -- `ContentRenderer` se eliminó: ese trabajo ya lo hace `ElementSchema.RenderSpec` |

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
      +code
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
      +templateId
      +name : RegionName
    }
    class Element {
      +id
      +kind : string
      +attributes : Map
    }
    class ElementSlot {
      +order : int
      +isComposite : bool
      +name
    }
    Entity <|-- Category
    Entity <|-- Template
    Entity <|-- Attribute

    Category "1" --> "0..*" Template : classifies
    Template "1" *-- "0..1" Region : header
    Template "1" *-- "1" Region : body
    Template "1" *-- "0..1" Region : footer
    Template "1" *-- "0..*" Attribute : listAttributes
    Template "1" *-- "0..*" ExternalAttribute : listExternalAttributes
    Attribute "0..1" *-- "0..*" Attribute : properties (recursivo)
    Attribute "1" *-- "0..*" Metadata : metadata
    ExternalAttribute ..> Template : references (templateId)
    ExternalAttribute "1" *-- "0..*" Attribute : attributes
    Region "1" *-- "0..*" ElementSlot : composes (children)
    Element "1" *-- "0..*" ElementSlot : composes (children, recursivo)
    ElementSlot "1" *-- "1" Element : element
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
| `version` | int | Se incrementa en cada guardado | `1`, `2`, `3` | útil para migraciones futuras de `regions`/`Element` |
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
| `code` | string (opcional) | Clave de negocio ESTABLE, para que el código busque una categoría del sistema sin depender de su `id` | `"category_user_story"` | `null` para una categoría creada por un usuario (nada la busca por una clave fija); `id` sigue siendo opaco (nunca un nombre/slug) -- separar las dos cosas es lo que evita que "identidad" y "cómo la referencio en código" terminen siendo el mismo campo |

### `Template` (extiende `Entity`)
| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `type` | `TemplateType` | Rol de la plantilla | `INPUT`, `OUTPUT`, `MIXED` | validación contra qué `type` es válido para cada `category` -- pendiente |
| `status` | `TemplateStatus` | Estado de ciclo de vida | `DRAFT`, `ACTIVE`, `ARCHIVED` | `ARCHIVED` deja de ofrecerse para uso nuevo, pero sigue válida para lo que ya la usa -- reemplaza el bloqueo actual de "no se puede eliminar si hay uso" |
| `category` | `Category` (asociación) | Sección de negocio a la que pertenece | `Category("Historia de usuario")` | muchas `Template` comparten la misma `Category` |
| `projectId` | Identifier (opcional) | Alcance | `null`, `"prj_01"` | solo puede ser `null` si la plantilla está en la biblioteca global; si no, debe tener un proyecto asociado |
| `isBuiltin` | bool | Si es "Del sistema" | `true` | nunca editable |
| `clonedFrom` | referencia opcional a `Template` | Linaje de adoptar/promover | | |
| `header` | `Region` (composición, opcional) | Encabezado | `null` si la Template genuinamente no tiene | tres campos fijos (no una lista): "dos bodys" es imposible por construcción |
| `body` | `Region` (composición, obligatoria) | Cuerpo | — | toda Template necesita Cuerpo, nunca es `null` |
| `footer` | `Region` (composición, opcional) | Pie de página | `null` si la Template genuinamente no tiene | |
| `listAttributes` | `List<Attribute>` (composición) | Campos propios que ESTA Template declara | — | solo tiene sentido llenarla para `INPUT`/`MIXED`; reemplaza a `core.custom_field_catalog` |
| `listExternalAttributes` | `List<ExternalAttribute>` (composición) | Attributes traídos de OTRAS Templates, agrupados por Template de origen | — | generaliza `linked_story_fields` (hoy solo Historia de usuario → Caso de prueba) a cualquier par de Templates |

### `Region`
NO extiende `Element` (a propósito): una Región es siempre la raíz, nunca un hijo de otra cosa — no tiene
padre, no compite por posición con nada, no tiene ancho. Es su propia clase, sin ancestro.

Pertenece a EXACTAMENTE una `Template` (`templateId`) -- es composición real, no una entidad con ciclo de
vida propio (se evaluó lo contrario -- Region referenciada/reusable como `Category`, con `projectId` -- y se
descartó: una Region sin saber de qué Template es hace casi imposible ubicarla mirando solo su fila). Por
eso `Template` la guarda y la borra en cascada; `Template` la referencia con tres campos fijos
(`header`/`body`/`footer`), nunca una lista — así "dos `body`" es imposible por construcción.

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `id` | Identifier | Identificador opaco | | nunca un compuesto tipo `"<templateId>:header"` -- eso mezclaba identidad con una referencia de negocio |
| `templateId` | referencia a `Template` | De qué Template es esta Region | | nunca `null`; permite saber a quién pertenece mirando solo la fila de `regions`, sin tener que buscarla desde `templates` |
| `name` | `RegionName` | Qué rol cumple dentro de esa Template | `HEADER`, `BODY`, `FOOTER` | una `Template` de tipo `INPUT` normalmente solo usa `BODY` |
| `children` | `List<ElementSlot>` (composición) | Elementos raíz de esta región, cada uno con su posición | — | mismo nombre de campo que usa `Element` para los suyos (ver abajo) — un solo vocabulario en todo el árbol, como `Document.childNodes` en el DOM |

### `Element`
La única pieza visual/de comunicación con el usuario — reemplaza por completo a `Node`/`StructuralNode`/
`Group`/`Container`/`Line`/`Repeat`/`Related`/`FieldNode`: **una sola clase, no una jerarquía**. Calcado de
cómo el DOM define `Element` (un `<div>` y un `<input>` son la misma clase, distinguidos por `tagName` +
atributos, no por subclases) y de cómo OOXML/Word representa su árbol (`<w:p>`, `<w:tbl>`, `<w:sdt>`,
`<w:fldSimple>` son todos el mismo tipo de nodo XML, distinguidos por su nombre de etiqueta).

A nivel de DOMINIO no tiene identidad fuera del árbol al que pertenece (nadie pide "el Element X" de forma
aislada conceptualmente) — pero a nivel de PERSISTENCIA sí vive en su propia tabla, una fila por `Element`
(ver "Persistencia" más abajo): se evaluó guardarlo como JSON anidado (así empezó este diseño) y se revirtió,
porque impedía consultar/inspeccionar el árbol con SQL directo -- justo lo que se necesita para, por
ejemplo, responder "¿qué elementos referencian el campo X?" (impacto/binding).

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `id` | Identifier | Identificador | | |
| `kind` | `ElementKind` | Qué es — equivalente a `tagName` | `CONTAINER`, `LINE`, `TABLE`, `TEXT`, `IMAGE`, `LIST`, `CHECKLIST`, `FIELD`, `REPEAT`, `RELATED` | el único discriminador; no hay una clase Python por `kind` |
| `attributes` | Map (plano, nombre→valor) | Configuración propia de ESE `kind` | ver tabla de abajo | misma idea que los atributos HTML: la forma depende de la etiqueta, el contenedor es siempre el mismo |
| `children` | `List<ElementSlot>` (composición, recursiva) | Elementos hijos, cada uno con su posición | — | vacío para los `kind` que son "de hoja" (como los elementos vacíos de HTML: `<hr>`, `<img>`, `<input>`) |

### `ElementSlot`
La posición de un `Element` dentro de su padre (una `Region` o un `Element` con `allowsChildren`), separada
de qué ES el `Element` — dos preocupaciones distintas: "qué es" (`Element`) vs. "dónde vive dentro de su
padre, de forma estable" (`ElementSlot`). Separarlas dejar a `Element` intacto (sigue siendo exactamente
`id`+`kind`+`attributes`+`children`, sin campos de posicionamiento) y da un lugar propio para lo que haga
falta sumar más adelante sobre la relación padre-hijo en sí (p. ej. control de render específico de esa
posición), sin tocar `Element`.

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `order` | entero | Posición entre hermanos, simple (no con huecos) | `0`, `1`, `2` | se reescribe al reordenar; es la única fuente de verdad del orden -- la lista `children` no necesita guardarse ya ordenada, quien la recorra (UI/render) ordena por este campo |
| `isComposite` | bool | Si el `Element` de este slot es `Leaf` o `Composite` (ver patrón GoF más abajo) | `true` para un `CONTAINER` | copiado de `ElementKindSchema.allowsChildren` al construir el slot -- denormalizado a propósito, para no tener que consultar el catálogo cada vez que hace falta saber si ese elemento puede tener hijos |
| `name` | string (opcional) | Etiqueta descriptiva libre | `"fila principal"` | solo para reconocerlo fácil (UI, listados, inspección) -- no afecta validación ni render |
| `element` | `Element` (composición) | El elemento en esa posición | — | |

### `ElementSchema` — el "content model" por `kind`

`Element` se queda deliberadamente genérico (igual que `Element` en el DOM) — eso significa que nada en la
clase misma impide ponerle `direction` a un `TEXT` o dejar un `FIELD` sin `fieldKey`. Esa consistencia no la
da la clase: la da un registro aparte, **un solo lugar** que describe qué es válido para cada `kind` y
cómo se edita/renderiza — consultado por los 3 puntos que hoy repiten esa información por separado
(la limpieza/validación en `core.py`, el panel de propiedades de la UI, y el renderer): en vez de que cada
uno tenga su propia idea de "qué atributos tiene un `CONTAINER`", los tres leen el mismo registro.

Es un diccionario de Python en código (no JSON en disco, no una tabla) — un catálogo fijo que no cambia
por request, sin I/O ni parseo al cargar.

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `AttributeSpec.type` | type / Enum | Tipo esperado del valor | `str`, `bool`, `ContainerDirection` | si es un `Enum`, los valores del enum ya son el conjunto permitido |
| `AttributeSpec.required` | bool | Si el atributo es obligatorio | `true` | |
| `AttributeSpec.default` | según `type` (opcional) | Valor por defecto si falta | `ContainerDirection.COLUMN` | |
| `AttributeSpec.allowedValues` | `List` (opcional) | Conjunto cerrado, para los que no son `Enum` | | |
| `ElementKindSchema.attributes` | `Map<string, AttributeSpec>` | Los atributos válidos de ese `kind` | | reemplaza la validación repartida a mano |
| `ElementKindSchema.allowsChildren` | bool | Si ese `kind` puede tener `children` | `false` para `LINE`/`TEXT`/`FIELD`/... (como los elementos vacíos de HTML: `<hr>`, `<img>`, `<input>`) | ver nota de `Leaf`/`Composite` abajo |
| `ElementKindSchema.render` | `RenderSpec` | Cómo se renderiza (ver abajo) | | |
| `RenderSpec.blockFactory` | string | Función de `report_doc.py` a invocar | `"divider"`, `"table"`, `"text"` | el render sigue pasando por el motor de bloques agnóstico de formato (HTML/Markdown/PDF/DOCX) -- un `kind` nunca se renderiza como HTML crudo, perdería las otras 3 salidas |
| `RenderSpec.paramMap` | `Map<string, string>` | parámetro de esa función → atributo del `Element` | `{"orientation": "orientation"}` | el renderer deja de tener un `isinstance`/`if` por tipo; una sola función genérica resuelve todos los `kind` a partir de este mapa. Para un `kind` con datos, el parámetro siempre lee de `attributes.elementData` -- nunca de `sourceData` |

#### `Leaf`/`Composite` (patrón GoF *Composite*)

Un `Component` (acá `Element`) tiene variantes `Leaf` (sin hijos) y `Composite` (con hijos, tratados igual
que el propio `Component`) -- es exactamente lo que ya expresa `allowsChildren`:
- **Composite** (`allowsChildren: true`): `CONTAINER`, `REPEAT`, `RELATED`
- **Leaf** (`allowsChildren: false`): `LINE`, `TABLE`, `TEXT`, `IMAGE`, `LIST`, `CHECKLIST`, `FIELD`

#### Dato vs. presentación: `elementData` / `sourceData`

El render de `Element`/`ElementSchema` solo PINTA datos que ya le llegan resueltos -- de dónde salen esos
datos no es un problema de presentación, es problema de OTRO componente (quien use el `Element`: el
Diseñador, un reporte, lo que sea). Por eso, para el `kind` que necesita datos, basta con dos atributos más
en su `ElementKindSchema.attributes`, iguales a cualquier otro:

| Atributo | Descripción | Notas |
|---|---|---|
| `elementData` | El valor YA RESUELTO -- lo único que el render necesita | `RenderSpec.paramMap` lee SIEMPRE de acá (o de un atributo literal normal, para los `kind` que nunca tienen datos externos) |
| `sourceData` | La instrucción de dónde/cómo conseguir ese valor (opcional; forma pendiente, es lo que antes llamábamos `Source`) | Opaca para el render -- la lee únicamente el componente externo que resuelve datos, ANTES de renderizar; `ElementSchema`/`RenderSpec` nunca la tocan |

No hace falta un flag aparte (`supportsSource` quedó descartado): un `kind` "tiene datos" simplemente porque
declaró `elementData`/`sourceData` en su `attributes` -- los que no los necesitan (`CONTAINER`, `LINE`)
no los tienen.

Y esto resuelve también la expansión de `REPEAT`/`RELATED`: si el componente externo que resuelve datos
entrega el árbol YA expandido (las N copias de hijos ya clonadas, cada una con su `elementData` ya resuelto)
ANTES de pasarlo al render, entonces `REPEAT`/`RELATED` dejan de ser una excepción de render -- al llegar al
renderer ya son, en los hechos, un `Composite` más con sus hijos resueltos, igual que un `CONTAINER` en
columna. La única excepción real que queda en todo `ElementSchema` es `CONTAINER` (su `direction`, que sí es
una decisión de presentación, no de datos).

Catálogo por `kind` (ahora sí, la forma real -- `ElementSchema` la valida y la UI/el renderer la consultan,
no es solo orientativo):

| `kind` | Atributos (`ElementKindSchema.attributes`) | `allowsChildren` | `render` |
|---|---|---|---|
| `CONTAINER` | `direction` (`ContainerDirection`, requerido), `backgroundColor` (opcional), `border` (bool, por defecto `false`), `semanticTag` (opcional) | sí | excepción -- ver nota arriba |
| `LINE` | `orientation` (`LineOrientation`, requerido), `thickness` (int, por defecto `1`), `color` (opcional) | no | `blockFactory: "divider"` |
| `TABLE` | `columns` (`List<string>`, requerido), `elementData` (filas ya resueltas), `sourceData` (opcional -- hoy en el código real: `mode` `literal`/`field`/`listing`) | no | `blockFactory: "table"`, lee `elementData` |
| `TEXT` | `elementData` (string) | no | `blockFactory: "text"` |
| `IMAGE` | `elementData` (url/adjunto), `alt` (opcional) | no | `blockFactory: "image"` |
| `LIST` / `CHECKLIST` | `elementData` (`List<string>` para `LIST`, `List<{text, done}>` para `CHECKLIST`) | no | `blockFactory: "bullet_list"` / `"checks"` |
| `FIELD` | `fieldKey` (requerido), `fieldType` (`FieldType`, requerido), `elementData`, `sourceData` (siempre presente) | no | `blockFactory` según `fieldType` -- pendiente mapear cada `fieldType` a su `blockFactory` |
| `REPEAT` | `tableFieldKey` (requerido), `sourceData` (qué expandir) | sí | tras la expansión externa, renderiza como `CONTAINER` columna (`blockFactory: "group"`) |
| `RELATED` | `relatedEntityType` (pendiente), `sourceData` | sí | igual que `REPEAT` -- `blockFactory: "group"` tras la expansión externa |

La resolución de `sourceData` (incluida la expansión de `REPEAT`/`RELATED`) queda explícitamente FUERA de
`Element`/`ElementSchema`/`Source` -- es responsabilidad de quien use el `Element` (hoy `report_designer.py`,
mañana lo que sea), no de este modelo de dominio.

### `Source`
Es el valor de `Element.attributes.sourceData` (nunca un campo propio de `Element`, ver `elementData`/
`sourceData` arriba) -- la instrucción de dónde/cómo conseguir un dato, opaca para el render. Resolverla
(incluida la expansión de `REPEAT`/`RELATED`) es trabajo de un componente externo a este modelo de dominio,
no de `Element`/`ElementSchema`/`Source` mismos -- por eso queda explícitamente FUERA de alcance aquí, no
solo "pendiente".

Se descarta la jerarquía anterior de 6 subclases (`InputSource`/`FixedSource`/`CustomSource`/
`ComputedSource`/`RelatedSource`/`ManualSource`) por la misma razón que ya aplicamos en `Element`: nunca se
implementó, nunca costó nada tirarla, y repetía el patrón de una clase por variante que ya rechazamos. Si en
el futuro se retoma, debería seguir la misma forma que `Element`: un discriminador (`type`) + sus propios
parámetros, no una clase por tipo.

Referencia real (confirmada contra el código de `report_designer.py`/`core.py`, para cuando se retome):
`FIELD.source` hoy distingue `fixed`/`template`/`row`/`related`/`manual` (de dónde sale UN valor), y
`TABLE.mode` distingue `literal`/`field`/`listing` -- donde `listing` no es "un valor", es una expansión
(una fila por cada registro real del proyecto), de la misma familia que la expansión de `REPEAT`/`RELATED`,
no una resolución de valor único.

### `Attribute` (extiende `Entity`)
Un campo definido por el usuario — propio de una `Template` (`listAttributes`) o referenciado desde otra
(`ExternalAttribute`). Separa la forma del dato (acá) de cómo se ve (un `Element` de `kind: FIELD`, que solo
referencia un `Attribute` por `fieldKey`, nunca repite su tipo).

| Atributo | Tipo | Descripción | Ejemplos | Notas |
|---|---|---|---|---|
| `fieldKey` | string | Clave estable del campo | `"business_value"` | única dentro de su `Template` |
| `attributeType` | `AttributeType` | Tipo primitivo universal | `STRING`, `ARRAY` | nunca una elección de presentación (eso es de `Element.attributes.fieldType`) |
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
| `MIXED` | Conviven `Element` con contenido que la persona tipea y otros con contenido resuelto de datos reales, en el mismo árbol |

### `ElementKind`
El discriminador de `Element` — equivalente al `tagName` del DOM. Enumeración cerrada: no es una clase
Python por valor, cada uno se valida/renderiza vía su entrada en `ElementSchema`.

| Valor | Descripción |
|---|---|
| `CONTAINER` | Organiza hijos en fila o columna |
| `LINE` | Separador visual |
| `TABLE` | Tabla con datos escritos a mano |
| `TEXT` | Texto fijo |
| `IMAGE` | Imagen fija |
| `LIST` | Viñetas simples |
| `CHECKLIST` | Viñetas con casilla |
| `FIELD` | Valor dinámico (dato real o, si no hay, un respaldo) |
| `REPEAT` | Clona sus hijos una vez por fila de un campo-tabla |
| `RELATED` | Trae contenido de un registro relacionado |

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
Etiquetas de sección de HTML5 — qué elemento semántico toma un `Element` de `kind: CONTAINER` al exportar.

| Valor | Descripción |
|---|---|
| `HEADER` | Cabecera de una sección (no confundir con `RegionName.HEADER`, que es de paginación) |
| `NAV` | Barra de menú/navegación |
| `ASIDE` | Panel lateral |
| `MAIN` | Panel central/contenido principal |
| `SECTION` | Sección genérica |
| `ARTICLE` | Bloque de contenido autocontenido |
| `FOOTER` | Pie de una sección |

## Persistencia (SQLite)

`categories`/`templates`/`regions`/`elements` tienen su PROPIO esquema, con columnas SQL reales y tipadas --
no el `(id, payload)` genérico que usa el resto de `core.py` (legacy: `user_stories`, `test_case_specs`,
`spec_templates`, etc.). Se evaluó guardarlas igual que todo lo demás (más simple, consistente con la app) y
se descartó: son entidades NUEVAS, diseñadas con tipos reales (`CategoryStatus`, `Identifier`, `bool`) --
guardarlas sin tipar habría sido contradecir el propio diseño. Cada columna de `status`/`type`/`categoryId`/
`headerId`/etc. es una columna SQL de verdad, con `REFERENCES` -- y acá sí son foreign keys reales (SQLite
las reconoce y las lista con `PRAGMA foreign_key_list`, aunque no se fuerza su cumplimiento con `PRAGMA
foreign_keys=ON`).

### `elements` -- el árbol de `Element`/`ElementSlot`, una fila por elemento

Primera versión de este diseño: el árbol completo vivía como JSON anidado dentro de `regions.children` (un
solo documento recursivo). Se reconsideró y se revirtió a una tabla real, por una razón concreta y no solo
de inspección: sin filas, cualquier pregunta de "impacto/binding" (¿qué elementos referencian tal campo? ¿qué
reportes hay que revisar si cambia tal dato?) exige cargar y parsear en Python el árbol COMPLETO de cada
Región de cada Template -- no escala, y habría que repetir esa lógica cada vez que surja una pregunta nueva
de ese estilo. Con la tabla, es una sola consulta SQL (`WHERE kind='FIELD' AND json_extract(attributes,
'$.fieldKey')=...`).

`Element` y `ElementSlot` son, a nivel de persistencia, la MISMA fila (están en relación 1 a 1 real: ningún
slot existe sin su elemento, ningún elemento sin su slot, nunca compartido entre dos slots) -- el dominio
(clases Python) los mantiene separados igual que siempre; es el repositorio quien los funde al guardar y los
separa al leer.

| Columna | De quién es (dominio) | Notas |
|---|---|---|
| `id` | `Element.id` | |
| `regionId` | ninguno de los dos -- plomería de persistencia | de qué `Region` es la raíz de este árbol, aunque esté anidado hondo -- permite borrar/consultar por Región sin recorrer todo |
| `parentId` | ninguno de los dos -- plomería de persistencia | `null` = hijo directo de la Región; si no, el `id` de otro `Element` -- reemplaza el `children` que antes anidaba físicamente: sin nesting real, la relación padre-hijo deja de ser gratis y hay que guardarla explícita |
| `orderIndex` | `ElementSlot.order` | |
| `kind` | `Element.kind` | |
| `isComposite` | `ElementSlot.isComposite` | |
| `name` | `ElementSlot.name` | |
| `attributes` | `Element.attributes` | JSON -- su forma varía según `kind`, ahí sí corresponde (ver más abajo) |

`Region.children`/`Element.children` ya NO se guardan como columna -- se reconstruyen con una consulta
(`WHERE regionId=? AND parentId IS NULL` para los hijos directos de una Región, `WHERE parentId=?` para los
hijos de un `Element`), agrupando y ordenando por `orderIndex`.

Guardar una `Region` reemplaza su árbol de `elements` entero (borra todas sus filas, reinserta el árbol
completo) -- más simple que diferenciar a mano qué elemento cambió/se agregó/se quitó, aceptable porque son
árboles chicos.

Lo que SÍ sigue siendo JSON dentro de una columna -- genuinamente recursivo/variable, no filas relacionales:
`elements.attributes` (la forma de `Element.attributes` varía según `kind`) y `templates.listAttributes`/
`listExternalAttributes` (la recursión de `Attribute.properties`/`metadata`).

Todo `id` es opaco (un UUID real, `core.uid()`) -- nunca un nombre ni un compuesto como `"<templateId>:
header"`. Donde hace falta una referencia ESTABLE además de la identidad (las categorías del sistema), eso
vive en un campo aparte (`Category.code`), nunca reusando `id` para las dos cosas.

El backend Azure SQL (alternativa a SQLite que ya soporta el resto de la app) todavía NO implementa este
esquema -- las repos de `categories`/`templates`/`regions`/`elements` levantan un error explícito si está
activo, en vez de fallar en silencio.

## Puertos (interfaces)

| Puerto | Firma (conceptual) |
|---|---|
| `CategoryRepository` | save / get / list / delete `Category` |
| `RegionRepository` | save / get / delete `Region` (persiste su árbol de `Element`/`ElementSlot` como filas en `elements`, no como JSON -- ver "Persistencia") -- `TemplateRepository` guarda/borra sus Regions (header/footer opcionales, body siempre) en cascada, forzando `templateId` a coincidir; nunca hace falta llamarlo aparte |
| `TemplateRepository` | save / get / list(`projectId`) / delete `Template` |
| `FieldCalculator` | `compute(sourceData, record) -> elementData` -- parte del componente externo que resuelve `Source`, fuera de este modelo de dominio |
| `FieldValueValidator` | `validate(elementData, fieldType) -> elementData \| null` -- valida la forma de un valor YA resuelto antes de usarlo como `elementData`; distinto de `AttributeSpec` (que valida los atributos propios del `Element`, no datos externos resueltos) |
