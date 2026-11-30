---

# 11. Observador de interfaces

El **Observador** responde a una pregunta difícil cuando hay varios componentes desarrollados por equipos o empresas distintas: **¿qué entra y qué sale realmente de cada uno?** Aprende, **solo de JSON**, la forma real de las llamadas y te avisa cuando alguien la cambia **sin avisar**.

![Catálogo del observador con un componente y sus interfaces](img/51-observador-catalogo.png)

## 11.1 Dos fuentes, un solo catálogo

| Fuente | Cómo funciona | Cuándo usarla |
|---|---|---|
| **Tap** (proxy ligero) | Un pequeño proxy que escucha en tu equipo y **reenvía todo** al componente destino **sin modificarlo**, registrando el JSON. Apuntas al tap el componente que llama, en lugar de apuntarlo al destino. | Quieres ver el tráfico **real** entre componentes (en pruebas o preproducción). |
| **Historial** | **Aprender del historial** usa las peticiones y respuestas de tus **ejecuciones ya registradas**. Cada ejecución cuenta una sola vez. | No puedes (o no quieres) poner un proxy. |

Las interfaces se agrupan por el **nombre del componente**: tap e historial solo se unifican si usan el mismo nombre (en el historial, el nombre del **ambiente**).

## 11.2 Crear y usar un tap

![Formulario para crear un tap](img/50-observador-tap-form.png)

En **Nuevo tap (proxy de observación)** completa:

| Campo | Descripción |
|---|---|
| **Componente (nombre)** | Nombre del servicio observado. Obligatorio. |
| **Empresa / equipo** y **Responsable** | Opcionales; se muestran en la tarjeta del componente (útil con componentes de distintos equipos). |
| **Puerto local** | Entre 1024 y 65535; no puede repetirse ni estar ocupado por otro programa. Sugiere `9101` más el número de taps ya creados. |
| **Protocolo** y **Dirección del componente destino** | `https` por defecto. Puede incluir un prefijo de ruta. |
| **Contrato OpenAPI del componente** (opcional) | Si lo eliges, las rutas se **normalizan con sus plantillas** (`/users/{userId}`) y puedes comparar lo observado con lo declarado. |

Pulsa **Crear tap** y luego **Iniciar**. El tap queda activo con su dirección `http://127.0.0.1:PUERTO → destino` y un contador de llamadas. **Detener** lo para; el 🗑 lo elimina (el catálogo aprendido se conserva).

**Para observar:** cambia la URL del componente consumidor para que apunte a `http://127.0.0.1:PUERTO` en lugar del destino. Todo lo que pase se reenvía sin cambios y se registra.

> Un tap **solo escucha en tu equipo** (`127.0.0.1`), habla HTTP simple con quien lo llama (hacia el destino sí puede usar https), reenvía una petición por conexión y rechaza cuerpos `chunked` o mayores de 5 MB. Se detiene al cerrar la aplicación.

## 11.3 El catálogo

Arriba, una **tarjeta por componente** con su empresa/responsable, número de interfaces y llamadas, y una insignia: *«n cambio(s) sin aprobar»* (rojo), *«n sin línea base»* (gris) o *«sin cambios»* (verde). Un clic en la tarjeta filtra el catálogo por ese componente.

La tabla lista cada **interfaz** (componente + método + ruta normalizada: `/api/users/42` → `/api/users/{id}`; los UUID se normalizan a `{uuid}` y las cadenas hexadecimales largas a `{hash}`) con **llamadas**, **códigos** (`200×4, 404×1`), **última vez** y **estado**. Puedes filtrar por componente y buscar por ruta; un clic en una fila abre su detalle.

## 11.4 Detalle de una interfaz

![Campos aprendidos de una interfaz](img/52-interfaz-campos.png)

Resumen: llamadas, tiempo promedio, códigos, desde/hasta cuándo, parámetros de query y respuestas **no JSON** (se cuentan pero no se analizan). Botones:

| Botón | Acción |
|---|---|
| **Fijar línea base** / **Aceptar cambios y fijar línea base** | Congela la forma actual como «lo conocido y aceptado». |
| **Crear caso de regresión desde la última muestra** | Genera un caso API con esa petición y aserciones de **estructura** (JSON Schema). Los valores sensibles enmascarados se vuelven variables `{{password}}` que **debes completar**: el caso no se ejecuta hasta entonces. |
| **Olvidar esta interfaz** | Borra lo aprendido (no afecta tus casos). |

**Pestaña Campos.** Por cada solicitud y cada código de respuesta: una tabla con **Campo** (`$.id`, `$.items[*].name`), **Tipos**, **Presencia** (cuántas veces viene, p. ej. `4/4 (100%)`), **Obligatorio** (✓) y **Ejemplos**, más el **JSON Schema observado** (desplegable). Un campo se considera **obligatorio** si apareció en **todas** las ocurrencias de su objeto, y **solo con 2 o más observaciones** (con una sola, el aviso lo recuerda).

**Pestaña Muestras.** Las últimas 5 llamadas (solicitud y respuesta) con los valores sensibles como `***`.

## 11.5 Detectar cambios sin aviso

1. Cuando la interfaz tenga suficientes observaciones, pulsa **Fijar línea base**.
2. Desde entonces, cada llamada nueva se compara con esa base. El observador registra, con el número de veces que ocurrió:

| Cambio | Significa |
|---|---|
| **Campo nuevo** | Apareció un campo que no estaba en la línea base. |
| **Tipo distinto** | Un campo cambió de tipo (por ejemplo, `integer` → `string`). |
| **Campo requerido ausente** | Un campo obligatorio en la base ya no viene siempre. |
| **Código HTTP nuevo** | Apareció un código de estado que no se había visto. |

![Cambios detectados respecto a la línea base](img/53-interfaz-cambios.png)

El estado de la interfaz pasa a **«n cambio(s)»** (rojo) en el catálogo, la tarjeta del componente y el detalle. Si el cambio es **legítimo**, pulsa **Aceptar cambios y fijar línea base**: lo nuevo pasa a ser lo conocido y la lista se vacía (queda registrado cuántos cambios se aceptaron).

> **Límite.** El observador detecta cambios de **forma** del JSON. Un cambio de **comportamiento** que no altera la forma (otro valor, otra regla de negocio) no se detecta: para eso usa los **casos de regresión**.

## 11.6 Comparar con el contrato (contrato vs realidad)

![Comparación con el contrato OpenAPI](img/54-interfaz-contrato.png)

En la pestaña **Contrato** elige un componente OpenAPI del proyecto y pulsa **Comparar con lo observado**. Se listan las diferencias: campos que se observan pero el contrato **no declara**, tipos que llegan **distintos**, campos requeridos por el contrato que **no siempre vienen** o nunca se observaron, y códigos de respuesta no declarados. Si el contrato no declara esa operación, se indica.

## 11.7 Privacidad

Los valores de campos con nombres sensibles (`password`, `pass`, `secret`, `token`, `authorization`, `api_key`, `cookie`, `credential`, `session`…) se guardan como `***`; los **headers no se guardan**. Aun así, el catálogo y las muestras contienen el JSON que pasó por el tap: **úsalo en preproducción** y con datos de prueba.

---

# 12. Programaciones

Una **programación** ejecuta una suite automáticamente en los momentos que definas.

![Programaciones](img/44-programaciones.png)

## 12.1 El scheduler

Las programaciones **solo se ejecutan mientras el scheduler esté abierto** y el equipo encendido. El recuadro superior indica si está **activo** (verde) o **detenido** (ámbar).

- Para activarlo: **`scripts\scheduler.bat`** (o `python run.py --scheduler`) y **deja esa ventana abierta**.
- **Solo puede haber un scheduler por workspace**. Un segundo se rechaza con «Ya hay otro scheduler activo». Si un scheduler se cierra de golpe, su bloqueo se **recupera solo a los 120 s**.
- No es un servicio de Windows. Si lo quieres permanente, crea una **tarea programada** de Windows que ejecute `scripts\scheduler.bat` al iniciar sesión.

## 12.2 Crear una programación

En **Nueva programación** elige la **Suite** y la **Frecuencia**:

| Frecuencia | Campos | Ejemplo |
|---|---|---|
| **Diario** | Hora, zona horaria | Todos los días a las 02:00 |
| **Lunes a viernes** | Hora, zona horaria | L–V a las 07:30 |
| **Semanal** | Día, hora, zona horaria | Los miércoles a las 18:00 |
| **Una sola vez** | Fecha y hora (`AAAA-MM-DDTHH:MM`), zona | `2026-12-01T09:30` |
| **Cada N minutos** | Cada (1 a 10 080 minutos) | Cada 30 minutos |

- **Zona horaria IANA** (por ejemplo `America/Mexico_City`, `Europe/Madrid`, `UTC`): la hora se interpreta en esa zona.
- **Si el equipo estuvo apagado:** **Ejecutar una vez al reiniciar** (si el scheduler arranca y la ejecución está vencida, se ejecuta **una vez**) u **Omitir ejecuciones perdidas** (se salta y se calcula la siguiente). Una ejecución se considera «perdida» si el scheduler la encuentra con **más de 2 minutos de retraso**.

Pulsa **Programar**. Si algún dato no es válido (hora, fecha pasada, zona desconocida…) se te explica el motivo.

## 12.3 La lista

Cada programación muestra la suite, su frecuencia, la **próxima** ejecución, la **última** y su resultado («ejecutada» u «omitida (perdida)»), y estos botones:

| Botón | Acción |
|---|---|
| **Pausar / Activar** | Detiene o reanuda (al activar recalcula la próxima ejecución). |
| ▶ | **Ejecutar ahora**, sin esperar. |
| 🗑 | Eliminar. |

Una programación **«Una sola vez»** se **desactiva sola** tras ejecutarse. Los resultados quedan en el **Historial**.

---

# 13. Historial de ejecuciones y evidencias

El menú **Historial** reúne los resultados de **casos y suites ejecutados** (manualmente o por programación). Es distinto del historial de peticiones del Espacio de trabajo (ver [3.2](#cap-3)).

![Historial de ejecuciones](img/45-historial-ejecuciones.png)

## 13.1 Buscar y filtrar

- **Estado** (Pasó, Falló, Error, Cancelada, Omitido), **Tipo** (API, UI, Flujo, Suite, Captura) y **Buscar por nombre**.
- La tabla muestra **Inicio**, **Tipo**, **Nombre**, **Estado** y **Detalle** (código y tiempo, o número de casos). Ordena por fecha y pagina de 15 en 15.
- Se muestran las ejecuciones del proyecto activo; sin proyecto activo, las de todos.

## 13.2 Ver el detalle

![Detalle de una ejecución fallida](img/46-detalle-ejecucion.png)

Un clic en una fila abre su detalle:

- **Flujo:** la lista de pasos con su estado, alias, ambiente e intentos, y **Ver detalle** de cada uno.
- **Suite** (grupo): cada Flujo o Caso suelto miembro, con su propio estado y **Ver detalle**.
- **Caso API:** petición, **reglas de enriquecimiento aplicadas**, **petición enviada**, aserciones ✓/✗ con lo obtenido, variables extraídas y la respuesta.
- **Caso UI:** cada paso con ✓/✗ (y, si el caso tiene «Capturar pantalla en cada paso» activado — ver [9.5](#s-9-5) —, un ícono 📷 propio junto al paso que abre esa captura en una pestaña nueva), la **captura de pantalla** del final de la corrida (visible en el cuadro y descargable con **Descargar captura**) y la **traza de Playwright** (si falló; **Descargar traza**). Para abrirla: `python -m playwright show-trace archivo.zip`.
- Si falló: **Brief para agente** (ver [capítulo 17](#cap-17)).

![Brief para agente de una ejecución fallida](img/47-brief-agente.png)

Las evidencias se sirven **solo desde el directorio de evidencias** de LTW; no es posible pedir otros archivos del equipo.

## 13.3 Evidencia descargable y envío a Jira/Azure DevOps

El detalle de cualquier ejecución (Caso API, Caso UI, Flujo o **Suite**) tiene, antes de las descargas, **«Ver en pestaña nueva»** y **«Guardar en mi carpeta»**. «Ver en pestaña nueva» abre el mismo HTML de la descarga en una pestaña aparte del navegador, sin bajar ningún archivo a propósito — queda igual en la carpeta interna de evidencias de la aplicación, sin la limpieza de retención (ver 13.4) porque no es una fila propia del Historial, así que no lo uses para datos que no debas conservar. «Guardar en mi carpeta» lo escribe, en cambio, en una carpeta propia tuya, configurada una sola vez en **Configuraciones → Base de datos** (validada ahí: tiene que existir y poder escribirse) — a demanda, nunca sola al terminar una corrida, y sin pisar un archivo existente (le suma un sufijo si hace falta). Si todavía no configuraste esa carpeta, el botón te dice dónde hacerlo.

Después, **«Descargar evidencia»**, con cuatro formatos — mismo contenido en los cuatro (petición enviada, respuesta, aserciones ✓/✗, capturas de UI, paso a paso): **HTML**, **PDF**, **Word** y **Markdown**. En un Flujo o una Suite, cada paso o miembro se expande con su propio detalle; si un miembro de una Suite es a su vez un Flujo, sus pasos quedan anidados adentro (en Markdown, como encabezados más profundos). El Word y el Markdown usan un formato simple (sin buscar igualar el diseño del PDF), pensados para adjuntar a mano a un ticket o pegar en un comentario/wiki.

Para adjuntarlo **automáticamente** sin descargar nada, ve a **Integraciones** (menú lateral): agrega el gestor de la instalación (**Jira**, Cloud en `atlassian.net`, o **Azure DevOps**) con su token/PAT como **secreto** del sistema (igual que la autenticación de un Ambiente) y, si corresponde, deja salir la evidencia hacia él; después **conecta** tu proyecto y pulsa **«Probar»** para confirmar que el secreto llega al proyecto de allá. Ahí mismo, **«Asignar/Estado»** asigna un ticket o cambia su estado. Luego, desde el detalle de cualquier ejecución, **«Enviar a Jira/Azure DevOps»** pide la integración, el ticket (Jira, p. ej. `PROJ-123`) o el work item (Azure DevOps, un número) y el formato, y adjunta el archivo con tus propias credenciales.

En el detalle de un Caso API o Caso UI suelto (no en un Flujo ni una Suite, que son listas de sub-ejecuciones — cada una con su propio detalle y su propio botón), **«Pedir veredicto al modelo»** (necesita el asistente de IA configurado, ver [6.6](#s-6-6)) le pide al modelo que argumente si esa corrida **cumple su objetivo y por qué** — no el resultado mecánico de sus aserciones, sino si tiene sentido. Lo evalúa contra la Funcionalidad ligada a la suite de la que ese caso es un paso, si la hay; si no, lo infiere del nombre del caso, de la petición o los pasos, y de si las aserciones ya definidas pasaron. El veredicto (✅/❌ + el razonamiento) queda arriba de todo en las cuatro descargas si lo pediste antes de bajar el archivo — mismo mecanismo que ya usa el Chat para argumentar si una conversación completa cumple su criterio (ver [10.5](#s-10-5)).

## 13.4 Retención y limpieza

En **Retención de evidencias** indica **Conservar (días)** (30 por defecto) y **Conservar como máximo** (1000) y pulsa **Purgar ahora**: antes de confirmar dice cuánto se elimina. Se eliminan, del proyecto activo (o de todos, si no hay uno), las corridas **más antiguas** que esos días y las que pasen del máximo, **con sus archivos** (capturas, trazas, videos). Las que un defecto abierto necesita se conservan. Las ejecuciones guardan el cuerpo enviado y la respuesta (hasta 50 000 caracteres): trátalas como información restringida y úsalas con datos de preproducción.

## 13.5 Resumen ejecutivo y reporte de estatus

Pensado para quien **no** quiere leer ejecuciones una por una —product owner, líder, dirección—: responde en una pantalla *¿cómo estamos?, ¿mejora o empeora?, ¿qué falla y desde cuándo?*. Está en **Resumen** (menú lateral).

![Resumen ejecutivo del proyecto](img/56-resumen-ejecutivo.png)

**Semáforo.** El banner superior da el estado general con las razones concretas:

| Color | Cuándo |
|---|---|
| **VERDE** | La tasa de éxito del periodo es de **95 %** o más, ningún flujo falla en su última ejecución, no hay casos fallando ni cambios pendientes en las interfaces observadas. |
| **ÁMBAR** | Hay casos fallando, la tasa está entre 80 % y 95 %, hay cambios sin aviso en interfaces observadas, o hay programaciones vencidas sin ejecutarse. |
| **ROJO** | Algún **flujo** (suite) falla en su última ejecución, o la tasa de éxito baja de **80 %**. |
| **SIN DATOS** | Todavía no hay ejecuciones: no se inventa un color. |

Las ejecuciones **canceladas u omitidas** no cuentan: no dicen nada sobre la salud.

**Periodo.** Elige **7, 14, 30 o 90 días**. Todo se compara con el periodo anterior de la misma duración (por ejemplo, los 14 días previos), y verás flechas ▲/▼ con los puntos de diferencia.

**Qué muestra**

- **Indicadores:** tasa de éxito (con su cambio), flujos sanos (*2 de 3*), casos fallando, casos que nunca se han ejecutado, ejecuciones y respuesta media.
- **Ejecuciones por día:** barras verdes (pasaron) y rojas (fallaron). Pasa el ratón por una barra para ver el detalle del día.
- **Flujos:** estado de la última ejecución de cada suite, sus últimas 12 ejecuciones como cuadritos de color, el porcentaje de éxito y el cambio frente al periodo anterior.
- **Qué está fallando y desde cuándo:** cada caso cuya última ejecución no pasó, con la fecha de la **primera** falla de la racha, cuántas ejecuciones seguidas lleva fallando, el motivo y el responsable si el autor lo indicó en `code_hints`. **Detalle** abre la ejecución.
- **Casos inestables:** pasan y fallan alternadamente (al menos dos cambios de estado) sin que nadie toque la prueba. Conviene revisarlos antes de confiar en ellos.
- **Más lentos:** los 5 casos con mayor tiempo medio de respuesta.
- **Interfaces observadas y programaciones:** componentes con cambios sin aviso (con su empresa y responsable, si se registraron en el tap) y estado del scheduler.

**Reporte de estatus.** Pulsa **Reporte de estatus** y elige el formato:

| Formato | Para qué |
|---|---|
| **Página web (.html)** | Un solo archivo autosuficiente (gráfico incluido): se abre en cualquier navegador y se adjunta a un correo. |
| **PDF** | Para presentar o archivar (usa el Chromium que ya instaló la herramienta). |
| **Markdown (.md)** | Para pegarlo en un wiki, Azure DevOps o un PR. |
| **Datos (.json)** | Formato `ltw.status/1`, para otras herramientas. |

![El reporte de estatus exportado](img/57-reporte-estatus.png)

Escribe antes, en **Comentarios para el reporte**, el contexto que los números no dicen (riesgos, decisiones): se incluye en el archivo. **Copiar resumen** deja en el portapapeles un texto corto —estado, razones y los principales fallos— listo para un correo o un chat.

**Desde la línea de comandos** (por ejemplo, programado cada mañana):

```
python run.py --status-report reporte.html --project "Mi proyecto" --days 14 --notes "Texto opcional"
```

La extensión elige el formato (`.html`, `.pdf`, `.md`, `.json`). Código de salida: `0` verde o sin datos, `1` ámbar o rojo, `2` error de uso.

> **Qué no hace.** El resumen refleja lo que **se ejecutó**: si nadie ejecuta las pruebas (o el scheduler está detenido), el semáforo no sabe lo que pasa. Cuanto más regulares sean las ejecuciones programadas, más fiable es la tendencia.

## 13.6 Capturas y video del propio Chat o Espacio de trabajo

Chat y Espacio de trabajo no tienen un navegador de prueba propio del lado del servidor para grabar (son la UI misma de LTW, no un sitio que estés probando) — así que la captura se hace del lado del **navegador**, con el mismo panel que ves en pantalla. Dos íconos, siempre disponibles: en Chat, dentro de «Acciones de la conversación» (el **+**, arriba y abajo); en Espacio de trabajo, junto a «Conectividad».

- 📷 **Capturar pantalla**: una foto del panel (la conversación o la petición/respuesta), guardada al toque como una corrida suelta — queda en el Historial, con su propio detalle (imagen, descargar, y «Guardar en mi carpeta» si configuraste una — ver [13.3](#s-13-3)), sin pedirle un veredicto al modelo (no es un Caso API/UI).
- 🎥 **Capturar video**: arranca una sucesión de capturas (una por segundo) que se van grabando como un **.webm** — tocá el mismo ícono de nuevo para detener y guardarlo, con el mismo tratamiento que la captura suelta (reproductor, descargar, guardar en tu carpeta). **Limitación real, no oculta: no es un video fluido** — es una sucesión de fotos, no una grabación continua de pantalla (no se pide permiso de «compartir pantalla» al navegador: nunca hace falta, porque nunca se graba la pantalla real, solo ese panel).

Las dos acciones también se pueden pedir por texto, desde **«Hablale al Asistente»** (ver [10.5](#s-10-5)): un mensaje con «captura»/«screenshot» dispara la foto; uno con «video»/«grabar»/«grabación» arranca o detiene la grabación — la MISMA acción que el ícono, no una ruta aparte.

---

# 14. Importar / Exportar

![Importar y exportar](img/55-importar-exportar.png)

Los **paquetes ZIP** sirven para pasar trabajo entre personas o equipos (por ejemplo, del desarrollador al tester) o para respaldarlo.

## 14.1 Exportar

Elige **Qué exportar**:

| Opción | Contenido |
|---|---|
| **Todo el workspace** | Todos los proyectos y sus recursos, y las plantillas de la biblioteca global. |
| **Solo el proyecto activo** | El proyecto y todo lo suyo: plantillas propias, componentes, ambientes, consecutivos, conjuntos de datos, historias, casos, flujos, suites, programaciones, integraciones y colecciones compartidas. |
| **Flujos y casos seleccionados** | Los elegidos **con todo lo que necesitan**: casos, ambientes (también los de cada paso), componentes, conjuntos de datos, consecutivos y el caso de prueba que implementan. |

Con **Incluir el historial** viajan también las ejecuciones, **sin** lo que se envió ni lo que se recibió.

Pulsa **Exportar (.zip)** y se descarga.

**Qué NO viaja (a propósito):** los **secretos**; las variables cuyo nombre sea sensible (`token`, `password`, `secret`, `key`, `authorization`, `cookie`) y los headers de **autorización o cookies** con un valor fijo (los que usan `{{secret:NOMBRE}}` sí viajan); los cuerpos y evidencias de las ejecuciones; los defectos; lo aprendido por el Observador y las exploraciones; los usuarios y la configuración. Las **programaciones viajan desactivadas**.

## 14.2 Importar

1. Elige la **Estrategia**:

| Estrategia | Efecto |
|---|---|
| **Fusionar (deja como está lo que ya existe)** | Agrega lo nuevo y no toca lo existente. |
| **Reemplazar lo que ya existe** | Además, deja lo existente como en el paquete (una versión nueva). Conserva tus credenciales y si tus programaciones están activas. |
| **Importar como copia nueva** | Crea todo con **identificadores nuevos**, en un proyecto aparte; las relaciones entre elementos se conservan. |

2. **Elige o arrastra** un `.zip` (hasta 50 MB).
3. Aparece **lo que haría**: cuántos elementos de cada tipo son nuevos, se reemplazan o quedan sin cambios, y las **advertencias** (una prueba que llega sin su credencial, un código que ya tiene otro, un gestor que llega sin autorizar…). **Aún no se ha escrito nada**; puedes cambiar la estrategia y comparar.
4. Pulsa **Confirmar importación**. Es **todo o nada**: si algo falla, no queda ningún cambio parcial.

Un elemento es el mismo si tiene el mismo identificador; los módulos, funcionalidades, consecutivos y conjuntos de datos de un proyecto, también si se llaman igual.

**Seguridad del paquete.** Antes de importar se valida todo: se rechazan rutas peligrosas (`..`, rutas absolutas), enlaces simbólicos, entradas duplicadas o que no son de un paquete, entradas de más de 10 MB, paquetes de más de 50 000 entradas o 200 MB descomprimidos, y registros con formato inválido. Un paquete nunca autoriza un servicio externo.

## 14.3 Diagnóstico

**Descargar diagnóstico** genera un ZIP con versiones, conteos, ambientes (sin secretos) y los registros recientes **ya sin secretos**, para reportar un problema.

## 14.4 Reiniciar el workspace

**Reiniciar workspace** borra **todo**: proyectos, historial, usuarios, modelos de IA, la memoria del asistente y la configuración. Pide escribir `REINICIAR`, no se puede deshacer y al terminar se crea la primera cuenta de nuevo. Puedes conservar los archivos de evidencia; los secretos del Administrador de credenciales no se tocan.

---

# 15. Trabajo en equipo y base de datos compartida

LTW es **local**; para trabajar con otras personas hay dos mecanismos que pueden combinarse.

## 15.1 Paquetes (traspaso)

El desarrollador exporta un **paquete** (suites o casos con sus dependencias) y el tester lo **importa** (con vista previa). Es el modo más simple y no requiere infraestructura compartida. Recuerda que los **secretos no viajan**: cada persona crea los suyos con el mismo nombre en **Ambientes → Secretos**.

## 15.2 Base de datos compartida

Lo único que se comparte es la **base de datos** SQLite. Para usarla, apunta `TEST_WORKSPACE_HOME` de cada persona a la **misma carpeta compartida** antes de arrancar:

```bat
set TEST_WORKSPACE_HOME=\\servidor\compartido\ltw
scripts\run.bat
```

Qué hace LTW para que sea seguro con pocas personas a la vez:

- Si la carpeta está en un **recurso de red**, evita el modo WAL de SQLite (inseguro en red) y usa el modo clásico.
- Cada operación **espera** a que otra persona termine de escribir en lugar de fallar con «base bloqueada».
- **Detección de conflictos:** si dos personas editan el **mismo caso, caso UI o suite**, la segunda al guardar recibe un aviso y **no sobrescribe** el trabajo de la primera.
- El historial del Espacio de trabajo guarda el **autor** (usuario de Windows); el interruptor «solo mías» filtra.

**Qué no se comparte:** los **secretos** (están en el Administrador de credenciales de cada equipo) y las posiciones de los paneles.

> **Límites.** Está pensado para **pocas personas simultáneas**, no para uso intensivo concurrente. Algunos NAS no respetan bien los bloqueos de archivos; si ves comportamientos extraños, trabajad por paquetes. El token de la API local para agentes también vive en la base: con una base compartida, quien tenga acceso a ella lo ve (puedes regenerarlo). Haz **copias de seguridad** copiando la carpeta `data\` con la aplicación cerrada.

## 15.3 Cuentas: quién creó y quién ejecutó cada cosa

Con una base compartida, **cada persona entra con su propia cuenta** (ver «Primer inicio de sesión» en el [capítulo 2](#2-instalación-y-puesta-en-marcha)) — correo/contraseña o su propio usuario de Windows. A partir de ahí, un Caso, un Flujo o una Suite recuerda quién lo **creó** (se muestra en el editor y, para Flujos/Suites, en la propia tarjeta de la lista), y cada corrida recuerda quién la **ejecutó** (columna «Ejecutado por» en el [Historial](#13-historial-de-ejecuciones-y-evidencias) y en el detalle de cualquier corrida). Una corrida disparada por una **Programación** automática aparece como «Programación automática»; una disparada por el CLI o la API de agente, como «Agente (CLI / API)» — ninguna de las dos tiene una sesión de navegador detrás. Las cuentas se guardan **en la base, pero no viajan** en un paquete exportado (ver «Paquetes (traspaso)», más arriba): cada base comparte su propia lista de cuentas, no se mezclan entre exportar e importar.

## 15.4 Azure SQL (alternativa a la base de datos compartida en red)

En vez de apuntar `TEST_WORKSPACE_HOME` a una carpeta de red (15.2), la base de datos puede vivir directamente en **Azure SQL** — una base real en la nube, sin depender de que todas las personas tengan acceso al mismo recurso de red. Mismo esquema de datos, mismas funciones de `core.py`; solo cambia dónde vive el archivo.

Para activarlo, definí estas variables de entorno antes de arrancar (nunca escribas la contraseña en un archivo que se comparta o se suba a control de versiones):

```bat
set LTW_BACKEND=azure_sql
set LTW_AZURE_SQL_SERVER=tu-servidor.database.windows.net
set LTW_AZURE_SQL_DATABASE=tu_base
set LTW_AZURE_SQL_USER=tu_usuario
set LTW_AZURE_SQL_PASSWORD=tu_contraseña
scripts\run.bat
```

`python run.py --check-storage` confirma qué backend está activo y, si es Azure SQL, prueba la conexión sin tocar ninguna tabla — útil antes de arrancar la aplicación completa. Usa **autenticación SQL** (usuario/contraseña, no Microsoft Entra ID) y el driver `python-tds` (sin instalar el driver ODBC de Microsoft). El servidor de Azure SQL debe permitir la conexión desde tu IP (**firewall** del servidor, en el Portal de Azure).

En vez de variables de entorno, **Configuraciones → Base de datos** deja establecer la conexión desde la pantalla: completá servidor/base/usuario/contraseña y elegí uno de dos botones — **«Establecer (sin activar)»** guarda esos datos (la contraseña va al Administrador de credenciales del sistema) y los deja listos para activarse más adelante sin volver a escribirlos («dual»: quedan guardados aunque SQLite siga siendo el backend en uso); **«Establecer y activar»** además marca Azure SQL como el backend activo. Los dos primero **prueban la conexión** (si falla, no guardan nada) y después piden **escribir «CONFIRMAR»** antes de aplicar el cambio — el mismo candado que ya usa «Reiniciar workspace». Ningún cambio de backend se aplica en caliente: hay que **cerrar la ventana y volver a ejecutar `scripts\run.bat` (o `python run.py`)** para que la aplicación arranque contra el backend recién guardado. Para volver a SQLite con Azure SQL activo, el botón **«Volver a SQLite»** (misma pantalla) pide la misma confirmación y conserva los datos de conexión de Azure SQL por si se vuelve a activar después. Si `LTW_BACKEND` (variable de entorno) está puesta, manda por encima de lo guardado en la pantalla — útil para contenedores o CI — y la pantalla lo avisa en vez de ofrecer «Volver a SQLite».

**Límites:** pensado igual que la base compartida en red, para pocas personas a la vez, no para uso intensivo concurrente; `--reset-workspace` no está disponible con este backend (hay que vaciar las tablas a mano en el servidor); los secretos siguen sin viajar (están en el Administrador de credenciales de cada equipo, nunca en Azure SQL).

> **Si falla con «Deny Public Network Access is set to Yes».** El servidor tiene desactivado el acceso público — no importa qué regla de firewall agregues, va a rechazar cualquier conexión desde internet. Se corrige en el Portal de Azure: el servidor SQL → **Networking** → **Public network access** → **Selected networks** (o **All networks**, según tu política) → agregar tu IP a las reglas de firewall. No es algo que LTW pueda rodear: es una decisión de red del servidor.

## 15.5 Compartir la configuración con el equipo (modelos de IA + base de datos)

La conexión a Azure SQL y los modelos de IA registrados (cada uno con su clave de API) viven **fuera de git**, en el llavero del sistema y en un archivo local — pero todo el equipo necesita la misma configuración. **Configuraciones → Modelos de IA** y **Configuraciones → Base de datos** muestran, ambas, la misma tarjeta **«Exportar / importar configuración del equipo»**:

- **Exportar**: elegí qué incluir (modelos de IA, base de datos, o ambas), escribí una **frase de cifrado** (8 caracteres o más) y descargá el archivo (`ltw-config-equipo.json`) — queda cifrado con esa frase (PBKDF2 + Fernet); ni la contraseña de Azure SQL ni las claves de API quedan en texto plano dentro del archivo. Compartí la frase por un **canal distinto** del archivo (nunca en el mismo correo o chat).
- **Importar**: subí el archivo recibido y escribí la misma frase. Si traía una conexión de base de datos, queda guardada (igual que «Establecer», sin activar); si traía modelos, cada uno se registra con su clave — un modelo cuyo nombre choque con uno distinto ya registrado en esa máquina se **omite** (se avisa cuál y por qué) sin interrumpir el resto de la importación. Los modelos de la nube llegan **sin autorizar**: actívales «Permitir enviar datos fuera de esta máquina» si los vas a usar. **Importar nunca activa nada solo**: activar un modelo o el backend de base de datos sigue siendo un paso aparte, confirmado, en su propia pantalla.

## 15.6 Sincronizar SQLite y Azure SQL a demanda

Con los dos backends configurados («dual»: ver 15.4), **Configuraciones → Base de datos** muestra una tarjeta **«Sincronizar bases de datos»** para copiar datos de uno al otro — sin cambiar cuál backend está **activo** (eso lo decide «Establecer/Activar», más arriba) y sin tocar la base que no es el destino. Útil cuando alguien trabajó un rato con un backend y después quiere juntar lo nuevo con el otro, o migrar de uno a otro sin perder nada.

- **Sentido**: SQLite → Azure SQL, o Azure SQL → SQLite.
- **Estrategia**: **Fusionar** agrega al destino lo que le falta y **nunca sobrescribe** lo que ya tiene (gana el destino); **Reemplazar** sobrescribe en el destino cualquier registro que también exista en el origen (gana el origen) — pide escribir **CONFIRMAR**, porque puede pisar datos reales.
- **Incluir historial**: sin marcar, solo se sincronizan proyectos, componentes, ambientes, casos, flujos, suites, programaciones, conjuntos de datos e integraciones (lo mismo que ya exporta/importa un paquete); marcado, también el historial de ejecuciones.
- **Vista previa** muestra, por tabla, cuántos registros hay en el origen, cuántos son nuevos para el destino y cuántos ya coinciden — sin escribir nada. **Sincronizar** hace el mismo recorrido pero escribiendo.

> **Qué no hace:** no es una replicación continua ni resuelve conflictos campo por campo — es una copia explícita, a demanda, en el sentido y con la estrategia que elijas cada vez. Las cuentas de usuario no se sincronizan (igual que con los paquetes): cada base tiene su propia lista.

## 15.7 Carpeta de evidencia propia

**Configuraciones → Base de datos** también tiene una tarjeta **«Carpeta de evidencia»**: una ruta local, configurada una sola vez, que es donde termina «Guardar en mi carpeta» (ver [13.3](#s-13-3)) desde el detalle de cualquier corrida o desde «Evidencia de la conversación» del Chat. **Guardar** valida que la ruta exista y se pueda escribir antes de aceptarla; si no, avisa claro qué está mal. Guardar en esa carpeta es siempre **a demanda** — ningún botón escribe ahí solo, ni siquiera al terminar una corrida o una conversación larga — y nunca pisa un archivo existente (le suma un sufijo numérico si hace falta).
