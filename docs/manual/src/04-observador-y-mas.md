---

# 11. Observador de interfaces

El **Observador** responde a una pregunta difícil cuando hay varios componentes de equipos o empresas distintas: **¿qué entra y qué sale realmente de cada uno?** Aprende, **solo de JSON**, la forma real de las llamadas y te avisa cuando alguien la cambia **sin avisar**. Está en **Automatización → Observador** y trabaja con el proyecto activo.

![Catálogo del observador con un componente y sus interfaces](img/51-observador-catalogo.png)

> **Y al revés.** Lo que el Observador aprendió también sirve para **simular** al componente: los **mocks** (§11.8) responden con lo fijado, lo observado o el ejemplo del contrato.

## 11.1 Dos fuentes, un solo catálogo

| Fuente | Cómo funciona | Cuándo usarla |
|---|---|---|
| **Tap** (proxy ligero) | Escucha en tu equipo y **reenvía todo** al componente destino, registrando el JSON. Apunta al tap el componente que llama, en lugar de apuntarlo al destino. | Quieres ver el tráfico **real** entre componentes (en pruebas o preproducción). |
| **Historial** | **Aprender del historial** usa las peticiones y respuestas de tus **ejecuciones API registradas**. Cada ejecución cuenta una sola vez. | No puedes (o no quieres) poner un proxy. |

Las interfaces se agrupan por el **nombre del componente**. El del tap es el que escribes; el del historial es el nombre del **ambiente** (o el servidor, si no tiene ambiente). Para verlas juntas, usa el mismo nombre.

## 11.2 Crear y usar un tap

![Formulario para crear un tap](img/50-observador-tap-form.png)

En **Nuevo tap (proxy de observación)** completa:

| Campo | Descripción |
|---|---|
| **Componente (nombre)** | Nombre del servicio observado. Obligatorio. |
| **Empresa / equipo** y **Responsable** | Opcionales; se muestran en la tarjeta del componente. |
| **Puerto local** | Entre 1024 y 65535; no puede ser el de otro tap. Sugiere el primero libre desde `9101`. |
| **Protocolo** y **Dirección del componente destino** | `https` por defecto. La dirección puede llevar puerto y un prefijo de ruta. |
| **Contrato OpenAPI del componente** (opcional) | Normaliza las rutas con las del contrato (`/users/{userId}`). |

Pulsa **Crear tap** y luego **Iniciar**. El tap muestra su dirección `http://127.0.0.1:PUERTO → destino` y cuántas llamadas pasaron. **Detener** lo para; el 🗑 lo elimina y conserva el catálogo aprendido. Si otro programa ocupa el puerto, **Iniciar** lo dice.

**Para observar:** cambia la URL del componente que llama para que apunte a `http://127.0.0.1:PUERTO`.

> Un tap **solo escucha en tu equipo**. Habla HTTP con quien lo llama (hacia el destino puede usar https), atiende una petición por conexión, rechaza cuerpos de más de 5 MB y espera al destino hasta 30 segundos. Se detiene al cerrar la aplicación.

## 11.3 El catálogo

Arriba, una **tarjeta por componente** con su empresa y responsable, cuántas interfaces y llamadas, y una insignia: *«n cambio(s) sin aprobar»* (rojo), *«n sin línea base»* (gris) o *«sin cambios»* (verde). Un clic en la tarjeta filtra el catálogo.

La tabla lista cada **interfaz** (componente, método y ruta) con **llamadas**, **códigos** (`200×4, 404×1`), **última vez** y **estado**. Las rutas se normalizan: `/api/users/42` → `/api/users/{id}`; los UUID, a `{uuid}`; las cadenas hexadecimales largas, a `{hash}`. Filtra por **Componente** o con **Buscar ruta**. Un clic en una fila abre su detalle.

## 11.4 Detalle de una interfaz

![Campos aprendidos de una interfaz](img/52-interfaz-campos.png)

Arriba: llamadas, tiempo promedio, códigos, desde y hasta cuándo, parámetros de query y respuestas **no JSON** (se cuentan pero no se analizan). Botones:

| Botón | Acción |
|---|---|
| **Fijar línea base** / **Aceptar cambios y fijar línea base** | Congela la forma actual como «lo conocido y aceptado». |
| **Crear caso de regresión desde la última muestra** | Crea un caso API con esa petición, que comprueba el código y la **estructura** de la respuesta. Queda en el ambiente de ese servidor, que se crea si no existe. Los valores ocultos se vuelven variables (`{{password}}`) que **debes completar**. |
| **Olvidar esta interfaz** | Borra lo aprendido. No afecta tus casos. |

Pestañas:

- **Campos.** Por la solicitud y por cada código de respuesta: **Campo** (`$.id`, `$.items[*].name`), **Tipos**, **Presencia** (`4/4 (100%)`), **Obligatorio** (✓) y **Ejemplos**, más el **JSON Schema observado**. Un campo es obligatorio si apareció **siempre**, con 2 o más observaciones.
- **Cambios.** Lo que se apartó de la línea base (ver [11.5](#s-11-5)).
- **Muestras.** Las últimas 5 llamadas, con los valores sensibles como `***`.
- **Contrato.** La comparación con el contrato (ver [11.6](#s-11-6)).

## 11.5 Detectar cambios sin aviso

1. Cuando la interfaz tenga suficientes observaciones, pulsa **Fijar línea base**.
2. Desde entonces, cada llamada nueva se compara con esa base. En la pestaña **Cambios** queda cada diferencia, cuántas veces ocurrió y la última:

| Cambio | Significa |
|---|---|
| **Campo nuevo** | Apareció un campo que no estaba. |
| **Tipo distinto** | Un campo cambió de tipo (por ejemplo, `integer` → `string`). |
| **Campo requerido ausente** | Un campo obligatorio ya no viene siempre. |
| **Código HTTP nuevo** | Apareció un código de estado que no se había visto. |

![Cambios detectados respecto a la línea base](img/53-interfaz-cambios.png)

La interfaz pasa a **«n cambio(s)»** (rojo). Si el cambio es **legítimo**, pulsa **Aceptar cambios y fijar línea base**: lo nuevo pasa a ser lo conocido y la lista se vacía.

> **Límite.** Se detectan cambios de **forma** del JSON. Otro valor u otra regla de negocio con la misma forma no se detecta: para eso usa **casos de regresión**.

## 11.6 Comparar con el contrato

![Comparación con el contrato OpenAPI](img/54-interfaz-contrato.png)

En la pestaña **Contrato** elige un componente con contrato OpenAPI y pulsa **Comparar con lo observado**. Se listan los campos que el contrato **no declara**, los tipos **distintos**, los campos requeridos que **no siempre vienen** o nunca se observaron y los códigos de respuesta no declarados. Si el contrato no declara esa operación, lo dice.

## 11.7 Privacidad

Los valores de campos con nombres sensibles (`password`, `secret`, `token`, `authorization`, `api_key`, `cookie`, `credential`, `session`…) se guardan como `***`; los **headers no se guardan**. Aun así, el catálogo contiene el JSON que pasó: **úsalo en preproducción** y con datos de prueba.

---

## 11.8 Mocks: un servidor que responde como un contrato

Un **mock** escucha en tu equipo (`127.0.0.1`) y **responde como el contrato de un componente**, sin llamar a nadie: sirve para que un frontend, otro servicio o una prueba trabaje antes de que el componente exista o mientras está caído. En **Nuevo mock** elige el **componente** (debe tener operaciones: importa su contrato en Componentes), un **nombre** y un **puerto** (el primero libre; lo comparten taps y mocks). **Crear mock** e **Iniciar**; la tarjeta dice la dirección y cuántas llamadas contestó, y con qué.

![Formulario de un mock y su tarjeta en marcha, con el contador de llamadas](img/58-mock-tarjeta.png)

Para cada petición el mock busca la operación del contrato (la ruta más literal gana: `/users/me` antes que `/users/{id}`) y contesta, **en este orden**:

1. la **respuesta fijada** en una colección para esa operación (la más reciente de las que ves);
2. la **última muestra** que el Observador vio para ella (la buena, 2xx; los valores sensibles vienen tapados);
3. lo que el **contrato** declara: su ejemplo, o uno armado con el esquema de la respuesta.

Una ruta que el contrato no tiene responde `404` y lista las que sí. La cabecera **`X-Mock-Status: 404`** pide otro código **que el contrato declare** (para probar errores); si no lo declara, `400`. Cada respuesta lleva `X-Mock-Source` (`pinned`, `observed`, `contract` o `none`) y CORS abierto, así que un navegador en otro puerto puede llamarlo. **Retardos y escenarios.** El botón de ajustes de la tarjeta abre **Escenarios**. El **retardo general** (0 a 10 000 ms) hace esperar a cada respuesta; la cabecera **`X-Mock-Delay: 700`** lo pide por llamada. Un **escenario** fija, para una operación, lo que contesta en cada llamada: el paso 1 a la primera, el 2 a la segunda… y luego **se queda en el último** o **vuelve a empezar**. Cada paso lleva un código, una espera propia (opcional) y un cuerpo (si está vacío, contesta el que el contrato declara para ese código). Así se prueba un servicio que falla (`503`) y luego se recupera (`200`). **Reglas por contenido de la petición.** Un escenario puede llevar **condiciones** («Solo si la petición cumple»): mirar un parámetro de la **query**, una **cabecera** o un campo del **cuerpo** JSON (`$.usuario.edad`; sin campo, el cuerpo entero como texto), y compararlo: *es igual a*, *contiene*, *cumple la expresión* (regex), *existe* o *no existe*. Todas las condiciones de un escenario deben cumplirse. Para una operación se prueban **primero los escenarios con condiciones, en el orden en que se escribieron**, y si ninguno se cumple, contesta el que no tiene (puede haber varios con condiciones, pero solo uno sin ellas). Cada escenario cuenta sus propias llamadas. Así un mismo `POST` contesta `422` a un menor de edad y `201` a los demás. Un mock **no recibe `Authorization` ni `Cookie`**: no se puede condicionar por ellas.

**Plantillas en el cuerpo de un paso.** El cuerpo que escribes en un paso puede tomar valores de la petición que llegó o inventarlos: `{{query.tenant}}`, `{{header.x-quien}}`, `{{path.dataset_id}}` (el `{dataset_id}` de la ruta del contrato), `{{body.usuario.nombre}}` o `{{body[0].id}}` (un campo del cuerpo JSON), `{{body}}` (el cuerpo entero), `{{uuid}}`, `{{now}}` (fecha-hora UTC) y `{{timestamp}}` (segundos). `{{query.tenant|ninguno}}` dice qué poner cuando la petición no lo trae; sin valor por defecto queda vacío. Si el cuerpo es JSON, los valores se escriben **escapados como texto** (una comilla en la petición no rompe la respuesta); un campo que es un objeto o una lista se inserta tal cual. **Funciones.** Una plantilla también puede llamar funciones, anidadas: `{{upper(query.nombre)}}`, `{{concat('Hola ', upper(default(query.nombre, 'anónimo')))}}`, `{{add(body.cantidad, 1)}}`, `{{date(now(86400), '%d/%m/%Y')}}`. Los textos van entre comillas simples o dobles; los números, sin ellas. Hay un conjunto cerrado (no se ejecuta código): `upper`, `lower`, `title`, `trim`, `length`, `concat(a, b, …)`, `replace(texto, viejo, nuevo)`, `substr(texto, inicio, [largo])`, `default(valor, otro)` (el primero que no esté vacío), `add`, `sub`, `mul`, `random_int(mín, máx)`, `pick(a, b, …)` (uno al azar), `now([segundos])` (fecha-hora UTC, con un desfase opcional), `date(valor, [formato])` (con formato `%Y-%m-%d`; acepta una fecha-hora o un `timestamp`) y `base64`. Dentro de una función, el valor por defecto de una referencia se escribe con `default(...)` (el `|valor` solo vale en la plantilla de primer nivel). En un cuerpo JSON, un valor vacío **fuera de comillas** (un número cuyo dato falta) se escribe `null` para que la respuesta siga siendo JSON válido.

Una plantilla que no existe, una función desconocida o con otro número de valores se **rechaza al guardar**. Valen solo en los cuerpos de los pasos: lo fijado y lo observado se contestan tal como se capturaron.

![Diálogo de escenarios de un mock: retardo general, escenarios existentes y formulario para uno nuevo](img/59-mock-escenarios.png)

Un escenario gana a lo fijado, lo observado y el contrato; `X-Mock-Status` gana a todo. El botón **↻** de la tarjeta (con el mock en marcha) hace que los escenarios vuelvan a su primer paso; los contadores se reinician también al detenerlo.

Los mocks viven en memoria: se detienen con la aplicación, y los del proyecto se borran con él.

# 12. Programaciones, secuencias y conjuntos de datos

Lo que hace que las pruebas corran solas y con datos distintos cada vez. Está en el menú **Automatización**.

## 12.1 El scheduler

Una **programación** ejecuta un **flujo** del proyecto activo en los momentos que definas.

![Programaciones](img/44-programaciones.png)

Las programaciones **solo se ejecutan mientras el scheduler esté abierto** y el equipo encendido. El recuadro superior dice **Scheduler activo** (verde) o **Scheduler detenido** (ámbar).

- Para activarlo: **`scripts\scheduler.bat`** (o `python run.py --scheduler`) y **deja esa ventana abierta**.
- **Solo puede haber un scheduler por workspace**: un segundo se rechaza. Si uno se cierra de golpe, su bloqueo se recupera solo a los 120 segundos.
- No es un servicio de Windows. Si lo quieres permanente, crea una **tarea programada** que ejecute `scripts\scheduler.bat` al iniciar sesión.
- Busca lo que toca cada 30 segundos y ejecuta una programación tras otra. Las de un proyecto deshabilitado se omiten.

## 12.2 Crear una programación

En **Nueva programación** elige el **Flujo** y la **Frecuencia**:

| Frecuencia | Campos | Ejemplo |
|---|---|---|
| **Diario** | Hora (`02:00` por defecto), zona horaria | Todos los días a las 02:00 |
| **Lunes a viernes** | Hora, zona horaria | L–V a las 07:30 |
| **Semanal** | Día, hora, zona horaria | Los miércoles a las 18:00 |
| **Una sola vez** | Fecha y hora (`AAAA-MM-DDTHH:MM`), zona horaria | `2026-12-01T09:30` |
| **Cada N minutos** | Cada (1 a 10 080 minutos; 60 por defecto) | Cada 30 minutos |

- **Zona horaria IANA** (por ejemplo `America/Mexico_City` o `Europe/Madrid`): llega con la de tu navegador.
- **Si el equipo estuvo apagado:** **Ejecutar una vez al reiniciar** u **Omitir ejecuciones perdidas**. Una ejecución es «perdida» si el scheduler la encuentra con **más de 2 minutos de retraso**.

Pulsa **Programar**. Si un dato no es válido (hora, fecha pasada, zona desconocida…), se te dice cuál.

## 12.3 La lista de programaciones

Cada una muestra su flujo y su regla, si está **Activa** o **Pausada**, la **Próxima** ejecución y la **Última** con lo que pasó: «ejecutada» con su resultado, «omitida (perdida)», «omitida (proyecto deshabilitado)» o por qué no se pudo ejecutar.

| Botón | Acción |
|---|---|
| **Pausar / Activar** | La detiene o la reanuda; al activarla se recalcula la próxima ejecución. |
| ✏ **Editar** | Abre la programación con sus valores (flujo, frecuencia, hora, zona…) para cambiarla; al guardar se recalcula la próxima ejecución. |
| ▶ **Ejecutar ahora** | Corre el flujo sin esperar. Un cuadro muestra cada paso al terminar, con **Cancelar tras el paso en curso**; al final se abre el detalle. |
| 🗑 **Eliminar** | La quita. No afecta al flujo. |

Una programación no se edita: elimínala y crea otra. La de **Una sola vez** se desactiva al ejecutarse. Los resultados quedan en el **Historial**, ejecutados por «Programación automática».

## 12.4 Variables y secuencias

En **Automatización → Variables y secuencias** ves los valores que nadie escribe a mano.

![Variables integradas y consecutivos](img/80-secuencias.png)

**Variables integradas.** Se calculan solas en cada envío. La pantalla muestra lo que serían ahora mismo y las copia con un clic:

| Variable | Valor |
|---|---|
| `{{now_date}}` | Fecha (`AAAA-MM-DD`), en UTC |
| `{{now_time}}` | Hora (`HH:MM:SS`), en UTC |
| `{{now_iso}}` | Fecha y hora ISO 8601 |
| `{{now_epoch}}` | Segundos desde 1970 |
| `{{uuid}}` | Identificador único |
| `{{seq}}` | Consecutivo global |

**Consecutivo global `{{seq}}`.** Es uno para todos los proyectos. Cada envío que lo usa lo avanza en uno, salvo en un flujo con su **Consecutivo propio**. Cambia su **Próximo valor** y pulsa **Guardar**.

**Consecutivos con nombre `{{seq:nombre}}`.** Son del proyecto activo. Cada uno aparece solo, empezando en 1, la primera vez que se usa. Para elegir cómo empieza, créalo antes con **Crear**:

| Campo | Descripción |
|---|---|
| **Nombre** | Hasta 100 letras, números, `_`, `-`, `.` o `:`, sin espacios. Único en el proyecto, sin distinguir mayúsculas. |
| **Empieza en** y **Avanza de a** | 1 y 1 por defecto. |
| **Formato** (opcional) | Lleva `{n}` una vez; `{n:04}` completa con ceros: `FAC-{n:04}` da `FAC-0001`. |

En la lista puedes copiar cada uno, ver el próximo, cambiar sus valores (💾) o eliminarlo (🗑). Si un caso vuelve a usar uno eliminado, arranca de nuevo en 1.

## 12.5 Conjuntos de datos

Un **conjunto de datos** guarda valores de referencia del proyecto (nombres, cuentas, rangos…) en filas y columnas. Está en **Automatización → Conjuntos de datos**.

![Conjuntos de datos del proyecto](img/81-conjuntos-datos.png)

**Desde un archivo.** Elige o arrastra uno de hasta 10 MB, en UTF-8. Se muestran sus columnas y primeras filas; ponle nombre y pulsa **Guardar conjunto** (o **Descartar**).

| Archivo | Cómo se lee |
|---|---|
| `.txt` | Un valor por línea, en una columna `valor`. |
| `.csv` | La primera fila da las columnas. Separado por comas, punto y coma, tabuladores o barras. |
| `.json` | Una lista de objetos, o de valores sueltos. |

**A mano.** Escribe el nombre, agrega o quita columnas y filas (**Agregar fila**) y pulsa **Guardar conjunto**.

Admite hasta 20 000 filas y 200 columnas, y necesita al menos una fila y una columna. Las filas vacías se descartan. El nombre es único en el proyecto.

**Cómo se usa**

- `{{random:nombre.columna}}` en una petición toma un valor al azar en cada envío. Con una sola columna basta `{{random:nombre}}`.
- Un **sorteo** de un flujo toma una fila por corrida, y todos sus pasos la comparten con `{{draw:alias.columna}}` (ver [capítulo 10](#cap-10)). El detalle de la corrida dice qué fila salió.

**En la lista**, cada conjunto muestra sus filas y columnas, quién **sortea de él**, quién **lo nombra** y su **Uso** (clic para copiar). **Ver muestra** enseña una fila al azar (**Otra fila** para repetir), ✎ lo edita y 🗑 lo elimina. No se elimina mientras un flujo sortee de él. Si cambias su nombre o el de una columna, cámbialo también en las pruebas que lo nombran: el editor las lista.

---

# 13. Historial, evidencias y defectos

Lo que se ejecutó, la evidencia que dejó y lo que hay que corregir. Está en el menú **Resultados**; el **Resumen**, en el menú principal.

![Historial de ejecuciones](img/45-historial-ejecuciones.png)

## 13.1 Buscar en el Historial

El **Historial** reúne lo ejecutado de **casos, flujos y suites guardados** (a mano, por programación o por un agente) y las capturas. Los envíos sueltos del Banco de trabajo tienen su propio historial (ver [capítulo 3](#cap-3)).

- Filtra por **Estado** (Pasó, Falló, Error, Cancelada, Omitido), **Tipo** (API, UI, Flujo, Suite, Captura) y **Buscar por nombre**.
- La tabla muestra **Inicio**, **Tipo**, **Nombre**, **Estado**, **Detalle** (código y tiempo, cuántos pasos o miembros, o el error) y **Ejecutado por**. Ordena por **Inicio** y pagina de 15, 50 o 100.
- **Ejecutado por** es una cuenta, «Programación automática» o «Agente (CLI / API)».
- Sin proyecto activo se muestran las de todos, con su **Proyecto**.

## 13.2 El detalle de una ejecución

![Detalle de una ejecución fallida](img/46-detalle-ejecucion.png)

Un clic en una fila abre su detalle:

- **Flujo:** sus pasos con estado, alias, ambiente e intentos, y **Ver detalle** de cada uno.
- **Suite:** cada flujo o caso miembro, con su estado y **Ver detalle**.
- **Caso API:** petición, enriquecimientos aplicados, **Petición enviada**, aserciones ✓/✗ con lo obtenido, variables extraídas y **Respuesta**. Si falló, **Brief para agente** da el fallo con todo su contexto, para **Copiar Markdown** o **Descargar failure.json** (ver [capítulo 17](#cap-17)).
- **Caso UI:** cada paso con ✓/✗ (y su captura, si el caso captura cada paso), la captura final, la **traza** si falló y el **video** si el caso lo graba. Si falló, **Brief para agente** dice qué paso se rompió (con su definición y lo que dijo el navegador), cómo fueron los demás, dónde terminó la página y qué evidencia quedó. Cada archivo se descarga con su botón; el video, también con **Guardar video en mi carpeta**. Para abrir una traza: `python -m playwright show-trace archivo.zip`.
- **Captura:** la imagen o el video, para descargar.

![Brief para agente de una ejecución fallida](img/47-brief-agente.png)

En un caso API o UI que falló, **Reportar defecto** abre el reporte con su evidencia (ver [13.5](#s-13-5)).

En un caso API o UI, **Pedir veredicto al modelo** le pregunta al modelo de IA en uso (ver [15.8](#s-15-8)) si la corrida **cumple su objetivo y por qué**. Lo evalúa contra la funcionalidad del flujo del que era un paso; si no la hay, lo infiere del caso y sus aserciones. El veredicto no se guarda, pero sale en las evidencias que descargues mientras el detalle siga abierto.

## 13.3 Llevarte la evidencia

El detalle de un caso, un flujo o una suite ofrece:

| Botón | Acción |
|---|---|
| **Ver en pestaña nueva** | Abre la evidencia como página web. |
| **Guardar en mi carpeta** | La escribe en HTML en la carpeta de evidencia (ver [15.7](#s-15-7)), sin pisar archivos. |
| **HTML**, **PDF**, **Word**, **Markdown** | La descarga en ese formato, con el mismo contenido. |
| **Enviar a Jira/Azure DevOps** | La adjunta a un ticket: elige la **Integración**, el **Ticket** o work item y el **Formato** (PDF por defecto). |

La evidencia lleva el veredicto (si lo pediste), el estado, un resumen y cada paso: petición, respuesta (hasta 4000 caracteres), aserciones y pasos de UI. Las capturas van dentro, como imagen: la final de una prueba UI, la de cada paso si la prueba las toma, y las del Banco de trabajo; en Markdown, como enlace. Si una captura ya se borró, lo dice. Un flujo dentro de una suite anida sus pasos.

Para enviarla, el proyecto debe estar conectado a un gestor, y tanto la instalación como el proyecto deben **dejar salir la evidencia** (ver [15.9](#s-15-9)).

## 13.4 Retención y limpieza

En **Retención de evidencias**, al final del Historial, indica **Conservar (días)** (30) y **Conservar como máximo** (1000, por proyecto) y pulsa **Purgar ahora**. Antes de confirmar dice cuánto se elimina. Se van, del proyecto activo (o de todos, si no hay uno), las corridas más antiguas y las que pasen del máximo, **con sus archivos**. Las que un defecto **abierto** necesita se conservan. No se puede deshacer.

Las ejecuciones guardan el cuerpo enviado y la respuesta (hasta 50 000 caracteres): trátalas como información restringida.

## 13.5 Reportar un defecto

Un **defecto** guarda lo que falló con su evidencia, sigue su corrección y se **verifica ejecutando otra vez la prueba que lo detectó**. Se reporta desde:

- el **detalle de una ejecución** fallida: **Reportar defecto**;
- el **Banco de trabajo**: el icono 🐞 de la barra, con lo último que probó la pestaña;
- **Resultados → Defectos**: **Reportar a mano**, sin evidencia.

Indica **Qué está mal**, **Severidad** y **Prioridad** (Crítica, Alta, Media o Baja) y, si quieres, una **Descripción**. Si esa prueba ya tiene defectos abiertos, se listan primero: puede ser uno de ellos. Cada defecto recibe un código (`DEF-001`…); el prefijo se elige en el proyecto, en **Identificadores**, antes del primer defecto.

![Lista de defectos](img/82-defectos-lista.png)

La lista se abre con los **Abiertos**. Filtra por **Estado** y **Severidad**, o **busca por código o título**. Cada fila dice cómo se detectó, con qué prueba y cuándo. Un clic lo abre.

## 13.6 El ciclo de un defecto

![Detalle de un defecto](img/83-defecto-detalle.png)

| Estado | Qué puedes hacer |
|---|---|
| **Detectado** | **Confirmar**, **Marcar corregido**, **Rechazar** (con motivo), **Duplicado de…**, **Entregar**, **Verificar** |
| **Confirmado** | **Marcar corregido**, **Rechazar**, **Duplicado de…**, **Entregar**, **Verificar** |
| **Entregado** | **Marcar corregido**, **Verificar** |
| **Corregido** | **Verificar**, **Reabrir**; **Cerrar a mano** solo si no hay prueba con que verificarlo |
| **Cerrado**, **Rechazado**, **Duplicado** | **Reabrir** |

Reabrir lo deja **Confirmado**. **Verificar** aparece mientras el defecto esté abierto y exista la prueba que lo detectó. **Exportar** lo baja como **Defecto (JSON)**, **Markdown**, **HTML**, **PDF** o **Word**.

**Verificar** ejecuta la prueba otra vez, dentro de su flujo si era un paso de él. Esa ejecución cuenta en el Historial. Si pasa, el defecto queda **Cerrado**; si falla, vuelve a **Confirmado**. Si no se pudo ejecutar, no cambia nada.

Pestañas:

- **Detalle:** título, severidad, prioridad, descripción, pasos para reproducir, resultado esperado y obtenido, impacto y solución temporal. Se guardan con **Guardar**.
- **Evidencia:** dónde y cuándo se detectó, con qué prueba, flujo y ambiente; **Abrir la prueba en el banco**, **Ver la ejecución**, y el fallo tal como era al reportarlo (diagnóstico, petición, respuesta, brief para un agente).
- **Verificaciones:** cada intento, si pasó, quién y cuándo.
- **Historial:** cada versión y cada entrega.

## 13.7 Entregar un defecto a Jira o Azure DevOps

Con una conexión que reciba los defectos del proyecto (ver [15.9](#s-15-9)), **Entregar** muestra **lo que sale** antes de enviarlo:

1. Elige **Crear un work item nuevo** o **Vincular a uno que ya existe** (se le añade un comentario).
2. Marca **Adjuntar la evidencia (PDF y ltw.failure/1)**, si la política lo permite y el defecto la tiene.
3. Pulsa **Entregar**. Lo creado lleva la etiqueta `LTW`.

![Entregar un defecto al gestor](img/84-defecto-entregar.png)

El defecto queda **Entregado**, con el enlace al gestor y su estado allá. El estado se vuelve a leer al abrir el defecto (si pasó más de un minuto) o con **Actualizar estado**. Si el gestor lo da por corregido, aquí pasa a **Corregido** y espera la verificación.

Después de verificar, se te pregunta si quieres actualizar el ticket con un comentario: **Cerrar allá** (pasó) o **Reactivar allá** (falló), o **No, solo en LTW**.

## 13.8 Resumen ejecutivo y reporte de estatus

Para quien **no** quiere leer ejecuciones una por una: *¿cómo estamos?, ¿mejora o empeora?, ¿qué falla y desde cuándo?*. Está en **Resumen**.

![Resumen ejecutivo del proyecto](img/56-resumen-ejecutivo.png)

**Semáforo**, con sus razones:

| Color | Cuándo |
|---|---|
| **VERDE** | Éxito del periodo de **95 %** o más, y nada de lo que sigue. |
| **ÁMBAR** | Hay casos fallando, el éxito está entre 80 % y 95 %, hay cambios sin aviso en interfaces observadas o programaciones vencidas (más de 10 minutos). |
| **ROJO** | Un **flujo** o una **suite** falla en su última ejecución, o el éxito baja de **80 %**. |
| **SIN DATOS** | Todavía no hay ejecuciones. |

Las ejecuciones **canceladas u omitidas** no cuentan.

**Periodo.** **7, 14, 30 o 90 días** (14 por defecto), comparado con el anterior de la misma duración.

**Qué muestra**

- **Indicadores:** tasa de éxito, flujos sanos, casos fallando, casos sin ejecutar, ejecuciones y respuesta media.
- **Ejecuciones por día:** verdes las que pasaron, rojas las que fallaron.
- **Flujos:** último estado, sus últimas 12 ejecuciones, porcentaje de éxito, cambio y **Detalle**.
- **Qué está fallando y desde cuándo:** cada caso cuya última ejecución no pasó, desde cuándo, cuántas seguidas, el motivo y el responsable (si un agente lo indicó en `code_hints`).
- **Casos inestables:** cambiaron de estado al menos dos veces en el periodo.
- **Más lentos:** los 5 de mayor tiempo medio.
- **Interfaces observadas y programaciones:** cambios sin aviso y estado del scheduler.

**Reporte de estatus** baja el mismo contenido, con las suites incluidas:

| Formato | Para qué |
|---|---|
| **Página web (.html)** | Un solo archivo, para abrir o adjuntar a un correo. |
| **PDF** | Para presentar o archivar. |
| **Markdown (.md)** | Para un wiki o un PR. |
| **Datos (.json)** | Formato `ltw.status/1`, para otras herramientas. |

![El reporte de estatus exportado](img/57-reporte-estatus.png)

Lo que escribas en **Comentarios para el reporte** se incluye en el archivo. **Copiar resumen** deja en el portapapeles un texto corto con el estado, las razones y los principales fallos.

**Desde la línea de comandos:**

```
python run.py --status-report reporte.html --project "Mi proyecto" --days 14 --notes "Texto opcional"
```

La extensión elige el formato (`.html`, `.pdf`, `.md`, `.json`); `--days` va de 1 a 365. Código de salida: `0` verde o sin datos, `1` ámbar o rojo, `2` error de uso.

> **Qué no hace.** El resumen refleja lo que **se ejecutó**. Cuanto más regulares sean las ejecuciones, más fiable es la tendencia.

## 13.9 Capturas y video del Banco de trabajo y de las conversaciones

Dos iconos guardan lo que ves como evidencia. Están en la barra del Banco de trabajo (pestañas API y UI) y entre las acciones de una conversación (el **+**).

- 📷 **Captura:** una foto del panel.
- 🎥 **Video:** una foto por segundo, en `.webm`. Pulsa el mismo icono para detenerlo. No es un video fluido, y solo graba ese panel.

Cada una queda en el Historial y al terminar se abre. En el asistente de una conversación, un mensaje con «captura» o «video» hace lo mismo. Funcionan sin conexión a internet.

---

# 14. Importar / Exportar

![Importar y exportar](img/55-importar-exportar.png)

Los **paquetes ZIP** pasan trabajo entre personas o instalaciones, o lo respaldan. Están en **Resultados → Importar / Exportar**.

## 14.1 Exportar

Elige **Qué exportar**:

| Opción | Contenido |
|---|---|
| **Todo el workspace** | Todos los proyectos con lo suyo, y los esquemas y plantillas de la biblioteca global. |
| **Solo el proyecto activo** | El proyecto con sus esquemas y plantillas, ambientes, módulos y componentes, funcionalidades, consecutivos, conjuntos de datos, historias, casos de prueba, casos ejecutables, flujos, suites, programaciones, integraciones y colecciones compartidas. |
| **Flujos y casos seleccionados** | Los elegidos **con lo que necesitan**: casos, ambientes, componentes, conjuntos de datos, consecutivos y lo que especifican. |

Sin proyecto activo solo está la primera. Con **Incluir el historial** viajan también las ejecuciones, **sin** lo que se envió ni lo que se recibió. Pulsa **Exportar (.zip)**.

**Qué NO viaja (a propósito):** los **secretos**; las variables de nombre sensible (`token`, `password`, `secret`, `key`, `authorization`, `cookie`…) y los headers de credenciales con un valor fijo (los que usan `{{secret:NOMBRE}}` sí viajan); los archivos de evidencia; los defectos; lo aprendido por el Observador; los usuarios, los modelos de IA y la configuración. Las **programaciones viajan desactivadas**.

## 14.2 Importar

1. Elige la **Estrategia**:

| Estrategia | Efecto |
|---|---|
| **Fusionar (deja como está lo que ya existe)** | Agrega lo nuevo y no toca lo existente. |
| **Reemplazar lo que ya existe** | Además, deja lo existente como en el paquete, en una versión nueva. Conserva tus credenciales. |
| **Importar como copia nueva** | Crea todo con **identificadores nuevos**, en un proyecto aparte. |

2. **Elige o arrastra** un `.zip` (hasta 50 MB).
3. Aparece **lo que haría**: cuántos elementos de cada tipo son nuevos, se reemplazan, quedan sin cambios o se omiten, y las **advertencias** (una prueba que llega sin su credencial, un código que ya tiene otro, un gestor sin autorizar…). **Aún no se ha escrito nada**; puedes cambiar la estrategia y comparar.
4. Pulsa **Confirmar importación**. Es **todo o nada**.

Un elemento es el mismo si tiene el mismo identificador; los módulos, funcionalidades, consecutivos y conjuntos de datos de un proyecto, también si se llaman igual. Un consecutivo nunca retrocede.

**Seguridad del paquete.** Se rechaza si tiene entradas duplicadas, dañadas o que no son de un paquete, entradas de más de 10 MB, más de 50 000 entradas o más de 200 MB descomprimidos. Un paquete nunca autoriza un servicio externo.

## 14.3 Diagnóstico

**Descargar diagnóstico** genera un ZIP con versiones, cuánto hay de cada cosa, los ambientes y el registro reciente, **sin secretos**, para reportar un problema.

## 14.4 Reiniciar el workspace

En la **Zona de peligro**, **Reiniciar workspace (borra todo)** borra **todo**: proyectos, historial, defectos, usuarios, modelos de IA, la memoria del asistente y la configuración. Pide escribir `REINICIAR` y no se puede deshacer; al terminar se crea la primera cuenta de nuevo. Con **Conservar evidencias** quedan las capturas, trazas y videos. Los secretos guardados no se tocan. Si la instalación usa la base compartida del equipo (Azure SQL), la tarjeta lo advierte: reiniciar la borra para todas las personas que la usan. Por línea de comandos: `python run.py --reset-workspace --yes [--keep-evidence]`.

> **Atención.** Borra la base en uso. Si es compartida, la de todo el equipo.

---

# 15. Trabajo en equipo, base de datos e integraciones

LTW es **local**. Para trabajar con otras personas puedes pasar paquetes o compartir la base de datos.

## 15.1 Paquetes (traspaso)

Una persona exporta un **paquete** y la otra lo **importa** con vista previa (ver [capítulo 14](#cap-14)). Es lo más simple y no requiere infraestructura. Los **secretos no viajan**: cada quien crea los suyos con el mismo nombre (ver [capítulo 7](#cap-7)).

## 15.2 Una carpeta compartida

Apunta `FEID_QUALITY_HOME` de cada persona a la **misma carpeta** antes de arrancar:

```bat
set FEID_QUALITY_HOME=\\servidor\compartido\ltw
scripts\run.bat
```

- En un **recurso de red**, la base usa un modo de escritura seguro para red.
- Cada operación **espera** hasta 5 segundos a que otra persona termine de escribir.
- Si dos personas editan el **mismo caso, flujo, suite o elemento de una colección** en el Banco de trabajo, la segunda recibe un aviso al guardar y **no sobrescribe** el trabajo de la primera.

**No se comparten** los **secretos**: están en el Administrador de credenciales de cada equipo.

> **Límites.** Está pensado para **pocas personas a la vez**. Algunos NAS no respetan bien los bloqueos de archivos; si ves comportamientos extraños, trabaja por paquetes o con Azure SQL. El token de la API para agentes vive en la base: quien la abra puede verlo. Haz **copias de seguridad** copiando la carpeta de datos con la aplicación cerrada.

## 15.3 Cuentas

Cada persona entra con **su propia cuenta**, con correo y contraseña o con su usuario de Windows (ver [capítulo 2](#cap-2)). La cuenta dice quién **creó** y quién **ejecutó** cada cosa.

En tu nombre, arriba a la derecha, **Usuarios** lista las cuentas: ✎ edita nombre, apellidos y correo; la llave cambia **tu** contraseña (8 caracteres o más); 🗑 elimina la cuenta, y lo que hizo queda. La última no se elimina. Una nueva se crea en la pantalla de entrada. **Todas las cuentas tienen el mismo acceso.**

## 15.4 Azure SQL

Los datos pueden vivir en **Azure SQL** en vez de en un archivo. En **Configuraciones → Base de datos**, **Base en uso** dice cuál se usa y **Conexión a Azure SQL** pide servidor, base de datos, usuario, puerto (1433) y contraseña:

![Base de datos](img/85-base-de-datos.png)

- **Probar conexión** comprueba que se puede entrar, sin tocar nada. Si no, dice por qué (firewall, contraseña, base inexistente, certificado).
- **Guardar** la prueba y la guarda; la contraseña va al Administrador de credenciales de este equipo. No cambia la base en uso. Puedes dejar la contraseña vacía si no cambias a dónde va.
- **Guardar y usar** además la elige para el próximo arranque. Si la base está vacía, la prepara.
- **Preparar la base** crea o actualiza sus tablas para esta versión. Avisa al equipo: los demás tendrán que actualizar la aplicación.
- **Usar Azure SQL** y **Volver a SQLite** cambian de una a otra. La conexión queda guardada.

Los cambios piden escribir **CONFIRMAR** y valen al **reiniciar** la aplicación. Los datos no se mueven solos (ver [15.6](#s-15-6)).

**Con variables de entorno** (mandan sobre la pantalla, que lo avisa):

```bat
set LTW_BACKEND=azure_sql
set LTW_AZURE_SQL_SERVER=tu-servidor.database.windows.net
set LTW_AZURE_SQL_DATABASE=tu_base
set LTW_AZURE_SQL_USER=tu_usuario
set LTW_AZURE_SQL_PASSWORD=tu_contraseña
scripts\run.bat
```

**Por línea de comandos:** `python run.py --check-storage` dice qué base está en uso y si conecta; `python run.py --prepare-storage --yes` la prepara.

Si al arrancar la base no se puede abrir, la aplicación dice por qué. Para entrar mientras tanto con la base local, arranca con `LTW_BACKEND=sqlite`.

**Límites.** La base debe estar vacía o ser de esta aplicación. Entra con usuario y contraseña de SQL. La conexión va siempre cifrada; si tu servidor usa un certificado propio, indícalo en `SSL_CERT_FILE`. Los secretos y los archivos de evidencia se quedan en cada equipo.

> **«El servidor tiene desactivado el acceso público»** o **«El firewall del servidor no deja entrar a este equipo»**: se corrige en el Portal de Azure, en el **Networking** del servidor, habilitando el acceso y agregando tu IP.

## 15.5 Compartir la configuración con el equipo

**Modelos de IA** y **Base de datos** muestran la tarjeta **Exportar / importar configuración del equipo**:

- **Exportar:** elige **Modelos de IA**, **Base de datos** o ambas, escribe una **frase de cifrado** (8 caracteres o más) y descarga `ltw-config-equipo.json`, cifrado con ella. Incluye las claves de los modelos y la contraseña de Azure SQL. Comparte la frase por un **canal distinto** del archivo.
- **Importar:** sube el archivo y escribe la misma frase. **Nada se pone en uso solo.** Un modelo cuyo nombre choque con otro se **omite** y se avisa. Los de la nube llegan **sin autorizar**.

## 15.6 Llevar datos entre SQLite y Azure SQL

Con una conexión guardada, **Llevar datos de una base a la otra** hace lo mismo que exportar de una e importar en la otra. No cambia cuál se usa.

- **Sentido:** SQLite → Azure SQL, o Azure SQL → SQLite.
- **Estrategia:** **Fusionar** deja como está lo que ya existe; **Reemplazar** lo cambia por lo del origen y pide escribir **CONFIRMAR**.
- **Con el historial:** también las ejecuciones, sin lo enviado ni lo recibido.
- **Vista previa** dice qué pasaría, sin escribir nada. **Llevar los datos** aparece después. Es **todo o nada**.

No lleva lo que tampoco lleva un paquete (ver [14.1](#s-14-1)), ni cuentas, modelos de IA o defectos: al pasar a usar la otra base, si no tiene cuentas, la aplicación pide crear la primera. Los contadores de códigos sí viajan, así que un código nunca se repite.

## 15.7 Carpeta de evidencia, límites y memoria del asistente

También en **Configuraciones → Base de datos**:

- **Carpeta de evidencia:** la ruta donde dejan archivos los botones **Guardar en mi carpeta**. Debe existir y poder escribirse. Vale para toda la instalación y nunca se usa sola ni pisa archivos.
- **Límites:** lo que puede pesar un archivo adjunto de una petición multipart (por omisión 5 MB) y la petición completa (por omisión 20 MB). El de la petición no puede ser menor que el de un archivo; el máximo es 1024 MB. **Valores por omisión** los restablece.
- **Memoria del asistente:** lo que has hablado con el asistente en historias, casos de prueba y conversaciones. Solo lo ves tú. Borra una con 🗑 o todas con **Borrar todas** (pide **CONFIRMAR**).

## 15.8 Modelos de IA

En **Configuraciones → Modelos de IA** registras los modelos, locales o en la nube, y eliges cuál está **en uso**: es el que consultan los asistentes de la aplicación.

![Modelos de IA](img/86-modelos-ia.png)

La tabla dice el proveedor, el modelo, si es **Local** o **Nube**, cuál está **En uso** y qué le falta al que no puede contestar. ⚡ lo pone en uso, ✎ lo edita y 🗑 lo elimina con su clave. También puedes elegirlo en el asistente del Banco de trabajo. Si ninguno está en uso (el primero que registras, o después de eliminar el que lo estaba), el que guardas queda en uso.

**Nuevo modelo** pide:

| Campo | Descripción |
|---|---|
| **Nombre** | Para reconocerlo; único. |
| **Proveedor** | Ollama, Docker Model Runner, LM Studio, otro servidor local, Azure AI Foundry / Azure OpenAI, OpenAI, Anthropic o personalizado. Al elegirlo se rellenan los datos de conexión. |
| **Protocolo** | Compatible con OpenAI o Anthropic. |
| **URL base** y **Modelo (o nombre del despliegue)** | A dónde se llama y qué modelo. |
| **Autenticación** | Sin clave, `Authorization: Bearer`, cabecera `api-key` o `x-api-key`. |
| **Clave de API** | Va al almacén de credenciales; nunca se muestra. Vacía conserva la guardada. |
| **Nombre de su secreto o variable de entorno** (opcional) | Para tomar la clave de otro secreto. |
| **Permitir enviar datos fuera de esta máquina** | Necesario para un modelo que no es local. |
| **Tiempo de espera (s)** | De 5 a 600; 120 por defecto. |

**Probar conexión** comprueba que conteste, sin enviarle nada de tu trabajo. **Guardar modelo** lo registra. Una suscripción de chat (Claude Max, ChatGPT Plus) no incluye clave de API.

## 15.9 Integraciones con Jira y Azure DevOps

En **Automatización → Integraciones** dices a qué gestores se entregan los defectos y la evidencia.

![Integraciones](img/87-integraciones.png)

**Gestores de la instalación.** **Nuevo gestor** pide:

| Campo | Descripción |
|---|---|
| **Gestor** y **Nombre** | Azure DevOps o Jira (Cloud). El tipo no cambia después. |
| **Organización** (Azure DevOps), o **Sitio** y **Email de la cuenta** (Jira) | Cómo llegar a él. |
| **URL base** (opcional) | Solo para Azure DevOps Server u otra URL. |
| **Nombre del secreto** y **Valor** | El PAT de Azure DevOps o el token API de Jira. El valor va al almacén de credenciales; aquí solo queda el nombre. |
| **La instalación autoriza este gestor** | Marcado por defecto. Sin él no sale nada. |
| **La instalación deja salir la evidencia hacia él** | Sin marcar por defecto. |

Cada gestor muestra quién lo usa, si su secreto está disponible y si deja salir la evidencia, con **Probar**, ✎ y 🗑 (desconecta los proyectos que lo usan).

**Conexiones de este proyecto.** **Conectar** pide:

| Campo | Descripción |
|---|---|
| **Gestor** | Uno de la instalación. |
| **Proyecto de Azure DevOps** / **Clave del proyecto de Jira** | A dónde va. En Jira solo es obligatoria si recibe los defectos. |
| **Los defectos de este proyecto van aquí** | Solo una conexión los recibe. |
| **Tipo de work item de los defectos** | `Bug` por defecto. |
| **Este proyecto deja salir la evidencia** | Solo puede restringir lo que la instalación permite. |

En cada conexión:

- **Probar** confirma que el secreto llega al proyecto de allá.
- **Asignar/Estado** cambia un ticket: escribe su número o clave, pulsa **Leer** para ver cómo está, e indica a quién asignarlo, el nuevo estado, o ambos.
- ✎ la edita y 🗑 desconecta el proyecto; el gestor queda en la instalación.
