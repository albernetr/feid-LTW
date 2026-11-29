# Backlog — Cierre del refactor LTW 2.0

Inventario del 2026-11-28 (después de E6.4b): por cada entrada del menú, de qué depende su pantalla y en qué base guarda sus datos. El refactor se cierra cuando todo está en ✅ y `app/` se puede borrar.

Leyenda:

- ✅ **Listo**: la pantalla y los datos ya son v2.
- 🟡 **Parcial**: los datos ya están en la base nueva, pero la pantalla sigue siendo v1, o la pantalla es v2 pero depende de piezas v1 a través de su «anfitrión».
- ❌ **Falta**: la pantalla, los datos y el motor siguen siendo v1.
- 🔵 **Movida**: la pantalla y los datos ya son v2; las funciones de la v1 que aún llama están inventariadas, una por una, en el Protocolo de su anfitrión (`host.py`) y salen de ahí cuando su motor pasa a una capacidad.

Cada ítem tiene un ID estable (`CR-n`) para referenciarlo en commits.

## Inventario por menú

| ID | Sección | Entrada | Estado | Qué queda |
|---|---|---|---|---|
| CR-1 | — | Inicio | ✅ | Cerrado el 2026-11-28: pantalla en `entrypoints/web/shell/home` sobre capacidades; el anfitrión v1 solo cuenta componentes y ambientes (hasta CR-6/CR-7), dice si el programador está activo y abre el detalle de una ejecución |
| CR-2 | — | Resumen | ✅ | Cerrado el 2026-11-29: el reporte de estatus (`ltw.status/1`) se calcula en `execution` y se expone como `execution.status_report.get`/`.export` (HTML, PDF, Markdown, JSON por el motor de documentos); pantalla en `entrypoints/web/execution/summary`; la línea de comandos `--status-report` usa la misma capacidad. El anfitrión v1 solo aporta las interfaces observadas (hasta CR-16), el estado del programador y el detalle de una corrida |
| CR-3 | — | Banco de trabajo | 🟡 | Pantalla v2; su anfitrión (852 líneas) sigue en la v1: ejecuta, dibuja el chat y la IA |
| CR-4 | Proyecto | Proyectos | 🔵 | 2026-11-29: pantalla en `entrypoints/web/projects`. Su anfitrión aún llama 20 funciones de `core` (casi todas ya van a las capacidades de `projects`; los conteos de funcionalidades, taps y conjuntos de datos siguen en la v1) |
| CR-5 | Proyecto | Módulos | 🔵 | 2026-11-29: un módulo es un `TestItem` SYSTEM (tabla `test_items`, migración 0017, capacidades `test_items.items.*`, migración única de la v1); pantalla en `entrypoints/web/test_items/module_groups.py`. La regla de nombre único y la clasificación siguen en `core` |
| CR-6 | Proyecto | Componentes (contratos OpenAPI) | 🔵 | 2026-11-29: un componente es un `TestItem` COMPONENT; su contrato, operaciones, vistas y ambientes viajan en `definition`. Pantalla en `entrypoints/web/test_items/components.py`. Su anfitrión aún llama 49 funciones de la v1: importar y adjuntar contratos OpenAPI, operaciones y vistas en `core`, la exploración automática (`explorer`), las sondas de vistas (`automation`) y la madurez (`reporting`) |
| CR-7 | Proyecto | Ambientes | 🔵 | 2026-11-29: un ambiente es un `Environment` de `execution` (tabla `environments`, capacidades `execution.environments.*`, migración única de la v1). Pantalla en `entrypoints/web/execution/environments`. Su anfitrión aún llama 29 funciones de la v1: secretos, renovación de token y sesión UI en `core`, el navegador en vivo (`recorder`) y el puente MCP |
| CR-8 | Especificación | Historias de usuario | 🟡 | Pantalla y datos v2. Siguen en la v1 la IA, importar, exportar y cobertura (401 líneas). Además se perdieron los paneles (ver CR-31) |
| CR-9 | Especificación | Casos de prueba | 🟡 | Pantalla y datos v2. Siguen en la v1 la IA, la automatización y exportar (406 líneas). Además se perdieron los paneles (ver CR-31) |
| CR-10 | Especificación | Diseñador de plantillas | ✅ | Un anfitrión mínimo (69 líneas) |
| CR-11 | Pruebas | Casos API / Casos UI | 🟡 | Son el banco enfocado en su tipo; mismo estado que el banco (CR-3) |
| CR-12 | Pruebas | Funcionalidades | ❌ | Todo v1 |
| CR-13 | Pruebas | Flujos | 🟡 | El editor está en el banco y los datos son v2; el listado es v1 (393 líneas) |
| CR-14 | Pruebas | Suites | 🟡 | El editor está en el banco y los datos son v2; el listado es v1 (152 líneas) |
| CR-15 | Pruebas | Conversaciones | 🟡/❌ | Es una pestaña del banco, pero el motor del chat y sus hilos son v1 (1.779 líneas) |
| CR-16 | Automatización | Observador | ❌ | Todo v1: pantalla, observador y tablas de captura e interfaces |
| CR-17 | Automatización | Programaciones | 🟡 | Datos y orquestador v2; pantalla v1 (78 líneas) |
| CR-18 | Automatización | Variables y secuencias | ❌ | Todo v1 |
| CR-19 | Automatización | Conjuntos de datos | ❌ | Todo v1 |
| CR-20 | Automatización | Integraciones | ✅ | Queda en la v1 «Enviar evidencia a un ticket» (263 líneas) |
| CR-21 | Resultados | Historial | 🟡 | Datos v2; pantalla v1 (66 líneas) |
| CR-22 | Resultados | Defectos | ✅ | — |
| CR-23 | Resultados | Importar / Exportar | ❌ | Pantalla y lógica v1, que lee los datos v2 a través de `core.py` |
| CR-24 | Reportes | Los 6 reportes | 🟡 | Se dibujan con el motor de documentos v2 (E5.3); la pantalla y lo que arma cada reporte son v1 (unas 1.700 líneas) |
| CR-25 | Configuraciones | Modelos de IA | ❌ | Todo v1 |
| CR-26 | Configuraciones | Base de datos (Azure SQL) | ❌ | Todo v1 |
| CR-27 | Fuera del menú | Inicio de sesión y usuarios | ❌ | Todo v1 |
| CR-28 | Fuera del menú | API y protocolo de agentes (`ltw.spec/1`) | ❌ | Todo v1 (828 líneas) |
| CR-29 | Fuera del menú | Asistente, memoria y MCP | ❌ | Todo v1 (unas 1.400 líneas) |
| CR-30 | Cierre | Marco y menú, `core.py`, borrar `app/` | ❌ | `common.py` pasa a `shell/`; vaciar `core.py` (4.781 líneas); borrar `app/`; correr la batería completa y actualizar las pruebas que dependen de la v1 |

Al inventariar: 3 entradas listas, 14 parciales y 13 que faltan del todo, contando las de fuera del menú y sin contar los reportes por separado.

## Ajustes después del cierre

Se hacen comparando con `main`, una vez que `app/` ya no existe.

| ID | Ajuste |
|---|---|
| CR-31 | Recuperar en Historias de usuario y Casos de prueba la versatilidad de `workspace_layout` que se perdió en E5.5 y E6.1: los grupos del formulario y «Criterios» como paneles del riel, el «Documento» en vivo junto al formulario, el asistente de IA ubicable en el centro, a la derecha o abajo, y Guardar/Eliminar como acciones del riel |
