# 1. Introducción

## 1.1 ¿Qué es Local Test Workspace?

**Local Test Workspace** (LTW) es una aplicación que corre en tu propio equipo y te permite **especificar, probar, documentar y vigilar servicios web (APIs) y sitios web** sin escribir código. Con ella puedes:

- **Explorar** un servicio: enviar peticiones, mirar las respuestas y comparar una respuesta con la anterior.
- **Convertir lo que exploras en pruebas repetibles** con una respuesta esperada, para saber si algo cambió.
- **Encadenar pruebas** de varios componentes (backends, frontends) en un flujo: la respuesta de uno alimenta la petición del siguiente.
- **Probar interfaces web** en un navegador real, con pasos que se editan o se graban, y **conversar con chatbots** turno a turno.
- **Escribir historias de usuario y casos de prueba**, y vincularlos con las pruebas que los ejecutan.
- **Observar el tráfico real** entre componentes y enterarte cuando alguien cambia un formato sin avisar.
- **Reportar defectos** con su evidencia y entregarlos a Jira o Azure DevOps.
- **Programar** ejecuciones y **compartir** el trabajo con paquetes (ZIP) o una base de datos compartida.
- **Trabajar con agentes**: un agente entrega casos de prueba en un formato definido y recibe los fallos con lo necesario para ir directo al código.

> **Alcance.** LTW está pensada para **desarrollo y preproducción**. Funciona en **Windows** con **Python 3.11 o superior**. Todo corre en tu equipo: no hay servicio en la nube.

## 1.2 ¿Para quién es?

| Perfil | Qué hace con LTW |
|---|---|
| **Desarrollador** | Importa su contrato (OpenAPI), crea pruebas y flujos, comprueba sus cambios y entrega un paquete a quien probará. |
| **Tester / QA** | Recibe el paquete, cambia datos de entrada, crea lotes y regresiones, y reporta defectos. |
| **Product Owner / negocio** | Escribe historias, ejecuta los flujos acordados y revisa resultados en lenguaje claro. |
| **Responsable de integración** | Observa el tráfico entre componentes y vigila los cambios sin aviso. |
| **Agente (automatización)** | Entrega especificaciones `ltw.spec/1`, ejecuta por línea de comandos o API y recibe fallos `ltw.failure/1`. |

Las recetas paso a paso para cada perfil están en el [capítulo 16](#cap-16).

## 1.3 Lo que **no** es

- No es una herramienta de **pruebas de carga**: mide el tiempo de una llamada, no simula miles de usuarios.
- No lee tu **código fuente**; trabaja con lo que el servicio responde.
- No reemplaza a un servidor de integración continua: se ejecuta por línea de comandos y produce JUnit, pero no orquesta pipelines.
- No es un servicio alojado: cada instalación es **local**. Tiene **inicio de sesión** para que, cuando varias personas comparten la base de datos ([capítulo 15](#cap-15)), quede registrado quién creó y quién ejecutó cada cosa.

## 1.4 Qué tan maduro está cada parte

> **Aviso de responsabilidad.** LTW se entrega tal cual, sin garantía (licencia MIT). Pruébala solo contra sistemas propios o autorizados, revisa siempre lo que una suite o un agente va a hacer antes de confiar en el resultado, y úsala bajo tu propia responsabilidad.

Esto no mide «¿funciona?» sino «¿se probó contra algo real, más de una vez, con fallos encontrados y corregidos?». La misma información se muestra en **Inicio**.

| Nivel | Qué significa | Incluye |
|---|---|---|
| 🟢 **Estable** | Probado contra sistemas reales, con pruebas automáticas y fallos reales encontrados y corregidos. | Motor de aserciones y ejecución de casos API (26 tipos) · Protocolo para agentes (`ltw.spec` / `ltw.report` / `ltw.failure`) · Importar contratos OpenAPI (archivo, URL, Swagger UI/Redoc/FastAPI) · Exploración automática de contratos · Importar / Exportar del workspace · Seguridad de secretos (almacén del sistema, redacción) |
| 🟡 **Beta** | Funciona y tiene pruebas, pero con menos uso real sostenido o un límite conocido que conviene vigilar. | Suites y flujos con enriquecimiento entre componentes · Observador de interfaces (el tap/proxy en vivo, más que aprender del historial) · Mocks locales (un servidor que responde como el contrato de un componente, con escenarios, retardos y plantillas) · Resumen ejecutivo y reporte de estatus · Banco de trabajo con API, UI y conversaciones en la misma pantalla · Actualización automática de token por petición HTTP (proactiva por expiración y reactiva ante 401) · Componentes creados manualmente sin contrato (frontends, backends sin OpenAPI publicado) · Módulos (agrupación por dominio) y Funcionalidades (trazabilidad de negocio sobre Flujos) · Componentes con múltiples ambientes y backend+frontend a la vez · Conversaciones con un bot paso a paso (retomar, plantillas, guardar como flujo) · Consecutivos con nombre (`{{seq:nombre}}`) y consecutivo propio de un flujo (`seq_start`) · Conjuntos de datos (subidos o armados a mano) y `{{random:conjunto.columna}}` · Sorteos en un Flujo (misma fila de datos para todos los pasos) y ejecutar/generar N conversaciones |
| ⚪ **Experimental** | Usable, pero la calidad depende de algo fuera de LTW (el modelo que conectes) o de un uso que casi no se ha probado. | Asistente con modelo de lenguaje (la calidad depende del modelo que conectes; en el banco propone y pide confirmación para enviar, importar un contrato o guardar en una colección) · Programaciones de larga duración sin supervisión (sesiones cortas probadas, no días seguidos) · Actualización automática de token por comando del sistema (ejecución local sin supervisión) |

Límites conocidos, en detalle: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## 1.5 Cómo está organizado este manual

| Si quieres… | Ve a |
|---|---|
| Instalar y arrancar | [Capítulo 2](#cap-2) |
| Entender los conceptos básicos | [Capítulo 3](#cap-3) |
| Hacer tu primera prueba en 10 minutos | [Capítulo 5](#cap-5) |
| Conocer cada pantalla a fondo | Capítulos 6 al 14 |
| Compartir trabajo con otras personas | [Capítulo 15](#cap-15) |
| Ver ejemplos por perfil | [Capítulo 16](#cap-16) |
| Trabajar con agentes | [Capítulo 17](#cap-17) |
| Resolver un problema | [Capítulo 19](#cap-19) |
| Consultar tablas de referencia | [Capítulo 20](#cap-20) |

Los nombres de botones, pestañas y campos aparecen en **negrita**, tal como se ven en pantalla; el código, las rutas y los valores literales, en `este formato`.

---

# 2. Instalación y puesta en marcha

## 2.1 Requisitos

| Requisito | Detalle |
|---|---|
| Sistema operativo | **Windows** (probado en Windows 11). |
| Python | **3.11 o superior**, disponible en el `PATH` (compruébalo con `python --version`). |
| Navegador | Uno moderno (Chrome, Edge, Firefox) para usar la interfaz. |
| Chromium de Playwright | Para las pruebas UI, **Navegar** y **Grabar**. Lo descarga el instalador. |
| Node.js | Opcional: solo para la sesión **Extensión de Chrome (MCP)** de un ambiente ([capítulo 7](#cap-7)). Se descarga de [nodejs.org](https://nodejs.org). |

## 2.2 Instalación

1. Descomprime el paquete en una carpeta de tu elección (por ejemplo `C:\Herramientas\local-test-workspace`).
2. Haz doble clic en **`scripts\install.bat`**. El script comprueba la versión de Python, crea el entorno virtual `.venv`, instala las dependencias y descarga Chromium.
3. Espera el mensaje *«Instalacion completa»*.

> **Instalación manual** (si prefieres no usar el script):
> ```bat
> python -m venv .venv
> .venv\Scripts\activate
> pip install -r requirements.txt
> python -m playwright install chromium
> ```

## 2.3 Arrancar la aplicación

| Para… | Haz esto |
|---|---|
| Abrir la interfaz | Doble clic en **`scripts\run.bat`** (o `python run.py`). Se abre **http://127.0.0.1:8080** en tu navegador. |
| Activar las **programaciones** | En otra ventana, **`scripts\scheduler.bat`** (o `python run.py --scheduler`). Debe quedar abierta. |
| Ver todos los comandos | `python run.py --help` |
| Ejecutar las pruebas de la propia herramienta | **`scripts\test.bat`** |
| Generar el ejecutable | **`scripts\build_exe.bat`** (opcional; no incluye Chromium) |

La aplicación escucha **solo en tu equipo** (`127.0.0.1`). No la expongas a otras redes: el inicio de sesión con usuario de Windows confía en que quien abre el navegador es quien tiene la sesión abierta en **esa misma máquina**.

## 2.4 Primer inicio de sesión

Mientras no haya ninguna cuenta, la pantalla de entrada pide **crear la primera**: nombre, apellidos, correo y cómo vas a entrar, con una **contraseña** (8 caracteres o más) o con **tu usuario de Windows**, que se detecta solo y no pide contraseña.

Después, la pantalla ofrece:

- **Correo y contraseña**.
- **Usuario de Windows**: la primera vez pide completar tus datos.
- **Crear cuenta nueva**: con correo y contraseña.

Tu nombre aparece arriba a la derecha. Desde ahí, **Usuarios** lista las cuentas: puedes editarlas, cambiar tu contraseña (la llave, si entras con correo) y eliminarlas, salvo la última. Todas tienen el mismo acceso. **Cerrar sesión** vuelve a la pantalla de entrada. El **proyecto activo** es de cada persona.

## 2.5 Dónde se guardan los datos

Por defecto, en la carpeta `data` junto a la aplicación (se crea sola la primera vez). Si la carpeta de la aplicación no se puede escribir (por ejemplo, en `Program Files`), en tu perfil: `%LOCALAPPDATA%\FEID Quality`. Si defines `FEID_QUALITY_HOME`, se usa esa carpeta. **Inicio** muestra al pie cuál está en uso. Dentro:

| Ruta | Contenido |
|---|---|
| `feid_quality.sqlite3` | Toda la información: proyectos, especificación, pruebas, historial, observador, defectos. |
| `evidence\` | Capturas, trazas y videos. |
| `logs\` | Registro de la aplicación en formato JSON (con secretos ocultos). |
| `storage_config.json` | La conexión a Azure SQL, si la configuraste (sin la contraseña). |

Copiar la carpeta de la aplicación copia también tu trabajo. Los **secretos** (tokens, claves) **no** están en la base: se guardan en el **Administrador de credenciales de Windows**.

> **Si venías de la versión 1:** sus datos no se leen. Para traerlos, abre una vez esa carpeta de datos con el commit `d0294a3`, que los migra; después actualiza.

## 2.6 Variables de entorno opcionales

| Variable | Para qué sirve | Por defecto |
|---|---|---|
| `LTW_PORT` | Puerto de la interfaz | `8080` |
| `LTW_SHOW` | `0`: no abre el navegador al arrancar | `1` |
| `FEID_QUALITY_HOME` | Carpeta de datos alternativa (por ejemplo, una carpeta compartida) | la de 2.5 |
| `LTW_AGENT_TOKEN` | Token fijo para la API local de agentes | se genera uno y se guarda |
| `LTW_STORAGE_SECRET` | Clave de la sesión del navegador | un valor fijo local |
| `LTW_BACKEND` | `azure_sql` o `sqlite`: manda sobre lo elegido en **Base de datos** | lo elegido ahí (`sqlite`) |
| `LTW_AZURE_SQL_SERVER`, `LTW_AZURE_SQL_DATABASE`, `LTW_AZURE_SQL_USER`, `LTW_AZURE_SQL_PASSWORD`, `LTW_AZURE_SQL_PORT` | Conexión a Azure SQL ([capítulo 15](#cap-15)) | — (puerto 1433) |

Además, un secreto que no esté en el almacén del sistema se busca en la variable de entorno **con su mismo nombre**.

Ejemplo para usar otro puerto: `set LTW_PORT=8090` y luego `python run.py`.

## 2.7 Actualizar y desinstalar

- **Actualizar:** descomprime la nueva versión en otra carpeta y ejecuta `scripts\install.bat`. Copia además tu carpeta `data\` desde la versión anterior.
- **Desinstalar:** cierra la aplicación y borra su carpeta y la de datos. Los secretos quedan en el Administrador de credenciales (servicio `local-test-workspace`); bórralos desde ahí.

---

# 3. Conceptos clave

| Concepto | Qué es | Ejemplo |
|---|---|---|
| **Proyecto** | Agrupa todo lo de un mismo producto. Casi todo lo que ves pertenece al **proyecto activo**. | «Tienda en línea» |
| **Componente** | Una pieza de la solución: backend, frontend o ambos. Con contrato OpenAPI trae sus operaciones. Registrarlo no es obligatorio. | «Tienda API» |
| **Módulo** | Un dominio que agrupa componentes. | «Pagos» |
| **Funcionalidad** | Una capacidad de negocio que se valida con flujos. | «Comprar un producto» |
| **Ambiente** | Dónde se prueba: URL base, autenticación y variables. | «QA» → `https://qa.empresa.com` |
| **Historia de usuario** | Lo que se necesita, con sus **criterios de aceptación**. | «Recuperar contraseña» |
| **Caso de prueba** | El documento de lo que se verifica: precondiciones, pasos y resultado esperado. Lo implementa una prueba o un flujo. | «Solicitar con email válido» |
| **Prueba API** (caso API) | Una petición HTTP con sus aserciones. | «Ficha de usuario» |
| **Prueba UI** (caso UI) | Pasos en un navegador real. | «Login en la web» |
| **Conversación** | Una charla con un chatbot o API conversacional, turno a turno. | «Pedir una cita» |
| **Aserción** | Una regla sobre la respuesta. | `status = 200` |
| **Flujo** | Pruebas guardadas en orden. Cada paso puede ir a otro ambiente y **enriquecer** su petición con datos de pasos anteriores. | «Identidad → pedidos» |
| **Suite** | Un grupo de flujos y pruebas API que corre de una vez y da un solo resultado. No encadena nada entre sus miembros. | «Regresión» |
| **Exploración** | Lo que pruebas sin guardar. Queda en tu historial personal y **no cuenta**. | — |
| **Ejecución** | El resultado de correr algo guardado. **Cuenta** para cobertura, reportes y defectos, y queda en **Historial**. | — |
| **Colección** | Peticiones, pruebas UI o conversaciones que tienes a mano, propias o compartidas. Ejecutarlas nunca cuenta. | «Consultas de soporte» |
| **Programación** | La ejecución automática de un flujo. | «L–V 07:30» |
| **Defecto** | Un fallo reportado con su evidencia y su ciclo de vida. | `DEF-001` |
| **Variable** | Un valor con nombre. | `{{id}}` |
| **Secreto** | Un valor sensible guardado en el almacén del sistema. | `{{secret:TOKEN_QA}}` |
| **Campo volátil** | Un campo que cambia en cada llamada; se ignora al comparar. | `$.requested_at` |
| **Tap** | Un proxy ligero que observa el tráfico sin modificarlo. | `127.0.0.1:9101 → componente` |
| **Mock** | Un servidor local que responde como lo haría el contrato o el componente real. | `127.0.0.1:9201` |
| **Interfaz observada** | Una operación aprendida del tráfico. | `GET /api/users/{id}` |
| **Línea base** | La forma aceptada de una interfaz; lo que se aparte es un cambio. | — |

## 3.1 Cómo se relacionan

```
Proyecto
 ├─ Módulos ── Componentes (con contrato OpenAPI, o a mano)
 ├─ Ambientes ── variables, autenticación (secretos en el sistema)
 ├─ Historias de usuario ── criterios ── Casos de prueba
 │                                          └─ los implementan pruebas o flujos
 ├─ Pruebas API / UI / Conversaciones ── aserciones, extracciones
 ├─ Flujos ── pasos (prueba + ambiente + enriquecimiento)
 │    └─ Programaciones
 ├─ Suites ── flujos y pruebas API
 ├─ Observador ── taps, mocks, interfaces observadas
 └─ Historial de ejecuciones, evidencias y Defectos
Banco de trabajo: además, tu historial y tus colecciones (no necesitan proyecto)
```

## 3.2 Dos historiales distintos

| | Qué contiene | Dónde se ve |
|---|---|---|
| **Historial del banco** | Lo que exploras. Solo lo ves tú y no cuenta. | **Banco de trabajo**, panel izquierdo, **Historial** |
| **Historial de ejecuciones** | Los resultados de pruebas, flujos y suites guardados, incluidos los programados. | Menú **Historial** |

> **La regla.** Una prueba guardada y **sin cambios** cuenta al ejecutarla. Lo demás es exploración.

---

# 4. Recorrido por la interfaz

![Pantalla de inicio](img/01-inicio.png)

## 4.1 Elementos comunes

- **Encabezado.** A la izquierda, **☰** muestra u oculta el menú. A la derecha, el botón del **tema** (sol, luna o automático: **Como el sistema**, **Claro** u **Oscuro**; se aplica al instante y se recuerda para ti, también en la pantalla de inicio de sesión), el selector **Proyecto activo** (o **Crear primer proyecto**) y tu nombre, con **Usuarios** y **Cerrar sesión**.
![El Banco de trabajo con el tema oscuro](img/64-modo-oscuro.png)

- **Menú lateral.** **Inicio**, **Resumen** y **Banco de trabajo** están siempre a la vista; el resto se agrupa en secciones que se abren con un clic.

| Sección | Opción | Para qué sirve |
|---|---|---|
| — | **Inicio** | Estado del proyecto, primeros pasos y últimas ejecuciones. |
| — | **Resumen** | Semáforo, qué falla y desde cuándo; exporta el reporte de estatus. |
| — | **Banco de trabajo** | Probar, guardar y componer: peticiones, pruebas UI, conversaciones, flujos y suites. |
| **Proyecto** | **Proyectos** | Crear, seleccionar, deshabilitar y eliminar proyectos; sus identificadores. |
| | **Módulos** | Agrupar componentes por dominio. |
| | **Componentes** | Registrar backends y frontends, importar su contrato y explorarlo. |
| | **Ambientes** | Ambientes, variables, sesiones y secretos. |
| **Especificación** | **Historias de usuario** | Historias con criterios de aceptación. |
| | **Casos de prueba** | Los documentos de lo que se prueba. |
| | **Diseñador de plantillas** | El formato de los documentos. |
| **Pruebas** | **Casos API**, **Casos UI**, **Conversaciones** | El Banco de trabajo enfocado en un solo tipo. |
| | **Funcionalidades** | Capacidades de negocio y los flujos que las validan. |
| | **Flujos** | La lista de flujos: ejecutar, duplicar, eliminar. |
| | **Suites** | La lista de suites. |
| **Automatización** | **Observador** | Taps, mocks, catálogo de interfaces y cambios. |
| | **Programaciones** | Ejecuciones automáticas de flujos. |
| | **Variables y secuencias** | Variables integradas y consecutivos. |
| | **Conjuntos de datos** | Valores de referencia para `{{random:conjunto.columna}}` y los sorteos. |
| | **Integraciones** | Gestores (Jira, Azure DevOps) y sus conexiones con el proyecto. |
| **Resultados** | **Historial** | Ejecuciones y evidencias. |
| | **Defectos** | Los defectos del proyecto, su verificación y su entrega. |
| | **Importar / Exportar** | Paquetes ZIP, diagnóstico y reinicio. |
| **Reportes** | Seis reportes | Historias de usuario, casos de prueba, casos ejecutables, suites, evidencias y matriz de trazabilidad. |
| **Configuraciones** | **Modelos de IA** | Los modelos de lenguaje y cuál está en uso. |
| | **Base de datos** | SQLite o Azure SQL, llevar datos de una a otra, carpeta de evidencia y memoria del asistente. |

- **Menú compacto.** En el **Banco de trabajo** (también como **Casos API**, **Casos UI** y **Conversaciones**) y en la página de un componente, el menú se reduce a iconos y **se expande al pasar el ratón**.

![Menú expandido al pasar el ratón en el Banco de trabajo](img/27-menu-expandido.png)

- **Mensajes.** Las confirmaciones aparecen en verde; los errores, en rojo, con lo que hay que corregir. Eliminar, purgar o reiniciar pide confirmación.

## 4.2 Orden recomendado de trabajo

1. **Proyectos** → crea o elige uno.
2. **Ambientes** → registra dónde se prueba.
3. **Componentes** → regístralos e importa su contrato (opcional, pero útil).
4. **Banco de trabajo** → explora y guarda pruebas; compón **flujos** y **suites**.
5. **Programaciones** → automatiza.
6. **Observador** → vigila el tráfico y los cambios.

> **Consejo.** Para explorar no necesitas nada de eso: abre el **Banco de trabajo**, escribe una URL y envíala. Guardar una prueba sí pide un proyecto activo.

---

# 5. Guía rápida: tu primera prueba en 10 minutos

Esta guía usa el servicio de ejemplo incluido. Si prefieres el tuyo, cambia la URL.

## 5.1 Prepara el servicio y el proyecto

En una terminal (`cmd`), dentro de la carpeta de la aplicación:

```bat
.venv\Scripts\activate
python -m sample_app.server 8765
```

Queda un servicio en `http://127.0.0.1:8765`. Deja la terminal abierta.

En LTW, abre **Proyectos → Nuevo proyecto**, escribe un **Nombre** y pulsa **Crear proyecto**. Queda como proyecto activo.

## 5.2 Envía tu primera petición

1. Abre **Banco de trabajo**. Si la pestaña abierta no está vacía, pulsa **+** → **Petición API**.
2. Deja **Ambiente** en **URL completa** y el método en **GET**. En la URL escribe `http://127.0.0.1:8765/api/users/1` y pulsa **Enviar** (o **Ctrl+Enter**).
3. Abajo, en **RESPUESTA**, verás el código **200**, el tiempo y el cuerpo. La marca **Exploración · no cuenta** dice que solo quedó en tu historial.

![Banco de trabajo con una respuesta](img/11-espacio-respuesta.png)

## 5.3 Conviértela en una prueba

1. En la petición (arriba) abre la pestaña **Pruebas**. En **Generar desde la respuesta actual**, el campo **Ignorar campos** ya sugiere `$.requested_at`, que cambia en cada llamada. Pulsa **Generar pruebas**.
2. Pulsa **Enviar** otra vez: junto a cada regla aparece su resultado y la respuesta dice **2/2 pruebas**.
3. Escribe un nombre donde dice *Petición sin nombre* (por ejemplo `Ficha de usuario`).
4. Pulsa **Guardar** y elige **Como prueba del proyecto**.

Ya tienes una prueba guardada. Su ambiente se creó solo a partir de la URL. Pulsa **Enviar** de nuevo: la marca cambia a **Ejecución de la prueba · cuenta** y el resultado queda en **Historial**.

## 5.4 Detecta un cambio

En la terminal del servicio pulsa **Ctrl+C** y arráncalo simulando un cambio sin aviso:

```bat
set SAMPLE_DRIFT_USERS=1
python -m sample_app.server 8765
```

1. En el Banco de trabajo pulsa **Enviar**. La respuesta dice **1/2 pruebas**.
2. Abre la pestaña **Pruebas** de la respuesta: dice qué cambió (`$.id` pasó a ser texto, falta `$.role` y `$.email` es nuevo). La pestaña **Diff** compara con la respuesta anterior.
3. **Ver detalle y evidencia** abre el resultado completo, con **Brief para agente** y **Reportar defecto**.

Para seguir, detén el servicio, ejecuta `set SAMPLE_DRIFT_USERS=` y arráncalo otra vez.

## 5.5 Compón un flujo y prográmalo

1. En el Banco de trabajo pulsa **+** → **Flujo** y escribe un nombre (por ejemplo `Regresión`).
2. En **Agregar una prueba** elige la tuya y pulsa **Agregar**. El flujo toma el ambiente de la prueba.
3. Pulsa **Guardar y ejecutar**. Al terminar, **RESULTADO** muestra **Pasó** y el resultado de cada paso.
4. Abre **Programaciones**. En **Nueva programación** elige el **Flujo**, la **Frecuencia** **Lunes a viernes** y la hora `07:30` (la zona horaria se llena con la tuya), y pulsa **Programar**.
5. Deja abierto `scripts\scheduler.bat` para que se ejecute.

Ya recorriste el ciclo **explorar → guardar → vigilar → automatizar**. Los siguientes capítulos explican cada pantalla.
