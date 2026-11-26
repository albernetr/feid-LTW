# Stack tecnológico — LTW 2.0

| | |
|---|---|
| **Propósito** | Tecnologías por capa de la arquitectura (ADR-0002), elegidas para funcionar tanto en entornos cerrados como abiertos (§2.2 del documento rector, P12). |
| **Alcance** | Producción, desarrollo y distribución. |
| **Estado** | `ACCEPTED` (2026-11-26) — ver [ADR-0003](decisions/ADR-0003-technology-stack.md). |

![Stack tecnológico](diagrams/technology-stack-v0.svg)

## 1. Criterios de selección

1. **El núcleo funciona sin Internet** y cada servicio externo es un conector opcional (P12): ninguna tecnología puede *exigir* red.
2. **Python puro o ruedas precompiladas** para Windows y Linux; sin compiladores ni controladores del sistema operativo en el equipo destino.
3. **Madurez y mantenimiento activo**: proyectos con años de uso y comunidad grande.
4. **Pocas piezas**: si una dependencia ya viene incluida (p. ej. FastAPI dentro de NiceGUI), se aprovecha antes de agregar otra.
5. **Encaja en el hexágono**: el dominio no depende de ningún framework.

## 2. Stack por capa

| Capa | Tecnología | Estado | Motivo |
|---|---|---|---|
| Lenguaje | Python ≥ 3.11, probado en 3.11, 3.12, 3.13 y 3.14 | Ajuste | `StrEnum`, `tomllib` y mejor rendimiento. Mínimo 3.11 por los entornos destino (Q-019). La matriz de pruebas debe confirmar que todas las dependencias tienen ruedas para 3.14. |
| Dominio | Biblioteca estándar: `dataclasses`, `enum`, `typing` | Mantener | Dominio puro, sin frameworks (R1). |
| Contratos de aplicación | **Pydantic v2** | Nuevo (ya llega como dependencia de FastAPI) | Contratos de entrada y salida de cada capacidad, con JSON Schema generado para la API, MCP y los agentes. |
| Esquemas dinámicos (`FieldSchema`) | `jsonschema` | Mantener | Valida los atributos definidos por el usuario, que no se conocen en tiempo de compilación. |
| Interfaz web | **NiceGUI 3.x** | Mantener | Ver §3. |
| API HTTP | FastAPI (el mismo servidor de NiceGUI) | Mantener | La web y la API comparten proceso y puerto; no hace falta otra dependencia. |
| CLI | `argparse` (biblioteca estándar) | Mantener | Sin dependencias. |
| MCP | Implementación propia sobre `httpx` | Mantener | Ya existe (`app/mcp_client.py`); se revalúa el SDK oficial cuando haga falta exponer un servidor completo. |
| Persistencia | **SQLAlchemy 2.x (Core)** + **Alembic** | Nuevo | Un solo código para SQLite y Azure SQL, transacciones, concurrencia optimista y migraciones versionadas. Hoy cada base tiene su SQL a mano. |
| Bases de datos | SQLite (local, por defecto) · Azure SQL / SQL Server (equipo) | Mantener | |
| Controlador SQL Server | `python-tds` (Python puro) | Mantener, validar | No exige ODBC instalado, algo clave en equipos cerrados. Integrarlo con SQLAlchemy requiere una prueba técnica (Q-020). |
| Cliente HTTP | `httpx` + `truststore` | Mantener | `truststore` usa el almacén de certificados del sistema: imprescindible con inspección TLS corporativa. |
| Motor de UI | Playwright | Mantener, ajustar | Sin conexión: usar el navegador **ya instalado** (Edge en Windows, mediante `channel`) o navegadores preaprovisionados en `PLAYWRIGHT_BROWSERS_PATH`. |
| Secretos | `keyring`, con variables de entorno como alternativa | Mantener | En Linux sin servicio de secretos, `keyring` no funciona; el respaldo por variable de entorno ya existe. |
| Documentos | `python-docx`; PDF mediante la impresión de Playwright | Mantener | El PDF no necesita otra dependencia. |
| IA | Adaptadores por **protocolo** (compatible OpenAI, Anthropic, Ollama) con perfiles | Mantener | Local o endpoint interno por defecto; la nube solo con `allow_cloud` (ya existe en `app/llm.py`). El producto funciona sin IA. |
| Eventos | Bus en proceso + tabla *outbox* | Nuevo (código propio, pequeño) | Sin broker externo (P9, P12). |
| Programación | Proceso *worker* propio (el `scheduler` actual) | Mantener | |
| Observabilidad | `logging` en JSON lines | Mantener | Sin telemetría saliente. |

## 3. NiceGUI: qué es y si conviene

**Qué es.** Un framework para construir interfaces web escribiendo solo Python. El servidor es FastAPI/Starlette con Uvicorn; el navegador muestra componentes Vue 3 + Quasar; los dos se comunican por WebSocket (socket.io). Cada pantalla se declara en Python y el estado vive en el servidor.

**Frente a la restricción de red.** Los archivos JavaScript y CSS de Vue y Quasar vienen dentro del paquete de Python y se sirven localmente: NiceGUI **no necesita una CDN**. La única dependencia externa encontrada en la v1 es propia: `html2canvas-pro` se carga desde `cdn.jsdelivr.net` (`app/pages/common.py:164`). En un equipo cerrado, esa captura de pantalla falla. Corrección: incluir el archivo dentro del paquete.

| Alternativa | Frente a NiceGUI |
|---|---|
| SPA (React o Angular) + FastAPI | Más control visual, pero agrega un segundo lenguaje, Node.js para compilar y un equipo con otro perfil. Los archivos compilados sí funcionan sin conexión. Solo se justificaría con una necesidad de interfaz que NiceGUI no pueda cubrir. |
| Reflex | Necesita Node/Bun y descargas al compilar o ejecutar: **incompatible** con equipos cerrados. |
| Streamlit | Pensado para tableros y análisis; se queda corto para un espacio de trabajo con muchas pantallas y estado. |
| Flet (Flutter) | Otro modelo de interfaz y un ecosistema más pequeño; no aporta nada frente a NiceGUI aquí. |

**Recomendación: conservar NiceGUI**, bajo cuatro condiciones:

1. Es solo un **punto de entrada** (`entrypoints/web/`). No contiene lógica de negocio y solo llama a `capabilities` (R4). Si algún día hubiera que reemplazarlo, el impacto queda acotado a esa carpeta.
2. Tiene su **propio sistema de diseño** (`entrypoints/web/design_system/`): componentes reutilizables, para que las pantallas no repitan controles.
3. **Cero recursos externos**: todo script, fuente o icono va dentro del paquete; una prueba lo verifica.
4. **Versión fijada** (`>=3,<4`) y actualizaciones deliberadas, con los patrones problemáticos ya conocidos documentados (p. ej. `refreshable` y foco del teclado).

Riesgo conocido: el estado por cliente vive en el servidor. Es adecuado para uso local o de equipo, no para cientos de usuarios simultáneos, que tampoco es el caso de uso.

## 4. Conectores y política de conectividad

![Conectividad por servicio](diagrams/connectivity-v0.svg)

Cada servicio externo entra por un **puerto** con uno o varios adaptadores, y se registra como un **conector**: tipo, destino, autenticación (`SecretRef`), estado (*disponible*, *no autorizado*, *no alcanzable*) y **política de datos** (qué puede salir hacia él).

| Conector | Alternativa local (siempre disponible) | Adaptadores externos |
|---|---|---|
| Almacenamiento | SQLite + exportar/importar paquetes | Azure SQL / SQL Server compartido |
| Modelo de IA | Sin IA, u Ollama / LM Studio / vLLM local | Azure AI Foundry, OpenAI, Anthropic, endpoint interno |
| Entrega de defectos | Exportar (`ltw.failure/1`, Markdown, archivo) | Azure DevOps, Jira, FEID-MAS |
| Navegador de pruebas UI | Edge/Chrome ya instalado | Descarga de Chromium por Playwright |
| Servidores MCP | — | Los que configure el usuario |

**Hechos de la v1**: ya permite elegir SQLite o Azure SQL y sincronizarlos (`app/storage_config.py`, `app/storage_sync.py`), y trae perfiles de IA locales y en la nube, incluido Foundry (`app/llm.py:21-30`). Por eso tu caso actual (Foundry sí, Azure SQL no) ya funciona. La brecha: la autorización es un único interruptor `allow_cloud` que habilita **cualquier** destino no local (`app/llm.py:155`), no hay vista central de conexiones y no hay política de qué datos salen.

Política (**aprobada 2026-11-26**, Q-022): **por instalación**, con ajuste **por proyecto que solo puede restringir**. Un proyecto de un cliente que prohíbe enviar datos a la nube no puede usar Foundry aunque la instalación lo tenga habilitado.

## 5. Distribución

| Pieza | Propuesta |
|---|---|
| Paquete | Rueda `feid-quality` construida desde `pyproject.toml`. Con conexión: `pip install feid-quality` desde el índice que corresponda. |
| Dependencias (sin conexión) | **Wheelhouse**: todas las ruedas para cada plataforma y versión de Python destino, generadas en una máquina con conexión e instaladas con `pip install --no-index --find-links <carpeta>`. |
| Navegadores | Por defecto, el navegador ya instalado (Edge o Chrome); como alternativa, un paquete de navegadores preaprovisionado. |
| Ejecutable | PyInstaller (ya existe, `scripts/build_exe.bat`) como alternativa para equipos donde no se pueda usar pip. |
| Instalador | Hoy `scripts/install.bat` descarga desde PyPI y ejecuta `playwright install`: **no funciona sin conexión**. Debe reemplazarse por la instalación desde el wheelhouse. |

## 6. Herramientas de desarrollo (no viajan al destino)

`pytest`, `ruff` (estilo y formato), `mypy` (tipos), `import-linter` (R1–R8). Para dependencias y bloqueo de versiones, `uv` o `pip-tools` (Q-021).

## 7. Preguntas abiertas

- ~~Q-019~~ Resuelta: mínimo 3.11; matriz de pruebas 3.11–3.14.
- Q-020 Prueba técnica: SQLAlchemy con `python-tds` contra Azure SQL.
- Q-021 Herramienta de bloqueo de dependencias (`uv` o `pip-tools`).
- ~~Q-022~~ Resuelta: instalación + ajuste por proyecto que solo restringe.
