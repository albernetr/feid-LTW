# Hoja de ruta — LTW 2.0

| | |
|---|---|
| **Propósito** | Orden del diseño y estrategia para implementar rápido sobre bases sólidas, reutilizando la v1. |
| **Estado** | §1 **aprobado** (2026-11-26) · §2 **aprobado** ([ADR-0004](decisions/ADR-0004-move-to-target.md)) |

## 1. Orden del diseño (aprobado)

1. Identidad y versionamiento común a todos los artefactos.
2. Formato como esquema (Q-013, Q-014).
3. Agregados de la columna vertebral: `Requirement` → `TestSpecification` → `TestImplementation` → `TestExecution` → `Defect` (identidad, invariantes, ciclo de vida, contenido y, al final, campos).
4. Trazabilidad.
5. Catálogo de capacidades.
6. Persistencia.

En paralelo, las decisiones de la capa web ya están cerradas ([source-structure.md](source-structure.md) §3.1). Ambas líneas confluyen en el primer corte vertical: `Requirement` de punta a punta.

## 2. Estrategia de implementación (aprobada)

Objetivo del propietario: **no crecer la v1 ni rehacerla, sino reestructurarla sobre bases sólidas reutilizando lo que ya funciona de forma ordenada**, moviendo cada pieza a su lugar definitivo bajo el deber ser, de modo que al final baste con **borrar las carpetas de la v1** sin que se rompa nada (ADR-0004, reglas M1–M5).

| Etapa | Qué se hace | Qué se reutiliza de la v1 (moviéndolo) | Resultado verificable |
|---|---|---|---|
| E0 — Cimientos ✓ (2026-11-26) | `pyproject.toml`, `src/feid_quality/` con sus capas, `import-linter` (R1–R8 y M1), prueba de retiro (M5) | — | La estructura existe y se protege sola |
| E1 — Plataforma ✓ (2026-11-26) | Logs, secretos, carpeta de datos, cliente HTTP con `truststore`, transporte de IA; dominio de conectores y política de conectividad (P12) | `logs.py`, secretos y cliente HTTP de `core.py`, transporte de `llm.py` | La v1 usa la plataforma nueva (M3). Pendiente con justificación: `storage_config.py` se mueve con `platform/persistence` (E3/E4); perfiles y prompts de `llm.py` se mueven con `governance` y con cada contexto |
| E2 — Marco y sistema de diseño ✓ (2026-11-26) | Tokens; layouts `app_shell` y `workspace_layout`; asistente; componentes unificados: `badge` (estado de ejecución, código HTTP y método), `confirm` (con o sin frase), `guard`, `empty_state`, editores clave/valor | `app/layouts/` y `app/assistant/` (borrados), componentes genéricos de `common.py` y `widgets.py`, CSS de paneles duplicado | La v1 usa el `design_system` nuevo; desaparecen los duplicados. Pendiente con justificación: el marco propio del producto (`shell/`: selector de proyecto, menú, usuario) se mueve con las capacidades (E3), porque hoy lee `core` directamente; los cinco *presets* de layout (W5) se crean cuando se mueva la primera pantalla de cada tipo; los chips de estado escritos como plantillas Vue dentro de tablas (p. ej. Historial) se unifican al mover esas pantallas |
| E3 — Puerta única ✓ (2026-11-26) | `capabilities/`: descriptor, registro con catálogo JSON Schema, errores, idempotencia y la cadena completa; `platform/persistence` (SQLAlchemy Core, Alembic, SQLite) y `platform/messaging` (outbox); en `governance`: actor, política de autonomía y auditoría; en `traceability`: versiones de artefacto; primera capacidad real `governance.audit.list` | — (nace nueva) | Lista para el primer contexto. Pendiente con justificación: guardar `ChangeProposal` llega con su primer uso (hoy la cadena responde `APPROVAL_REQUIRED` y no aplica nada); el marco del producto (`shell/`) se mueve con `projects` (E4), porque necesita sus capacidades; Azure SQL, después de la prueba técnica Q-020 |
| E4 — Primer contexto | E4.0 ubicación de la base nueva junto a la v1 ✓ · E4.1 `projects` ✓ (dominio, `artifact_code_counters`, capacidades `projects.*`, migración única, selector de proyecto en `shell/`) · E4.2 `requirements`: dominio con esquemas «Requisito» e «Historia de usuario», `acceptance_criteria`, `trace_links` (DEPENDS_ON), capacidades `requirements.*`, migración única de `user_stories` ✓ · pantalla nueva de requisitos pendiente | `storage_config.py`, cifrado de configuración, lógica de proyectos y códigos de `core.py`; lógica de historias y criterios; pantalla de historias | Primer contexto 100 % en la arquitectura objetivo. Pendiente con justificación: menú y usuario del marco se mueven con la identidad (`users` → `Actor`) y con sus pantallas; el proyecto activo sigue siendo preferencia de la v1 |
| E5 — `representation` | E5.1 catálogo de esquemas ✓ (`FieldSchema` versionado: se edita en el sitio mientras nadie usa la versión, y si no nace la siguiente; validación genérica por tipo; incorporados «Requisito» e «Historia de usuario», de solo lectura y clonables; `requirements` valida contra el esquema con el que se capturó) · E5.2 plantillas de entrada de historias de la v1 → esquemas ✓ (las copias por proyecto sin cambios se funden con el incorporado; las personalizadas pasan a ser esquemas del proyecto; los campos personalizados son campos de primera clase; el Diseñador guarda los campos de una plantilla de historias en su esquema; las de Casos de prueba siguen en la v1 hasta `test_design`) · E5.3 `DocumentTemplate` ✓ (encabezado/cuerpo/pie como árboles `Element`; incorporados «Reporte ejecutivo», «Especificación detallada» y «Matriz de trazabilidad»; un solo motor `representation/application/rendering.py` que reemplaza `report_tree.py`, `domain_render.py` y el render propio del Diseñador, con los datos por el puerto `Resolver`; los reportes leen sus plantillas del almacén nuevo; los diseños del Diseñador siguen en `report_layouts` hasta E5.4) · E5.4 Diseñador ✓ (movido a `entrypoints/web/representation/designer/`, solo habla con capacidades a través de su anfitrión; vista previa con una foto de datos que aporta el anfitrión, capacidades `representation.documents.render`/`export`; las plantillas de entrada de Casos de prueba pasan a esquemas; se retiran `report_layouts`, `spec_templates`, `domain_bootstrap`, `app/domain` y `app/infrastructure`) · E5.5 pantalla de requisitos | `Element`/`Region`/catálogo de elementos de `app/domain/` (movidos) · plantillas de `spec_templates`/`report_layouts` · `domain_render`, `domain_resolve`, `report_*` · `report_designer.py` | Los campos se moldean desde el Diseñador, con versiones en vez de avisos |
| E6… | `test_design`, `materialization`, `execution` (motores HTTP, Playwright, observador, explorador como adaptadores), `defects`, `traceability`, IA | Motores y lógica correspondiente | La v1 se vacía por partes; al final, borrar `app/` |

Reutilización (M6): KEEP se mueve tal cual; ENCAPSULATE/REFACTOR se mueve y se ajusta; REDESIGN conserva su lógica útil y rehace solo lo que el modelo cambia.

Reglas: en cada etapa la v1 sigue funcionando, sus pruebas y las nuevas quedan en verde, y la prueba de retiro pasa para todo lo ya movido.
