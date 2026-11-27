# Master Project Context — LTW 2.0

| | |
|---|---|
| **Propósito** | Documento rector del rediseño. De él se derivan las reglas permanentes para agentes, los documentos de arquitectura, los ADR y, al final, la implementación. |
| **Alcance** | Visión, identidad, principios, restricciones, hipótesis de dominio y forma de trabajo. No contiene diseño detallado. |
| **Estado** | `UNDER_REVIEW` — redactado a partir del prompt de arquitectura del propietario (2026-11-26). |
| **Denominación** | *LTW 2.0* es el nombre provisional de trabajo. Candidatos: FEID-AQE, FEID-ASE, FEID-QE, FEID-SQE, FEID-SVA. **No se renombra nada** (archivos, paquetes, UI) sin decisión explícita. |

![Estructura de conocimiento](diagrams/knowledge-structure.svg)

---

## 1. Postura de diseño (restricción del propietario)

1. **El diseño parte del deber ser.** Se modela el dominio objetivo desde sus conceptos, invariantes, ciclos de vida y contratos — no desde las pantallas, tablas, endpoints ni archivos actuales.
2. **El código existente es fuente de requisitos y de activos, no de arquitectura.** Dice *qué capacidades* deben sobrevivir y *qué piezas* podrían reutilizarse; no dice *cómo* debe ser el sistema.
3. **La convergencia se mide, no se busca.** Tras diseñar, se contrasta con el código (matriz de brechas). Donde converge, se conserva; donde no, es el código el que se ajusta.
4. **El problema actual es de diseño, no de desarrollo.** La implementación viene después y por etapas (Strangler Fig), nunca como reescritura total por defecto.

## 2. Visión

Una plataforma de **ingeniería y aseguramiento de calidad de software, nativamente integrada con IA**, que gestiona la trazabilidad desde la necesidad de negocio hasta la evidencia de cumplimiento, con participación de humanos y agentes en igualdad de reglas.

No es solo (aunque las incluye como capacidades): un cliente HTTP, un repositorio de casos, un gestor de historias, un ejecutor, un generador de reportes ni un chatbot. **Sí es, además, un banco de trabajo integral** (P13, 2026-11-27): desde ella se hace todo lo trivial de probar —armar y lanzar una petición, guardarla, ponerle aserciones, cambiar de ambiente, ver el historial— sin salir a Postman, Bruno o SoapUI. No pretende reemplazarlas por completo.

Ciclo cubierto: identificación → especificación → refinamiento → validación → criterios de aceptación → diseño de pruebas → materialización → automatización → ejecución → evaluación → defectos → evidencia → reportería → cobertura → impacto → mejora continua.

**Ciclo cerrado de calidad.** El ciclo no termina al detectar un defecto, sino cuando hay evidencia de que se corrigió y de que la corrección no introdujo regresiones en el alcance evaluado. La corrección del código la realizan agentes externos (p. ej. FEID-MAS, Claude Code, Codex); la plataforma es dueña del defecto, de la solicitud de corrección y de la verificación.

La materialización del propio software (más allá de sus pruebas) es una **extensión potencial**, no un requisito: la arquitectura no debe impedirla, pero no se diseña hoy.

### 2.1 Frontera de alcance (restricción del propietario, 2026-11-26)

El producto se ocupa **solo de pruebas y calidad**. Dentro: especificar, diseñar, materializar y ejecutar pruebas, evaluar resultados, **detectar, documentar y reportar defectos**, y como máximo **entregarlos** a un sistema externo. Fuera: desarrollar o corregir el software (eso lo hace otra solución, agéntica o humana). El sistema bajo prueba es algo que se *referencia*, no algo que se gestiona.

Usuarios del día a día: tester, certificador, desarrollador, product owner. La herramienta debe ser **flexible, poco burocrática y útil en el trabajo diario**; la riqueza del modelo no puede traducirse en formularios obligatorios.

### 2.2 Conectividad (restricción del propietario, 2026-11-26)

La solución debe funcionar **igual de bien en entornos cerrados que en entornos abiertos**. La conectividad no es binaria («con» o «sin» Internet) sino **por servicio**: un cliente puede permitir Azure AI Foundry y prohibir Azure SQL. Consecuencias:

- **El núcleo funciona sin red**: requisitos, diseño, ejecución contra los sistemas bajo prueba, trazabilidad, evidencia y reportes.
- **Cada servicio externo es un conector opcional** (almacenamiento compartido, modelos de IA, gestores de defectos, servidores MCP, descarga de navegadores), que se habilita y autoriza **por separado**. Autorizar uno no autoriza los demás.
- Si un conector está disponible y autorizado, se aprovecha al máximo; si no, hay una alternativa local o la función se oculta con una explicación, nunca un error.
- La instalación puede ser sin conexión (paquete con todas las dependencias) o con conexión (`pip` normal).

## 3. Ecosistema

| Proyecto | Rol | Relación con LTW 2.0 |
|---|---|---|
| **FEID** | Integración y representación semántica de datos; componentes LEGO, metadatos, modelos dinámicos | Coherencia conceptual (metamodelo, plantillas, composición). Dependencia **no asumida**. |
| **FEID-MAS** | Orquestación multiagente; agentes, skills, herramientas, contratos | Destinatario natural de los defectos entregados (corrección fuera del alcance) y candidato a infraestructura de orquestación. Dependencia **no asumida**; la frontera es un contrato. |

## 4. Principios arquitectónicos

Restricciones del propietario (no se discuten salvo que él las reabra):

| # | Principio | Enunciado corto |
|---|---|---|
| P1 | Domain First | El concepto de dominio precede a su persistencia, UI o API. |
| P2 | Independencia metodológica | Una historia de usuario es *una representación* de una necesidad, no la necesidad. Sin entidades por formato. |
| P3 | Especificación ≠ materialización | Necesidad ≠ especificación ≠ verificación ≠ implementación ≠ ejecución ≠ resultado ≠ evaluación ≠ evidencia. |
| P4 | AI-Native | La IA es transversal a los artefactos, no un módulo aparte. |
| P5 | Paridad humano-agente | Una sola implementación por operación de negocio; la IA no tiene vía privilegiada (validación, permisos, auditoría, versiones, aprobaciones). |
| P6 | Human-in-the-Loop configurable | Políticas de autonomía por tipo de acción, no aprobación universal ni autonomía universal. |
| P7 | API-First / Capability-First | Capacidades expuestas por contratos a UI, API, CLI, agentes, MCP. |
| P8 | Extensibilidad controlada | Nuevos tipos/formatos/motores/proveedores sin tocar el núcleo, sin abstracciones vacías de semántica. |
| P9 | Modularidad pragmática | Monolito modular; DDD/Clean/Hexagonal aplicados con criterio; sin capas vacías. |
| P10 | Baja fricción | Captura mínima (identidad + título), enriquecimiento progresivo (humano o agente), valores por defecto razonables. Ninguna clasificación bloquea el trabajo. |
| P11 | Explorar primero, formalizar después *(aprobado 2026-11-26)* | El ciclo admite dos puertas: de arriba hacia abajo (requisito → prueba) y de abajo hacia arriba (exploración → promoción). Ninguna es de segunda. |
| P12 | Conectividad opcional y granular | El núcleo funciona sin red; cada servicio externo es un conector opcional, autorizado por separado y aprovechado al máximo cuando está disponible (§2.2). |
| P13 | Banco de trabajo *(aprobado 2026-11-27)* | Lo suelto es de primera clase: una petición sin guardar, una guardada sin caso de prueba y una ejecución aislada no exigen especificación, suite ni plan. Una petición guardada es una `TestImplementation` (con caso de prueba y aserciones opcionales) que se vuelve prueba al ponerle una aserción, sin copiarse a otro lado. En lo trivial, la experiencia no es peor que la de un cliente HTTP dedicado. |

Reglas transversales: identificadores en inglés (clases, módulos, tablas, enums); prosa y documentación en español técnico.

## 5. Hipótesis de dominio (a validar en Domain Foundation)

Columna vertebral preliminar: `Requirement` → `AcceptanceCriterion` → `TestSpecification` → `TestImplementation` → `TestExecution`.

Conceptos a evaluar (entidad, agregado, VO, evento, política, proyección o nada): Feature, Component, TestStep, TestWorkflow, TestSuite, TestPlan, TestExecutionItem, TestResult, TestEvaluation, Evidence, Defect, RemediationRequest, RemediationAttempt, DefectVerification, Environment, Dataset, Template, Actor, Agent, AgentRun, AgentAction, ChangeProposal, Approval, AuditEvent.

Dimensiones del dominio (no una jerarquía única): organizacional (Organization, Workspace), de negocio (Product, Feature), estructural (System, Component), temporal (Project, Release), conectadas por el **conocimiento de ingeniería** (requisitos, pruebas, evidencia, defectos).

Ejes que no deben compartir un único `status`: ciclo de vida del artefacto, automatización, ejecución, resultado, evaluación, aprobación.

Todo lo de esta sección son **hipótesis**; ninguna está aprobada.

## 6. Forma de trabajo

- El asistente actúa como **contraparte arquitectónica**: cuestiona, detecta contradicciones, presenta alternativas y recomienda una.
- Cada afirmación sobre el sistema actual se clasifica: **hecho comprobado** (con ruta/línea), **inferencia**, **riesgo**, **hipótesis**, **recomendación**.
- Un tema por iteración. Formato de conversación: encuadre conceptual breve → diagrama → tabla de responsabilidades o taxonomía → contrato/ejemplo si aplica → **una decisión** para el propietario.
- Las decisiones se registran como ADR en `decisions/`. Ningún ADR pasa a `ACCEPTED` sin aprobación explícita.
- Durante las fases de diseño: no se refactoriza, no se cambian esquemas, UI, dependencias ni directorios de código; no hay commits ni pushes sin autorización.
- Una entidad no está diseñada porque tenga campos: falta su identidad, comportamiento, ciclo de vida, relaciones e invariantes.

## 7. Fases

Ajuste respecto del prompt original: el descubrimiento del código **no precede** al diseño del dominio; corre en una pista separada y solo alimenta la matriz de brechas y el inventario de capacidades a preservar.

| Fase | Pista | Entregable |
|---|---|---|
| 0 — Marco rector | Deber ser | Este documento, índice, registro de preguntas, ADR-0001 |
| 1 — Domain Foundation | Deber ser | Glosario, contextos delimitados, modelo de dominio, ciclos de vida, trazabilidad |
| 0b — Inventario as-is | Evidencia | Capacidades existentes y activos reutilizables, **sin propuestas de diseño** |
| 2 — Contraste | Ambas | Matriz de brechas y clasificación KEEP / ENCAPSULATE / REFACTOR / REDESIGN / REPLACE / REMOVE |
| 3 — Persistence Foundation | Deber ser | Modelo lógico y físico, versionamiento, auditoría |
| 4 — Application Foundation | Deber ser | Casos de uso, catálogo de capacidades, políticas |
| 5 — Execution Architecture | Deber ser + activos | Contrato de ejecución, adaptadores de motores, evidencias |
| 6 — AI & Multi-Agent | Deber ser | Agentes, skills, contexto, autonomía, frontera con FEID-MAS |
| 7 — Presentation | Deber ser + activos | Sistema de diseño, componentes, asistente contextual |
| 8 — Migración | Implementación | Strangler Fig, migración de datos, retiro de legado |

## 8. Instrucción final

Comprender el dominio antes de diseñar tablas; las capacidades antes de diseñar agentes; las invariantes antes de implementar operaciones; las relaciones antes de la trazabilidad; el gobierno antes de conceder autonomía a la IA. El objetivo no es producir más código, sino una base arquitectónica sólida y sostenible.
