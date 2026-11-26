# Estructura del código fuente — LTW 2.0

| | |
|---|---|
| **Propósito** | Estructura de carpetas objetivo y reglas de dependencia que la hacen cumplir. |
| **Alcance** | Organización del código, de las pruebas y de los datos en tiempo de ejecución. No crea directorios: es diseño. |
| **Estado** | `ACCEPTED` (2026-11-26) — ver [ADR-0002](decisions/ADR-0002-modular-monolith-hexagonal-per-module.md). |
| **Relacionado** | [domain-model.md](domain-model.md) · [gap-matrix.md](gap-matrix.md) · principios P5, P7, P8, P9 |

## 1. Decisión de fondo

**Monolito modular organizado por contexto, con un hexágono dentro de cada módulo y una sola puerta de entrada a las capacidades de negocio.**

| Alternativa | Por qué no |
|---|---|
| Por capas en la raíz (`domain/`, `application/`, `infrastructure/` globales) | Un cambio en «requisitos» toca tres árboles; la cohesión es por tecnología, no por negocio; los límites entre contextos se diluyen. Es el camino que llevó a `core.py`. |
| Rebanadas verticales sin capas | Rápido para CRUD, pero el dominio aquí es rico (versiones, invariantes, trazabilidad) y necesita un núcleo puro. |
| Microservicios | Contra P9: sin una necesidad operativa demostrada. La estructura propuesta permite extraer un módulo más adelante si aparece. |

![Vista general](diagrams/source-structure-overview.svg)

## 2. Árbol objetivo

```text
local-test-workspace/
├── pyproject.toml                  configuración única: dependencias, herramientas, contratos de importación
├── src/
│   └── feid_quality/               paquete raíz; se distribuye como feid-quality (Q-016)
│       ├── shared_kernel/          mínimo y estable; nada de negocio específico
│       │   ├── identifiers.py      ArtifactId, Code, Version
│       │   ├── artifact_ref.py     referencia tipada a un artefacto de otro contexto
│       │   ├── actor_ref.py        quién hizo algo (humano, agente, servicio)
│       │   ├── events.py           DomainEvent base
│       │   └── errors.py
│       ├── modules/                un paquete por contexto delimitado
│       │   ├── projects/           Project, Feature
│       │   ├── test_items/         TestItem, ApiContract
│       │   ├── requirements/       Requirement, AcceptanceCriterion
│       │   ├── test_design/        TestSpecification, TestStep, TestSuite
│       │   ├── materialization/    TestImplementation, ImplementationStep, TestWorkflow
│       │   ├── execution/          TestRun, TestExecution, Evaluation, Evidence, Environment, Dataset, Schedule
│       │   ├── defects/            Defect, DefectDispatch
│       │   ├── traceability/       TraceLink, Coverage, impacto
│       │   ├── exploration/        ExplorationSession, ObservedInterface, ContractExploration, ConversationExploration
│       │   ├── representation/     ArtifactType, FieldSchema, CaptureLayout, DocumentTemplate, render
│       │   └── governance/         Actor, Agent, AgentRun, ChangeProposal, Approval, AuditEvent, Policy
│       ├── capabilities/           registro único: id → caso de uso, contrato, permisos, política, auditoría
│       ├── entrypoints/            adaptadores primarios (quien llama)
│       │   ├── web/                NiceGUI: shell, sistema de diseño, pantallas por contexto
│       │   ├── http_api/           API local (/agent/v1…)
│       │   ├── cli/                run.py --validate/--run…
│       │   ├── mcp/                servidor MCP que expone capacidades
│       │   ├── agents/             agentes internos: clientes de capabilities
│       │   └── worker/             programador y ejecuciones en segundo plano
│       ├── platform/               infraestructura técnica transversal; no conoce ningún módulo
│       │   ├── persistence/        motor, unit of work, migraciones, dialectos SQLite / Azure SQL
│       │   ├── messaging/          bus de eventos en proceso + outbox
│       │   ├── secrets/            keyring
│       │   ├── llm/                proveedores de modelos
│       │   ├── observability/      logs, correlation id
│       │   └── config/             configuración y rutas de datos
│       └── bootstrap/              composition root: une puertos con adaptadores
├── tests/
│   ├── architecture/               reglas de dependencia verificadas automáticamente
│   ├── unit/<módulo>/              dominio y casos de uso, sin E/S
│   ├── integration/<módulo>/       adaptadores reales (SQLite, httpx, Playwright)
│   ├── contract/                   ltw.spec/1, ltw.report/1, ltw.failure/1, eventos
│   └── e2e/
├── tools/
│   └── sample_app/                 sistema bajo prueba de ejemplo (no es producto)
├── scripts/                        build, release, instaladores
├── docs/
└── app/                            v1 (legado) mientras dura la migración Strangler Fig
```

## 3. Anatomía de un módulo

![Anatomía de un módulo](diagrams/module-anatomy.svg)

```text
modules/requirements/
├── api.py                          fachada pública: lo ÚNICO que otros importan
├── domain/                         puro: sin E/S, sin frameworks
│   ├── model/                      requirement.py, acceptance_criterion.py, value_objects.py
│   ├── events.py                   RequirementCreated, RequirementVersioned…
│   ├── policies.py
│   └── errors.py
├── application/
│   ├── commands/                   create_requirement.py (comando + handler), refine_requirement.py
│   ├── queries/                    get_requirement.py, list_requirements.py
│   ├── ports.py                    puertos de salida: RequirementRepository, Clock…
│   └── contracts.py                DTO de entrada y salida (lo que ven API, UI y agentes)
└── infrastructure/
    ├── persistence/                repositorio SQL, mapeos, migraciones del módulo
    └── integrations/               p. ej. importar desde Azure DevOps / Jira
```

Casos particulares:

- **Motores de ejecución** (`execution/infrastructure/runners/{http,ui,conversation,mcp}/`) implementan el puerto `Runner` y se registran como *plugins*: cada uno declara capacidades, esquema de configuración, evidencias y cancelación (P8). Un motor nuevo es una carpeta nueva, no un cambio en el núcleo.
- **Render de documentos** (`representation/infrastructure/renderers/{html,docx,pdf}/`). El *Diseñador de plantillas* es una pantalla de `entrypoints/web/representation/`.
- **Exploración** no ejecuta peticiones por su cuenta: usa `execution.api`. El laboratorio y el lanzamiento formal de una prueba comparten motor.

## 3.1 Capa web (`entrypoints/web/`) — aprobado 2026-11-26

```text
entrypoints/web/
├── app.py                 arranque de NiceGUI y registro de rutas
├── shell/                 marco común: barra superior, menú, panel derecho (inspector + IA)
├── design_system/         sin negocio: reciben datos y funciones
│   ├── tokens.py          colores, espaciados, tipografía
│   ├── layouts/           un layout por tipo de pantalla
│   └── components/        encabezado de artefacto, estado, trazabilidad, versiones, formulario desde esquema…
└── <contexto>/            pantallas del contexto: rutas + composición
```

| Regla | |
|---|---|
| W1 | Una pantalla solo llama a `capabilities` y compone piezas del `design_system`. |
| W2 | El `design_system` no importa módulos de negocio ni llama a capacidades. |
| W3 | Ninguna pantalla importa otra pantalla. |
| W4 | Un componente entra al `design_system` solo si cumple los seis criterios mínimos: independiente del negocio, contrato explícito, reutilizado (≥ 2 pantallas), sin copias paralelas, estado inyectable, con pruebas propias. |
| W5 | Cinco tipos de pantalla, cada uno con **un** layout ya configurado: **listado**, **editor de artefacto**, **espacio de exploración**, **diseñador**, **tablero**. |
| W6 | Navegación SPA (`ui.run(root)` + `ui.sub_pages`): el marco se dibuja una vez y el panel de IA conserva el contexto. Sujeto a prueba técnica. |
| W7 | Ningún recurso externo (P12). |

Primera versión del `design_system`: mover `app/layouts/` y `app/assistant/` (ya cumplen); unificar `status_badge`/`status_chip`, `kv_editor`/`kv_rows` y las variantes de `confirm`; crear encabezado de artefacto, chips de trazabilidad, comparador de versiones, formulario desde `FieldSchema` y estado de conectores. La barra de petición (hoy duplicada en Chat y Espacio de trabajo) se unifica en `execution/`, no en el `design_system`.

## 3.2 Ubicación de las entidades — aprobado 2026-11-26

Cada entidad vive en `modules/<contexto>/domain/model/` según la columna *Módulo* de [domain-model.md](domain-model.md) §3.2. La base común de todo artefacto (`ArtifactBase`, `ArtifactId`, `Code`, `Version`, `LifecycleStatus`, `Priority`, referencia a `Actor`) vive en `shared_kernel/`. Las tablas y repositorios de cada módulo viven en su `infrastructure/persistence/`; las migraciones de esquema, en un historial único de Alembic en `platform/persistence/migrations/`.

Casos particulares: `Assertion`/`AssertionType` viven en `materialization` y su evaluación en `execution/domain/evaluators/` (lógica pura); `Connector` vive en `governance` y sus clientes técnicos en `platform/`.

## 4. Reglas de dependencia

| # | Regla |
|---|---|
| R1 | `domain/` solo importa `shared_kernel` y la biblioteca estándar. |
| R2 | `application/` importa su propio `domain/`, `shared_kernel` y el `api.py` de **otros** módulos; nunca su interior. |
| R3 | `infrastructure/` implementa los puertos de su módulo y puede usar `platform`. |
| R4 | `entrypoints/` solo llama a `capabilities`. Ni dominio, ni infraestructura, ni base de datos (P5: una única puerta para humanos y agentes). |
| R5 | Entre módulos: síncrono por `api.py`, formando un grafo sin ciclos; asíncrono por eventos de dominio. |
| R6 | `traceability` se alimenta por **eventos** de los demás; nadie depende de ella para escribir. |
| R7 | `platform` no importa ningún módulo. |
| R8 | Solo `bootstrap` conoce todo. |

Se verifican con pruebas de arquitectura en `tests/architecture/` con `import-linter` (dependencia solo de desarrollo, contratos en `pyproject.toml`; Q-017).

**Cadena de una capacidad:** autorizar al actor → aplicar la política de autonomía (P6) → validar el contrato → ejecutar el *handler* dentro de una unidad de trabajo → registrar `AuditEvent` → publicar eventos. Ningún punto de entrada se salta pasos.

## 5. Escalabilidad y mantenimiento

| Necesidad | Cómo la cubre la estructura |
|---|---|
| Nuevo tipo de prueba, motor o proveedor de IA | Plugin en `runners/` o `platform/llm/`; el núcleo no cambia. |
| Nuevo formato de requisito o de caso | Dato (`FieldSchema`), no código. |
| Un módulo crece mucho o necesita escalar | Ya tiene una fachada, sus tablas y sus eventos: se puede extraer sin reescribir a sus consumidores. |
| Trabajo pesado (suites largas, programaciones) | `entrypoints/worker/` en un proceso aparte, el mismo patrón que el `scheduler` actual. |
| Varios desarrolladores o agentes trabajando a la vez | Propiedad por módulo; las pruebas de arquitectura detectan una importación prohibida antes de que llegue al repositorio. |
| Cambio de motor de base de datos | Dialectos en `platform/persistence`; los repositorios dependen de una abstracción. |

## 6. Datos en tiempo de ejecución

La base, la evidencia y los logs **no viven en el árbol del código**. Hoy hay `workspace.sqlite3` en la raíz del repositorio y `ltwfeid/{evidence,logs,workspace.sqlite3}` junto al código. Objetivo: un directorio de datos configurable (`platform/config`), por defecto el directorio de datos del usuario, con modo portable explícito.

## 7. Migración desde la v1

Strangler Fig: `src/feid_quality/` convive con `app/`. Cada contexto se construye completo en `src/ltw/modules/` y sus pantallas pasan a `entrypoints/web/`. Mientras tanto, un adaptador anticorrupción en `infrastructure/legacy/` puede leer los datos de la v1. El orden lo fija la hoja de ruta (pendiente). Los activos marcados KEEP/ENCAPSULATE en [gap-matrix.md](gap-matrix.md) se **mueven** a su carpeta objetivo, no se reescriben.

## 8. Preguntas abiertas

- ~~Q-016~~ Resuelta: `feid_quality`, siguiendo la convención de FEID (`feid-<dominio>` / `src/feid_<dominio>`); independiente de la marca.
- ~~Q-017~~ Resuelta: `import-linter`.
- Q-018 ¿`Environment` y `Dataset` dentro de `execution` o en un módulo propio de recursos de prueba?
