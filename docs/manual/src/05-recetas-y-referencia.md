---

# 16. Recetas por perfil

## 16.1 Desarrollador: de mi contrato a un paquete para el tester

**Objetivo:** dejar listas las pruebas de mi servicio y pasárselas a quien las ejecutará.

1. **Proyectos → Nuevo proyecto** con el nombre de tu producto.
2. **Ambientes → Nuevo ambiente**: `Local` con la URL de tu servicio. Si usa token, guárdalo antes en **Secretos** (al pie de la lista) y elígelo en **Autenticación**.
3. **Componentes → Registrar componente**; después, en su pestaña **Catálogo → Manual**, **Importar contrato** (URL o archivo).
4. En el catálogo pulsa **Probar** en una operación: se abre en el **Banco de trabajo** con su ruta, query y body de ejemplo. Pulsa **Enviar**, **Pruebas → Generar pruebas** y **Guardar → Como prueba del proyecto**.
   - Para todas las lecturas de una vez: **Catálogo → Automático → Explorar automáticamente** y **Guardar como casos**.
5. Si un paso necesita datos de otro (login → crear → consultar), agrega una regla en **Variables → Extraer de la respuesta** o usa **Enriquecer** en el paso del flujo.
6. En el Banco de trabajo, **+ → Flujo**: agrega las pruebas en orden, **Política de fallo: Detener al primer fallo**, y **Guardar y ejecutar** hasta que pase.
7. **Importar / Exportar → Qué exportar: Flujos y casos seleccionados → Exportar (.zip)** y envía el archivo. Avisa qué **secretos** debe crear el tester (los nombres, nunca los valores).

## 16.2 Tester: variar parámetros y detectar regresiones

**Objetivo:** probar un endpoint con muchos valores y saber, después, si algo cambió.

1. **Importar / Exportar → Importar**: estrategia **Fusionar**, elige el ZIP, revisa la vista previa y pulsa **Confirmar importación**. Crea tus secretos con los nombres indicados.
2. **Banco de trabajo → Pruebas** (izquierda): abre una prueba, cambia **Body** o **Params** y pulsa **Enviar**. Con cambios sin guardar es exploración: no cuenta. Cambiar solo el **Ambiente** sí cuenta: la prueba corre ahí.
3. Para varios valores, escribe `{{id}}` en la URL y abre **Lote** (inspector, a la derecha): pega un valor por línea, **Cargar filas** y **Ejecutar lote**.
4. **Guardar lote como flujo** con **Respuesta exacta** y los campos que cambian en **Ignorar campos**. Queda un flujo con una prueba por fila.
5. Cuando haya una versión nueva del sistema, **ejecuta el flujo**: las filas que fallan dicen qué campo cambió (`$.name: obtenido "USER" (esperado "user1")`).
6. Si el cambio es **intencional**, abre la prueba, **Enviar**, **Generar pruebas** con la nueva respuesta y **Guardar**. Si no lo es, **Reportar defecto** desde el detalle de la ejecución.

## 16.3 Product Owner: ejecutar y saber si «todo sale como se espera»

1. **Flujos**: busca el flujo acordado y pulsa ▶. Al terminar se abre el resultado.
2. **Pasó** = todo cumple lo esperado. **Falló** = el servicio respondió, pero no como se esperaba. **Error** = no se pudo probar (servicio caído, dato faltante).
3. **Ver detalle** en un paso fallido muestra qué se esperaba y qué se obtuvo.
4. Para avisar al equipo técnico: **Reportar defecto**, o **Brief para agente → Copiar Markdown**, un resumen del fallo que sirve a cualquier persona o agente.
5. **Programaciones**: programa el flujo (por ejemplo, L–V a las 07:30). `scripts\scheduler.bat` debe estar abierto en el equipo que las ejecuta.
6. **Resumen**: mira cada mañana el semáforo y *Qué está fallando y desde cuándo*. Para un comité o un correo, **Reporte de estatus** genera el documento con tus comentarios y **Copiar resumen** un texto corto.

## 16.4 Responsable de integración: vigilar componentes de distintos equipos

**Objetivo:** saber qué entra y qué sale de cada componente y enterarse cuando algo cambia.

1. **Observador → Nuevo tap** por componente importante, con **Empresa / equipo** y **Responsable**; si tienes su contrato, asócialo. Pulsa **Iniciar**.
2. Pon al consumidor a hablar con el tap en lugar de con el componente (en preproducción) y deja pasar tráfico representativo.
3. Abre cada interfaz del catálogo: la pestaña **Campos** dice qué envía y qué recibe.
4. **Fijar línea base** en las interfaces importantes.
5. Revisa las tarjetas: la insignia roja **«n cambio(s) sin aprobar»** indica qué componente cambió. **Cambios** y **Contrato** tienen el detalle para hablar con el responsable.
6. Convierte las interfaces críticas en pruebas con **Crear caso de regresión desde la última muestra**, reúnelas en un flujo y prográmalo.

## 16.5 Agente: ciclo para reparar un servicio

El agente escribe una `spec.json`, ejecuta `python run.py --run spec.json --report report.json`, lee `failures[]`, corrige **el servicio** y repite con `--only-failed report.json` hasta que el código de salida sea `0`. Ver el [capítulo 17](#cap-17).

## 16.6 Probar un sitio web (pruebas UI)

1. **Ambientes**: registra el sitio; si la interfaz tiene otra dirección que la API, llena **URL base de la interfaz**.
2. **Casos UI → +**. Elige el **Ambiente**, escribe la dirección y pulsa **Grabar**. Haz el recorrido en la ventana que se abre y **cierra el navegador**: los pasos quedan en la prueba.
3. Revisa los **Pasos**. Usa `{{variables}}` y `{{secret:NOMBRE}}` para los datos de acceso y termina con **Verificar visible** o **Verificar texto**.
4. Ponle nombre, **Guardar → Como prueba del proyecto** y **Ejecutar**. **Ver detalle y evidencia** muestra los pasos, la captura y, si falló, la traza.

---

# 17. Protocolo para agentes

Un agente (otro programa o un asistente de IA) puede **entregar casos de prueba** a LTW y **recibir los fallos** con lo necesario para ir al código y reparar. Todo es JSON, funciona **sin navegador** y tiene tres puertas: **línea de comandos**, **API HTTP local** y el panel **Agente** del Banco de trabajo. El detalle está en [AGENTS.md](AGENTS.md); el esquema, en [docs/agent/ltw.spec.schema.json](docs/agent/ltw.spec.schema.json), y un ejemplo, en [docs/agent/example.spec.json](docs/agent/example.spec.json).

| Formato | Dirección | Qué es |
|---|---|---|
| **`ltw.spec/1`** | agente → LTW | Ambientes, casos API y suites. Referencias **por nombre**; nunca valores de credenciales. |
| **`ltw.report/1`** | LTW → agente | Resumen, resultados y un `ltw.failure/1` por cada fallo. |
| **`ltw.failure/1`** | LTW → agente | Qué se envió, qué se esperaba, qué llegó, diagnóstico, dónde mirar y cómo reproducir. |
| **`ltw.spec_bundle/1`** | en los dos sentidos | Historias de usuario y casos de prueba (la Especificación, [capítulo 7](#cap-7)). |

## 17.1 La especificación de entrada

```json
{
  "format": "ltw.spec/1",
  "name": "Contrato de usuarios",
  "default_environment": "usuarios",
  "environments": [{"name": "usuarios", "base_url": "http://127.0.0.1:8765"}],
  "cases": [
    {"name": "ficha de usuario", "method": "GET", "path": "/api/users/1",
     "assertions": [{"type": "status", "expected": 200},
                    {"type": "json_type", "path": "$.id", "expected": "integer"}],
     "code_hints": {"files": ["src/users/routes.py"], "symbol": "get_user", "owner": "equipo-usuarios"}}
  ]
}
```

- **Se importa por nombre**: reenviar una spec corregida **actualiza** en vez de duplicar.
- **`code_hints`** (archivos, símbolo, repositorio, responsable) lo escribe quien conoce el código; LTW lo **repite en cada fallo**.
- Las **`suites`** de una spec se guardan como **flujos**: sus pasos pueden cambiar de ambiente y llevar reglas de enriquecimiento ([capítulo 10](#cap-10)).
- **Valida antes de ejecutar:** cada error trae su ruta exacta (`$.cases[0].method`).

## 17.2 Línea de comandos

```bat
python run.py --validate spec.json
python run.py --run spec.json --report report.json --md fallos.md --junit junit.xml
python run.py --run spec.json --only-failed report.json
python run.py --schema
```

| Opción de `--run` | Efecto |
|---|---|
| `--report` | Informe `ltw.report/1`. |
| `--md` | Los briefs de los fallos en Markdown. |
| `--junit` | JUnit XML para CI. |
| `--base-url URL` | Reemplaza la URL de **todos** los ambientes. |
| `--only-failed report.json` | Re-ejecuta **solo** lo que falló en un informe anterior. |
| `--persist` | Guarda en tu instalación; sin ella usa una **base temporal** y no deja rastro. |
| `--project NOMBRE` | Proyecto de destino (por defecto, el de la spec o «Agente»). |

**Códigos de salida:** `0` todo pasó · `1` hay fallos · `2` especificación inválida o ilegible, o uso incorrecto.

## 17.3 API HTTP local

Solo en `127.0.0.1` y con **token**: se ve y se regenera en **Banco de trabajo → Agente → API local y línea de comandos**, o se fija con `LTW_AGENT_TOKEN`. Una página web **no** puede llamarla (no hay CORS y exige la cabecera `Authorization`).

| Método y ruta | Función |
|---|---|
| `GET /agent/v1/schema` | Esquema de `ltw.spec/1` (sin token). |
| `POST /agent/v1/validate` | Valida una spec → `{valid, errors, warnings}`. |
| `POST /agent/v1/run[?base_url=URL]` | Importa y ejecuta una spec → `ltw.report/1` (guarda en el proyecto de la spec). |
| `GET /agent/v1/failures/{run_id}[?format=md]` | Un fallo en JSON o como brief en Markdown. |
| `GET /agent/v1/specs/schema` | Esquema de `ltw.spec_bundle/1` (sin token). |
| `POST /agent/v1/specs/import[?project=NOMBRE]` | Crea o actualiza historias y casos de prueba. Todo o nada. |
| `GET /agent/v1/specs/export?project=NOMBRE` | Las historias y casos de prueba del proyecto. |

```bash
curl -s -X POST http://127.0.0.1:8080/agent/v1/run \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" --data @spec.json
```

Errores: `400` el cuerpo no es JSON · `401` token ausente o incorrecto · `403` acceso que no es local · `404` no existe la ejecución o el proyecto · `413` más de 5 MB · `422` no valida (con la lista de errores por ruta) · `429` 10 tokens incorrectos en un minuto.

## 17.4 Qué contiene un fallo

| Campo | Contenido |
|---|---|
| `kind` | `assertion`, `error`, `connection`, `unresolved_variable`, `enrichment`, `extraction`. |
| `title`, `fix_goal` | Una frase y el objetivo (que la prueba pase **sin debilitar** sus aserciones). |
| `case`, `environment` | Nombre, método, ruta, etiquetas y notas; nombre y URL del ambiente. |
| `suite_step`, `previous_steps` | El paso dentro del flujo y cómo fueron los anteriores. |
| `request`, `enrichment_applied` | Lo que salió (secretos ocultos) y las reglas que lo cambiaron. |
| `expected` | Las reglas, las que **fallaron** (con el valor obtenido) y cuántas sí pasaron. |
| `response`, `error` | Estado, tiempo, headers y cuerpo (hasta 4000 caracteres); el error, si lo hubo. |
| `diagnosis` | **Heurístico**: `auth`, `not_found`, `validation`, `server_error`, `contract_mismatch`, `data_mismatch`, `network`, `test_setup`, `flow` o `unknown`, más sugerencias. |
| `where_to_look` | Tus `code_hints`, el **contrato** del componente y los **cambios observados** en el tráfico. |
| `corrected_request_example` | Un ejemplo de petición corregida, cuando se puede armar. |
| `repro` | Un comando `curl` y el comando para re-ejecutar. |
| `brief_markdown` | Todo lo anterior como texto listo para pegar en otro agente. |

> El diagnóstico **orienta, no decide**, y LTW **no lee tu código**.

## 17.5 Desde la interfaz

- **Detalle de una ejecución fallida → Brief para agente:** con **Copiar Markdown** y **Descargar failure.json**. Sirve para pruebas API y de navegador (UI); en una prueba UI el brief nombra el paso que falló, no una petición.
- **Banco de trabajo → Agente** (inspector de una petición API): el brief del último fallo, la petición como `ltw.spec/1`, importar una spec (**Validar y cargar el primer caso** o **Importar todo al proyecto**) y el token con ejemplos.

## 17.6 Asistente con modelo de lenguaje (opcional)

LTW **no incluye ningún modelo**. Lo conectas tú en **Modelos de IA → Nuevo modelo**. Mientras no haya un modelo en uso que pueda contestar, los asistentes no hacen nada y lo demás funciona igual.

| Proveedor | Datos que necesitas |
|---|---|
| **Ollama**, **Docker Model Runner**, **LM Studio**, **Otro servidor local** (Podman, vLLM, llama.cpp…) | URL (viene con un valor por defecto) y nombre del modelo. Sin clave. |
| **Azure AI Foundry / Azure OpenAI** | URL del recurso, nombre del despliegue y clave. |
| **OpenAI**, **Anthropic** | Modelo y clave de API. |
| **Personalizado** | Protocolo, URL, modelo y autenticación. |

> **Importante.** Las suscripciones de chat (Claude Max, ChatGPT Plus) **no incluyen clave de API**. Hace falta una clave de API o un modelo local.

**Cómo se conecta.** Elige el proveedor, completa los datos y pulsa **Probar conexión**; después, **Guardar modelo**. La clave va al **Administrador de credenciales de Windows**, nunca a la base; también puedes indicar el nombre de un secreto o de una variable de entorno. Si cambias la URL, probar pide la clave de nuevo.

**Privacidad.** Un destino que **no es local** queda bloqueado hasta que actives **Permitir enviar datos fuera de esta máquina**. Los valores de tus secretos se reemplazan antes de enviar. En el panel, **Ver exactamente lo que se enviará** muestra el texto, y la insignia dice si el modelo es local o un servicio en la nube.

**Qué hace en el Banco de trabajo** (panel **Asistente IA**):

- **Explicar el último fallo:** envía el brief del fallo y muestra la explicación del modelo.
- **Generar casos con el modelo:** describes qué quieres probar (y, si quieres, un contrato como contexto) y el modelo devuelve una `ltw.spec/1` ya validada. **No se guarda nada** hasta que pulses **Cargar el primer caso** o **Importar todo al proyecto**.
- **Preguntas de seguimiento:** tras una explicación puedes seguir preguntando sobre el mismo fallo sin repetir el contexto.
- **Asistente del banco (✦):** en el editor de una petición, el botón ✦ propone ajustes sobre la petición abierta; tú decides si los aplicas.

**En Especificación** hay dos botones más: **Proponer con IA** (criterios de aceptación para una historia) y **Proponer casos con IA** (casos de prueba de una historia). Lo propuesto se revisa y solo se guarda lo que aceptes.

> **Consejo.** Con un modelo local, sube el **Tiempo de espera** si no alcanza a responder (por defecto 120 s). Revisa siempre lo generado.

---

# 18. Seguridad y buenas prácticas

## 18.1 Seguridad

| Tema | Cómo lo trata LTW |
|---|---|
| **Acceso** | Escucha solo en `127.0.0.1` y pide iniciar sesión. No la expongas a otras redes. |
| **Secretos** | En el almacén del sistema. Sus valores no se guardan en la base, el historial, los informes ni los paquetes; los headers de autorización se ocultan. |
| **Variables sin resolver** | Nunca se envía un `{{x}}` literal a tu servicio: la ejecución termina en error. |
| **Importación de paquetes** | Validación estricta, vista previa y todo o nada. |
| **Grabador** | Lee el script de Codegen como texto; nunca lo ejecuta. |
| **Pruebas UI** | Solo navegan al host del ambiente y a sus hosts de confianza. Con la sesión **Extensión de Chrome (MCP)** se comprueba después de navegar, no antes. |
| **Peticiones** | No usan el proxy del sistema y, salvo que se active **Seguir redirecciones** (en **Ajustes**, con cada salto registrado), no siguen redirecciones: se prueba exactamente el destino. |
| **API de agentes** | Solo local y con token. |
| **Tap** | Solo local; reenvía sin modificar y enmascara campos sensibles por su nombre. |
| **Mock** | Solo local (`127.0.0.1`); nunca recibe las credenciales de la petición ni se puede condicionar por ellas; los valores sensibles de lo observado salen enmascarados. |
| **Evidencias** | Solo se sirven desde su carpeta. |

## 18.2 Qué datos usar

- El historial y las muestras del observador guardan **cuerpos enviados y recibidos**: usa **datos de prueba** de preproducción, no datos personales reales.
- Escribe credenciales solo como **`{{secret:NOMBRE}}`** o en la autenticación del ambiente.
- Prueba **solo contra sistemas propios o autorizados**.

## 18.3 Buenas prácticas

1. **Un proyecto por producto** y nombres consistentes (verbo + recurso: «Crear pedido»).
2. **Cada prueba con al menos una aserción**, y una de contenido (no solo el código HTTP).
3. **Ignora los campos volátiles** (fechas, ids generados, tokens) al comparar respuestas exactas.
4. **Entradas deterministas**: que una diferencia signifique «algo cambió».
5. **Nombres de paso cortos** en los flujos (`login`, `pedido`).
6. **Detener al primer fallo** cuando un paso depende del anterior; **Continuar tras un fallo** en baterías independientes.
7. **Reintentos con moderación**: lo que solo pasa con reintentos suele ocultar un problema.
8. En pruebas UI, **verifica contenido** al final del recorrido y usa **una prueba por sitio**.
9. **Fija la línea base** de las interfaces del Observador cuando las conozcas bien.
10. **Respalda** copiando la carpeta de datos con la aplicación cerrada.

---

# 19. Solución de problemas

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| No abre `http://127.0.0.1:8080` o hay un error de puerto | La aplicación no está corriendo o el puerto está ocupado. | Ejecuta `scripts\run.bat`; con el puerto ocupado, cierra la otra aplicación o usa `set LTW_PORT=8090`. |
| «No se pudo abrir la base de datos…» al arrancar | La base elegida (Azure SQL) no conecta o no está lista. | `python run.py --check-storage`; o arranca con la base local: `set LTW_BACKEND=sqlite`. |
| «Elige un proyecto activo para guardar» | No hay proyecto activo. | Elige uno arriba a la derecha o créalo en **Proyectos**. |
| Pruebas UI: «Executable doesn't exist…» o no se abre **Navegar** / **Grabar** | Falta Chromium de Playwright. | `python -m playwright install chromium` con el entorno virtual activo. |
| «Esto necesita Node.js instalado…» | Falta Node.js. | Instálalo desde [nodejs.org](https://nodejs.org) y vuelve a abrir el puente. |
| «No se pudo conectar al puente MCP…» | El puente no está abierto. | **Ambientes** → el ambiente → **Extensión de Chrome (MCP)** → **Abrir puente**, y aprueba la conexión en el navegador. |
| «Zona horaria inválida» | El nombre no es una zona IANA, o falta `tzdata`. | Escribe, por ejemplo, `America/Mexico_City`; si sigue, `pip install tzdata`. |
| «Variables sin resolver: x» | La petición usa `{{x}}` sin valor. | Define `x` en **Variables** de la prueba, en el ambiente o en el flujo. |
| «Falta el secreto/variable de entorno de autenticación» | El ambiente apunta a un secreto que no existe. | Créalo en **Ambientes → Secretos** con el mismo nombre o define la variable de entorno. |
| Respuesta **401 / 403** | Credenciales ausentes, vencidas o de otro ambiente. | Revisa la autenticación del ambiente y el secreto. |
| Respuesta **301 / 302** | El destino redirige y la petición no sigue redirecciones. | Usa la URL final, o activa **Ajustes → Seguir redirecciones**. |
| `[SSL: WRONG_VERSION_NUMBER]` | Usaste **https** contra un servidor que habla **http**. | Cambia **Proto.** a **http**. |
| «URL inválida (use http:// o https://…)» | La URL está mal escrita o lleva usuario y clave. | Escribe la URL completa, sin credenciales. |
| «Con «URL completa» escribe una URL http(s) completa…» | Escribiste solo una ruta sin elegir ambiente. | Elige un ambiente o escribe la URL completa. |
| «La URL no pertenece al ambiente…» | La URL completa es de otro servidor que el ambiente elegido. | Cambia el ambiente o elige **URL completa**. |
| La prueba **Falló** y no tiene aserciones | Sin aserciones nunca pasa. | Agrega al menos una. |
| «El body no es JSON válido» | JSON mal formado. | Usa **Formatear**: dice dónde falla. |
| «Guarda el flujo antes de ejecutarlo…» | El flujo o la suite tiene cambios sin guardar. | **Guardar y ejecutar**. |
| «Otra persona cambió…» al guardar | Alguien guardó lo mismo mientras lo editabas. | Ábrelo de nuevo y aplica tus cambios, o guárdalo como nuevo. |
| «Navegación fuera del host autorizado» | Un paso va a otro host. | Una prueba por sitio; revisa **URL base de la interfaz** y los hosts de confianza del ambiente. |
| La prueba UI **pasa** pero la página no es la correcta | Solo verificabas la URL. | Agrega **Verificar visible** o **Verificar texto** sobre contenido propio. |
| Un sitio bloquea el navegador de pruebas (Google y otros) | Detección de bots. | LTW no la evade: usa sitios propios o autorizados. Si te autorizan, la sesión **Extensión de Chrome (MCP)** usa tu navegador. |
| «Ya hay otro scheduler activo para este workspace» | Hay otro `scheduler.bat` abierto. | Usa ese; si se cerró de golpe, espera 120 s. |
| Las programaciones no se ejecutan | El scheduler está cerrado, el equipo apagado, la programación **Pausada** o el proyecto deshabilitado. | Abre `scripts\scheduler.bat` y revisa la pantalla **Programaciones**. |
| Lentitud o base bloqueada con una carpeta compartida | Escrituras simultáneas o red lenta. | Menos personas a la vez, paquetes o Azure SQL ([capítulo 15](#cap-15)). |
| Importación rechazada («no es un paquete de este programa», «es demasiado grande»…) | El ZIP no es de LTW o excede los límites. | Exporta de nuevo; el límite es 50 MB. |
| «ya existe en otro proyecto de esta instalación…» al importar | El paquete trae algo que aquí está en otro proyecto. | Usa la estrategia **Importar como copia nueva**. |
| «…no pertenece al proyecto…» | Mezclaste recursos de proyectos distintos. | Usa pruebas y ambientes del mismo proyecto. |
| «Ejecuta el lote completo…» | Faltan resultados o hubo errores de conexión. | **Ejecutar lote** y revisa que todas las filas respondan. |
| «No se pudo abrir el puerto…» al iniciar un tap | El puerto está ocupado. | Crea el tap con otro **Puerto local**. |
| El Observador no muestra nada | No hay tráfico ni ejecuciones aprendidas. | Inicia el tap y genera tráfico, o **Aprender del historial**. |
| El menú lateral solo muestra iconos | Es el menú compacto. | Pasa el ratón para expandirlo. |
| PyInstaller se queja del paquete `pathlib` | Un paquete obsoleto del mismo nombre. | Compila en un entorno virtual limpio. |

**¿Sigue sin resolverse?** **Importar / Exportar → Descargar diagnóstico** genera un archivo con versiones, conteos y registros recientes, sin secretos, para reportar el problema.

---

# 20. Referencia

## 20.1 Aserciones (26 tipos)

Una prueba pasa solo si **todas** sus aserciones pasan. Las rutas JSON están en 20.2.

| Etiqueta en pantalla | Tipo interno | Campos | Se cumple cuando… |
|---|---|---|---|
| **Código HTTP igual a** | `status` | esperado | El código es exactamente ese. |
| **Código HTTP en lista (200,201)** | `status_in` | esperado | El código es uno de la lista (separados por coma). |
| **Tiempo máximo (ms)** | `response_time_max` | esperado | La respuesta tardó como máximo ese tiempo. |
| **Header existe** | `header_exists` | nombre | El header viene en la respuesta. |
| **Header igual a** | `header_equals` | nombre, esperado | Su valor es exactamente el esperado. |
| **Header contiene** | `header_contains` | nombre, esperado | Su valor contiene el texto. |
| **JSONPath existe** | `json_exists` | ruta | La ruta existe en el cuerpo JSON. |
| **JSONPath no existe** | `json_not_exists` | ruta | La ruta **no** existe. |
| **JSONPath igual a** | `json_equals` | ruta, esperado | El valor es igual (el esperado se interpreta como JSON si es posible: `5`, `true`, `"x"`). |
| **JSONPath distinto de** | `json_not_equals` | ruta, esperado | El valor es distinto. |
| **JSONPath es de tipo** | `json_type` | ruta, tipo | El valor es `string`, `number`, `integer`, `boolean`, `array`, `object` o `null`. |
| **JSONPath longitud igual a** | `json_length` | ruta, esperado | La lista, texto u objeto tiene esa longitud. |
| **JSONPath cumple regex** | `json_regex` | ruta, esperado | El valor (como texto) coincide con la expresión regular. |
| **JSONPath contiene** | `json_contains` | ruta, esperado | La lista contiene el elemento, el objeto contiene la clave o el texto contiene la subcadena. |
| **JSONPath mayor que** | `numeric_greater` | ruta, esperado | El valor numérico es mayor que el esperado. |
| **JSONPath mayor o igual que** | `numeric_greater_equal` | ruta, esperado | Mayor o igual. |
| **JSONPath menor que** | `numeric_less` | ruta, esperado | Menor. |
| **JSONPath menor o igual que** | `numeric_less_equal` | ruta, esperado | Menor o igual. |
| **Cuerpo cumple JSON Schema** | `json_schema` | schema, ignorar (rutas) | El cuerpo valida contra el JSON Schema (borrador 2020-12). Lo ignorado no se exige ni se valida. |
| **Cuerpo JSON idéntico al esperado (ignorando campos)** | `json_matches` | esperado (JSON), ignorar (rutas) | El cuerpo es idéntico, sin contar los campos ignorados. Al fallar lista las diferencias. |
| **Cuerpo idéntico al texto esperado** | `body_equals` | esperado | El cuerpo (texto) es exactamente ese. |
| **Cuerpo contiene texto** | `contains` | esperado | El cuerpo contiene la subcadena. |
| **Cuerpo no contiene texto** | `not_contains` | esperado | El cuerpo **no** contiene la subcadena. |
| **Cuerpo cumple regex** | `regex` | esperado | El cuerpo coincide con la expresión regular. |
| **Cuerpo no vacío** | `non_empty` | — | El cuerpo tiene contenido. |
| **Cuerpo vacío** | `empty` | — | El cuerpo no tiene contenido. |

Una aserción que no se puede evaluar **no rompe** la ejecución: falla y muestra el motivo.

## 20.2 Rutas JSON (JSONPath)

| Sintaxis | Significado | Ejemplo |
|---|---|---|
| `$` | La raíz del cuerpo. | `$` |
| `$.a.b` | Campo `b` dentro de `a`. | `$.user.name` |
| `$.lista[0]` | Elemento por posición (desde 0). | `$.items[0].id` |
| `$['clave con espacios']` | Campo con caracteres especiales. | `$['x-total']` |
| `$.items[*].id` | **Todos** los elementos (devuelve una lista). | `$.items[*].price` |
| `a.b.0` | Forma corta, sin `$`. | `data.0.id` |

**No** se soportan filtros (`?()`) ni búsqueda recursiva (`..`).

## 20.3 Variables y secretos

| Forma | Origen |
|---|---|
| `{{nombre}}` | Variable del **ambiente**, de la **prueba**, del **flujo** o **extraída** por un paso anterior. |
| `{{secret:NOMBRE}}` | El almacén de secretos del sistema, o una variable de entorno con ese nombre. |
| `{{now_date}}`, `{{now_time}}`, `{{now_iso}}`, `{{now_epoch}}` | La fecha y la hora del envío. |
| `{{uuid}}` | Un identificador único. |
| `{{seq}}` | El consecutivo global; dentro de un flujo con **Consecutivo propio**, el suyo. |
| `{{seq:nombre}}` | Un consecutivo con nombre del proyecto. |
| `{{random:conjunto.columna}}` | Un valor al azar de un conjunto de datos. |
| `{{draw:alias.columna}}` | El sorteo de un flujo: la misma fila para todos sus pasos. |
| `{{@alias:$.ruta}}` | Solo en **Enriquecer**: un valor de la respuesta de un paso anterior. |

**Prioridad** (de menor a mayor): integradas → ambiente → prueba → flujo y valores extraídos. En las peticiones se sustituyen en la URL base, la ruta, los headers, la query y el body. En los pasos UI valen las del ambiente, las del flujo y los secretos.

## 20.4 Límites

| Elemento | Límite |
|---|---|
| Contrato OpenAPI importado | 10 MB |
| Conjunto de datos | 10 MB · 20 000 filas · 200 columnas |
| Paquete ZIP a importar | 50 MB · 50 000 entradas · 200 MB descomprimido · 10 MB por entrada |
| Historial del banco | 300 entradas por persona, proyecto y tipo (las marcadas con ⭐ se conservan) |
| Cuerpo de respuesta que se conserva | 50 000 caracteres |
| Tiempo de espera de una prueba API | 20 s por defecto; en una spec, de 1 a 300 s |
| Tiempo de espera por paso UI | 10 000 ms por defecto (500 a 120 000) |
| Reintentos por paso / espera entre reintentos | 0–5 / 0–300 s |
| Nombre de un paso de flujo (alias) | Empieza con letra o `_`; letras, números, `_` y `-`; hasta 41 caracteres; único en el flujo |
| Ejecutar un flujo N veces o generar copias | 1 a 500 |
| Programación cada N minutos | 1 a 10 080 |
| Tap | Puerto 1024 a 65535 · cuerpos hasta 5 MB · 30 s |
| Mock | Puerto 1024 a 65535 (compartido con los taps) · hasta 50 escenarios, 20 pasos por escenario, 10 condiciones por escenario · cuerpo de un paso hasta 100 000 caracteres · retardo hasta 10 000 ms |
| Observador | 5 muestras por interfaz · 3 ejemplos por campo · hasta 50 elementos de lista por observación |
| Cuerpo en la API de agentes | 5 MB |
| Tiempo de espera de un modelo de IA | 5 a 600 s (120 por defecto) |
| Contraseña de una cuenta | 8 a 255 caracteres |
| Bloqueo del scheduler | Se recupera a los 120 s sin actividad |

## 20.5 Archivos y comandos

Los archivos están en la carpeta de datos ([capítulo 2](#cap-2)).

| Elemento | Ubicación o comando |
|---|---|
| Base de datos | `feid_quality.sqlite3` |
| Evidencias | `evidence\` |
| Registro | `logs\workspace.log` (rota al llegar a 1 MB; conserva 3 anteriores) |
| Instalar / arrancar | `scripts\install.bat` · `scripts\run.bat` o `python run.py` |
| Scheduler | `scripts\scheduler.bat` o `python run.py --scheduler` |
| Agentes | `python run.py --run` / `--validate` / `--schema` |
| Reporte de estatus | `python run.py --status-report reporte.html [--project N] [--days 14] [--notes T]` (.html, .pdf, .md o .json). Sale con `0` si está verde o sin datos, `1` si ámbar o rojo, `2` por uso incorrecto |
| Explorar un contrato | `python run.py --explore --project N --module COMPONENTE [--environment N] [--header 'Nombre: valor'] [--save] [--report salida.md]` (solo lecturas) |
| Base en uso | `python run.py --check-storage` |
| Preparar Azure SQL | `python run.py --prepare-storage --yes` |
| Empezar de cero | `python run.py --reset-workspace --yes [--keep-evidence]` (irreversible) |
| Pruebas de la herramienta | `scripts\test.bat` |
| Servicio de ejemplo | `python -m sample_app.server 8765` |
| Datos de demostración | `python scripts/seed_demo.py` (con `FEID_QUALITY_HOME` apuntando a una carpeta vacía) |
| Paquete distribuible | `python scripts/make_release.py VERSION` (queda en `dist\`) |

## 20.6 Atajos y trucos

| Acción | Cómo |
|---|---|
| Enviar la petición o ejecutar la pestaña | **Ctrl+Enter** (en una conversación, desde su mensaje) |
| Redimensionar zonas del banco | Arrastra los separadores |
| Editar headers o params en masa | Interruptor **Texto**; `#` al inicio desactiva una línea |
| Conservar una entrada del historial | ⭐, o el icono de marcador para llevarla a una colección |
| Ver qué cambió entre dos respuestas | Pestaña **Diff** |
| Copiar la petición como `curl` | El icono de terminal de la barra |

## 20.7 Glosario

| Término | Significado |
|---|---|
| **API** | Servicio que otros programas consumen mediante peticiones. |
| **Alias** | Nombre corto de un paso dentro de un flujo. |
| **Aserción** | Regla que debe cumplir una respuesta. |
| **Base de datos compartida** | La misma base usada por varias personas. |
| **Brief** | Resumen de un fallo en texto, listo para un agente o una persona. |
| **Campo volátil** | Campo que cambia en cada llamada (fecha, id, token). |
| **Caso de prueba** | El documento de lo que se verifica. |
| **Colección** | Lo que se tiene a mano sin ser prueba del proyecto. |
| **Componente** | Un backend, un frontend o ambos. |
| **Contrato (OpenAPI)** | Descripción formal de lo que ofrece un servicio. |
| **Defecto** | Un fallo reportado, con evidencia y ciclo de vida. |
| **Enriquecimiento** | Reglas que cambian la petición de un paso con datos de pasos anteriores. |
| **Ejecución** | El resultado de correr algo guardado; cuenta. |
| **Exploración** | Lo que se prueba sin que cuente. |
| **Flujo** | Pruebas que se ejecutan en orden y pueden pasarse datos. |
| **JSON Schema** | Formato para describir la estructura de un JSON. |
| **JSONPath** | Notación para señalar un campo dentro de un JSON. |
| **Línea base** | Forma aceptada de una interfaz observada. |
| **Mock** | Servidor local que responde como un contrato: con lo fijado, lo observado o el ejemplo del contrato. |
| **Observador / tap** | Aprendizaje del tráfico real; el tap es el proxy que lo captura. |
| **Preproducción** | Entorno de pruebas previo a producción. |
| **Prueba** | Lo ejecutable: una petición con aserciones, pasos de navegador o una conversación. |
| **Regresión** | Que algo que funcionaba deje de hacerlo o cambie. |
| **Scheduler** | Proceso que ejecuta las programaciones. |
| **Secreto** | Valor sensible guardado en el almacén del sistema. |
| **Spec (`ltw.spec/1`)** | Especificación JSON de casos para agentes. |
| **Suite** | Grupo de flujos y pruebas API con un solo resultado. |
| **Traza** | Grabación detallada de una ejecución UI fallida (Playwright). |

## 20.8 Acerca de esta versión

**Local Test Workspace 2.0.0** (en curso) · Windows · Python 3.11+. Documentos relacionados: [AGENTS.md](AGENTS.md) (protocolo para agentes), [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) (límites conocidos), [ARCHITECTURE.md](ARCHITECTURE.md), [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md), [CHANGELOG.md](CHANGELOG.md).
