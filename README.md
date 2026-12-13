# Local Test Workspace

![Pruebas](https://github.com/albernetr/feid-LTW/actions/workflows/tests.yml/badge.svg?branch=develop)

Aplicación local (Python + NiceGUI) para importar contratos OpenAPI/Swagger, definir ambientes, crear casos de prueba API y UI (Playwright), agruparlos en suites encadenadas, programarlos y exportar/importar el trabajo de forma segura.

## Qué tan maduro está cada parte

> **Aviso de responsabilidad.** LTW se entrega tal cual, sin garantía (ver [LICENSE](LICENSE), MIT). Pruébalo solo contra sistemas propios o autorizados, revisa siempre lo que una suite o un agente va a hacer antes de confiar en el resultado, y úsalo bajo tu propia responsabilidad.

Esto no es "¿funciona?" — es "¿se probó contra algo real, más de una vez, con fallos reales encontrados y corregidos?". Se muestra también dentro de la aplicación (Inicio).

| Nivel | Qué significa | Incluye |
|---|---|---|
| 🟢 **Estable** | Probado contra sistemas reales, con pruebas automáticas y fallos reales encontrados y corregidos. | Motor de aserciones y ejecución de casos API (26 tipos) · Protocolo para agentes (`ltw.spec`/`ltw.report`/`ltw.failure`) · Importar contratos OpenAPI (archivo, URL, Swagger UI/Redoc/FastAPI) · Exploración automática de contratos · Importar/Exportar del workspace · Seguridad de secretos |
| 🟡 **Beta** | Funciona y tiene pruebas, pero con menos uso real sostenido o un límite conocido que conviene vigilar. | Suites y flujos con enriquecimiento entre componentes · Observador de interfaces (el tap/proxy en vivo, más que aprender del historial) · Mocks locales (un servidor que responde como el contrato de un componente, con escenarios, retardos y plantillas) · Resumen ejecutivo y reporte de estatus · Banco de trabajo con API, UI y conversaciones en la misma pantalla · Cliente tipo Postman en el banco (colecciones con carpetas, importar/exportar Postman · Bruno · Insomnia · HAR, autenticación Basic/API Key/OAuth2, cookies, certificado de cliente y proxy, código de la petición en 7 lenguajes, búsqueda Ctrl+K) · Actualización automática de token por petición HTTP · Componentes creados manualmente sin contrato · Módulos y Funcionalidades (agrupación por dominio y trazabilidad de negocio) · Componentes con múltiples ambientes y backend+frontend a la vez · Conversaciones con un bot paso a paso (retomar, plantillas, guardar como flujo) · Consecutivos con nombre (`{{seq:nombre}}`) y consecutivo propio de un flujo (`seq_start`) · Conjuntos de datos (subidos o armados a mano) y `{{random:conjunto.columna}}` · Sorteos en un Flujo (misma fila de datos para todos los pasos) y ejecutar/generar N conversaciones · Ver evidencia en pestaña nueva y guardarla en una carpeta propia configurada de antemano · Video real (Playwright) en Casos UI, a demanda por caso · Captura de pantalla por paso en Casos UI, a demanda por caso |
| ⚪ **Experimental** | Usable, pero la calidad depende de algo fuera de LTW (el modelo que conectes) o de un uso que casi no se ha probado. | Asistente con modelo de lenguaje (depende del modelo que conectes; en el banco propone y pide tu confirmación para enviar, importar un contrato o guardar en una colección) · Programaciones de larga duración sin supervisión · Actualización automática de token por comando del sistema · Casos UI con sesión «Extensión de Chrome (MCP)» (depende de Node.js y de una extensión de navegador de terceros) · Captura de pantalla y video del propio Banco de trabajo (depende de html2canvas/MediaRecorder del navegador; el video es una sucesión de fotos, no una grabación fluida) |

Detalle de límites conocidos por sección: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Instalación (Windows, con Python 3.11+ ya instalado)

La solución está orientada a **Windows** y asume que **Python 3.11 o superior está instalado y en el PATH** (`python --version`).

```bat
scripts\install.bat      :: crea .venv, instala dependencias y Chromium de Playwright
scripts\run.bat          :: abre http://127.0.0.1:8080
scripts\scheduler.bat    :: (opcional, otra ventana) activa las programaciones
scripts\test.bat         :: ejecuta la batería de pruebas
```

Opcional: **Node.js** (de [nodejs.org](https://nodejs.org)), solo si vas a usar la sesión «Extensión de Chrome (MCP)» de Casos UI — no hace falta para el resto de la aplicación.

Manual / Linux / macOS:

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
python run.py                # interfaz web
python run.py --scheduler    # scheduler (un proceso por workspace)
```

**Los datos** (base SQLite, `evidence\` y `logs\`) están en la carpeta `data` junto a la aplicación, que se crea sola: copiar la carpeta de la aplicación copia también el trabajo. Solo si esa carpeta no se puede escribir (p. ej. en `Program Files`) se usa `%LOCALAPPDATA%\FEID Quality`. Variables opcionales: `FEID_QUALITY_HOME` (otra carpeta de datos) y `LTW_PORT` (puerto, 8080 por defecto). Los secretos no van en la base: están en el Administrador de credenciales de Windows.

## Qué incluye

- **Proyectos**: todo recurso pertenece a un proyecto; la interfaz filtra por el proyecto activo.
- **Componentes**: las piezas desplegables de la solución (backend, frontend, o ambos a la vez). Se registran con lo mínimo (nombre, qué exponen, ambiente); el contrato OpenAPI 3 / Swagger 2 (JSON/YAML, archivo o URL; solo `$ref` locales, las externas se rechazan) se importa después como paso opcional y enriquece ese mismo registro — nunca crea uno duplicado ni toca el nombre.
- **Banco de trabajo**: todo en pestañas (peticiones API, pruebas UI, conversaciones, flujos y suites), con las pruebas, las colecciones y el historial a un lado y el inspector al otro. Explora sin proyecto y **convierte** lo explorado en pruebas.
- **Resumen ejecutivo y reporte de estatus**: semáforo, tendencia, qué falla y desde cuándo; exportable a HTML, PDF, Markdown o JSON. Ver el capítulo 13 del manual.
- **Asistente con modelo de lenguaje (opcional)**: tú conectas un modelo local (Ollama, Docker, LM Studio…) o uno en la nube con clave de API. Explica fallos y propone casos (17.6); argumenta si un caso API/UI o una conversación de Chat cumplen su objetivo y por qué, no solo el resultado mecánico de sus aserciones (13.3, 10.5); en Chat, además conduce la conversación él mismo hacia un objetivo, explora las ramas no tomadas, toma contexto de un .md/.txt/.csv, y se le puede hablar en cualquier momento («Hablale al Asistente») para darle una instrucción nueva o un archivo a mitad de una corrida en curso, sin reiniciar nada (10.5). En el banco (✦) trabaja sobre la petición abierta con herramientas: lee los contratos del proyecto, propone reglas y casos nuevos, y puede enviar la petición, importar un contrato o dejarla en una colección; **nunca ejecuta por su cuenta**: cada cambio es una propuesta y esas tres acciones piden tu confirmación cada vez. Apagado si no hay conexión válida.
- **Mocks**: un servidor local (127.0.0.1) que responde como el contrato de un componente: con la respuesta que fijaste en una colección, la última muestra observada o un ejemplo del contrato; con escenarios por operación («primero 503, luego 200»), retardos, reglas según la petición (query, cabecera o cuerpo) y plantillas con funciones en el cuerpo. Ver el capítulo 11.8 del manual.
- **Protocolo para agentes**: especificación de entrada `ltw.spec/1`, informe de fallos `ltw.failure/1` listo para que otro agente vaya al código, CLI (`python run.py --run spec.json`) y API local con token. Ver [AGENTS.md](AGENTS.md).
- **Casos API**: editor visual de headers, query, body, **26 tipos de aserción** (estado, tiempos, headers, JSONPath, tipos, longitud, regex, comparaciones numéricas, JSON Schema, contrato OpenAPI) y extracción de variables para encadenar.
- **Casos UI**: editor visual de pasos (13 acciones, 5 tipos de locator) y **grabador híbrido**: abre Playwright Codegen, importa un subconjunto vía AST (el script nunca se ejecuta) e informa lo no soportado.
- **Suites**: orden editable, política de fallo (continuar/detener), reintentos, variables compartidas, encadenamiento de respuestas y cancelación.
- **Programaciones**: diaria, lunes-viernes, semanal, única e intervalo; zona horaria IANA; política para ejecuciones perdidas; un único scheduler por workspace.
- **Historial y evidencias**: capturas siempre, trazas Playwright en fallos, descarga segura, retención configurable; también se puede ver en una pestaña nueva sin descargar o guardar a demanda en una carpeta propia configurada de antemano.
- **Importar/Exportar**: workspace, proyecto, flujos o casos (con dependencias), vista previa y transacción todo-o-nada.
- **Seguridad**: secretos en el almacén del sistema operativo (Windows Credential Manager), redacción en historial/exportaciones/logs, validación de variables sin resolver, ZIP endurecido, interfaz solo en `127.0.0.1`.
- **Diagnóstico**: paquete ZIP con versiones, conteos y logs sin secretos.

## Documentación

El manual de usuario completo (20 capítulos) se genera a partir de [docs/manual/src/](docs/manual/src/) con `python scripts/build_manual.py`, que produce `MANUAL_DE_USUARIO.md` y, en `docs/manual/`, las versiones HTML y PDF — no están versionadas en el repositorio (son binarios reconstruibles); se publican como adjuntos en los [Releases](https://github.com/albernetr/feid-LTW/releases) de este repositorio.

[USER_GUIDE.md](USER_GUIDE.md) · [AGENTS.md](AGENTS.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) · [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) · [CHANGELOG.md](CHANGELOG.md)

## Uso responsable

Ejecuta pruebas solo contra sistemas propios o autorizados. Los destinos pueden ser internos; no expongas esta aplicación a redes no confiables. Las capturas, trazas y respuestas del historial pueden contener datos sensibles: trátalos como información restringida.
