# Registro de preguntas y decisiones pendientes

| | |
|---|---|
| **Propósito** | Lista viva de decisiones abiertas. Cada una se cierra con un ADR o con una nota de descarte. |
| **Estado** | Vivo |

| ID | Pregunta | Opciones | Recomendación | Estado | Cierra con |
|---|---|---|---|---|---|
| Q-001 | Orden de las fases: ¿el inventario del código precede o sigue al diseño del dominio? | a) antes · b) después, en pista separada | b) | Propuesta | ADR-0001 |
| Q-002 | Nombre del producto | FEID-AQE · FEID-ASE · otros | FEID-AQE si el foco sigue siendo calidad. Nota 2026-11-26: la frontera de alcance (§2.1) descarta en la práctica FEID-ASE; el paquete técnico ya no depende de la marca | Abierta | ADR futuro |
| Q-003 | ¿Qué es la *necesidad de negocio* respecto de `Requirement`: el mismo concepto con `type = BUSINESS`, o un concepto propio (p. ej. `Need`) del que derivan requisitos? | a) mismo agregado · b) entidad propia | Pendiente de discusión (Domain Foundation, tema 1) | Abierta | ADR futuro |
| Q-004 | ¿EPIC / FEATURE son formatos, niveles jerárquicos o entidades de otra dimensión? | formato · nivel · dimensión de negocio | Dimensión de negocio (Feature) + jerarquía de requisitos; EPIC no es formato | Abierta | ADR futuro |
| Q-005 | Frontera con FEID-MAS: ¿dependencia, contrato de integración o ninguna? | dependencia · contrato · ninguna | Contrato (eventos `defect.detected` / `remediation.completed`), sin dependencia de código | Abierta | ADR futuro |
| Q-007 | `ImplementationArtifact` y el contexto *Implementation Management* (propuesta inicial) chocan con la frontera de alcance §2.1. ¿Qué queda? | a) conservar · b) sustituir por una referencia al **objeto de prueba** (`TestItem`: API, operación, pantalla, agente…) sin ciclo de vida propio | b) | **Aprobada 2026-11-26** | domain-model.md §2 |
| Q-008 | `EPIC`/`FEATURE` dentro de `RequirementFormat` | formato · granularidad de la jerarquía · dimensión de negocio | Sacarlos de `format`; granularidad como catálogo configurable | **Aprobada 2026-11-26** | domain-model.md §2 |
| Q-009 | `execution_mode` en `TestSpecification` | en la especificación · en la implementación (la especificación lo *deriva*) | En `TestImplementation`; también `EXECUTABLE_SCRIPT` sale de `TestFormat` | **Aprobada 2026-11-26** | domain-model.md §2 |
| Q-010 | `requirement_test_links` y `acceptance_criteria_test_links` juntos pueden contradecirse | ambas explícitas · una explícita y la otra derivada | Enlace al requisito solo si no hay criterio; si hay criterio, el del requisito se deriva | **Aprobada 2026-11-26** | domain-model.md §2 |
| Q-011 | Posición de la IA: ¿«AI Orchestration Layer» *encima* de Application (diagrama A) o agentes como *cliente* más, igual que NiceGUI/API/CLI (diagrama B)? | A · B | B (es lo que exige P5); la orquestación es un adaptador o un sistema externo | **Aprobada 2026-11-26** | domain-model.md §2 |
| Q-012 | ¿La re-ejecución que verifica una corrección externa queda dentro del alcance? | sí · no | Sí: verificar es probar; corregir es lo único externo | **Aprobada 2026-11-26** | domain-model.md §2 |
| Q-013 | ¿La disposición de captura (secciones/pestañas) es un agregado propio o parte del `FieldSchema`? | propio · parte del esquema | Parte del esquema mientras haya un solo formulario por formato (P10) | **Aprobada 2026-11-27**: dos agregados, `FieldSchema` (campos + disposición de captura, versionado) y `DocumentTemplate` (salida); el Diseñador edita ambos | domain-model.md §3.2 |
| Q-014 | ¿`RequirementFormat`/`TestFormat` pasan de enumeración cerrada a catálogo de esquemas versionados? | enum · catálogo | Catálogo (builtin + usuario) | **Aprobada 2026-11-27**: catálogo versionado; «Requisito» e «Historia de usuario» son sus primeros esquemas incorporados | domain-model.md §3.2 |
| Q-015 | ¿Se aprueba *Exploración y descubrimiento* como contexto del núcleo y P11 «Explorar primero, formalizar después»? | sí · no | Sí | **Aprobada 2026-11-26** | domain-model.md §4 |
| Q-016 | Nombre del paquete raíz en `src/` | `ltw` · `feid_aqe` · `feid_quality` | `feid_quality` | **Aprobada 2026-11-26** | ADR-0002 |
| Q-017 | Verificación de R1–R8 | `import-linter` · `tach` · pruebas propias · revisión | `import-linter` | **Aprobada 2026-11-26** | ADR-0002 |
| Q-018 | `Environment` y `Dataset`: ¿dentro de `execution` o módulo propio de recursos? | execution · módulo propio | `execution` hasta que crezcan | Abierta | source-structure.md |
| Q-019 | Versión mínima de Python en los entornos destino | 3.10 · 3.11 · 3.12 | 3.11 | **Aprobada 2026-11-26**: mínimo 3.11, pruebas en 3.11–3.14 | ADR-0003 |
| Q-020 | Prueba técnica: SQLAlchemy + `python-tds` contra Azure SQL | dialecto de terceros · adaptador propio | Dialecto propio mínimo sobre `python-tds` (CR-26, 2026-12-01) | Resuelta | ADR-0003 |
| Q-021 | Bloqueo de dependencias | `uv` · `pip-tools` | `uv` (solo en desarrollo) | Abierta | technology-stack.md |
| Q-022 | Alcance de la política de conectividad | instalación · proyecto · ambos | Instalación + ajuste por proyecto que solo restringe | **Aprobada 2026-11-26** | technology-stack.md §4 |
| Q-023 | Navegación web: páginas independientes o SPA con `ui.sub_pages` | páginas · SPA | SPA: el marco se dibuja una vez | **Aprobada 2026-11-26** (sujeta a prueba técnica) | source-structure.md §3.1 |
| Q-024 | Lo importado (Postman, Bruno, Insomnia, HAR) entra a Colecciones: ¿cómo se relaciona con los Componentes y ambientes del proyecto? ¿Una colección importada es solo un conjunto de peticiones, o cada host/servidor se reconoce como un componente con su ambiente (como «Registrar componente» con un origen nuevo)? ¿Y una colección sin proyecto? | a) solo colección · b) proponer componente y ambiente por host al importar · c) mapeo manual después | Pendiente de análisis (antes de WB-10) | Abierta | backlog-cierre-refactor.md (WB-10) |
| Q-006 | `AGENTS.md` hoy documenta el protocolo `ltw.spec/1` para agentes *usuarios* del producto; por convención es el archivo de instrucciones para agentes *que trabajan en el código*. ¿Se separan? | mover protocolo a `docs/agent/` · mantener | Separar (sin tocar hasta aprobar) | Abierta | — |
