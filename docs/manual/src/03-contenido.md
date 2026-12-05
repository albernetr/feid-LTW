---

# 7. Proyectos, componentes, ambientes y especificación

Aquí se prepara el terreno de las pruebas: qué producto se prueba, con qué piezas, dónde corre y qué debe cumplir. Se configura una vez y se reutiliza.

## 7.1 Proyectos

![Pantalla de Proyectos](img/02-proyectos.png)

Un **proyecto** agrupa todo lo de un mismo producto. Casi todas las pantallas muestran y crean cosas en el **Proyecto activo**, el del selector del encabezado. Cada persona elige el suyo.

La lista es una tabla (Nombre, Descripción, Recursos, Estado) con **Buscar por nombre**. Haz clic en una fila para abrir el proyecto; los iconos permiten **Seleccionar**, **Deshabilitar** o **Habilitar**, **Editar** y **Eliminar**.

**Crear un proyecto.** Pulsa **Nuevo proyecto**, escribe el **Nombre** (único, sin distinguir mayúsculas) y una **Descripción** opcional, y pulsa **Crear proyecto**. Queda seleccionado.

### La página de un proyecto

| Acción | Efecto |
|---|---|
| **Guardar cambios** | Actualiza nombre y descripción. |
| **Seleccionar** | Lo convierte en tu proyecto activo. |
| **Deshabilitar / Habilitar** | Deshabilitado no se puede seleccionar y, si alguien lo tenía activo, deja de estarlo. No detiene lo que ya corre, pero sus programaciones se omiten. |
| **Eliminar** | Un proyecto vacío se elimina tras confirmar. Si tiene contenido, el aviso dice cuánto y exige escribir su nombre exacto para **Borrar todo y eliminar**. Se borra también su historial y no se puede deshacer. |

Más abajo, **Contenido del proyecto** muestra cuántos módulos, componentes, ambientes, casos, funcionalidades, flujos y programaciones tiene, con los más recientes. **Ver todos** selecciona el proyecto y abre la pantalla de ese tipo.

### Identificadores

En **Identificadores** defines un prefijo para numerar **Historias de usuario**, **Criterios de aceptación**, **Casos de prueba** y **Defectos** (por ejemplo, `HU` da `HU-001`). Los defectos usan `DEF` si no eliges otro antes del primero. Admite de 1 a 10 letras, números o guiones, y se guarda en mayúsculas. Al guardarlo se numera también lo que ya existe, por orden de creación. Una vez generado el primer identificador, ese prefijo no cambia. El código de un registro tampoco cambia, aunque cambies su título.

> **Consejo.** Usa **un proyecto por producto o iniciativa**: los ambientes, casos y flujos no se comparten entre proyectos.

## 7.2 Componentes (backends, frontends, con o sin contrato)

![La página de un componente](img/30-modulos.png)

Un **componente** es una pieza desplegable de tu solución: un backend, un frontend o ambos a la vez. Registrarlo **nunca es obligatorio**: puedes crear Casos API o Casos UI sin él.

La lista muestra Nombre, Tipo, Módulo, Estado, Madurez (casos que pasan en su última corrida), Operaciones, Ambiente y Casos generados. Los iconos de cada fila abren el componente o lo eliminan.

**Registrar.** Pulsa **Registrar componente**, escribe el **Nombre** y marca lo que expone: **Expone backend (API)**, **Expone frontend (UI)** o ambos. Es opcional elegir ambientes existentes, escribir **un origen nuevo** (una URL, que registra el ambiente de una vez) y ligarlo a uno o más **Módulos** (7.4).

La página de un componente tiene cuatro pestañas:

| Pestaña | Qué tiene |
|---|---|
| **Resumen** | **Identidad** (nombre y qué expone), **Clasificación** (Módulos y Estado) y cuántos ambientes, casos y funcionalidades tiene; un clic te lleva a ellos. |
| **Ambientes** | Dónde corre y si responde. |
| **Catálogo** | Sus vistas, si expone frontend; sus operaciones, si expone backend. |
| **Casos y funcionalidades** | Los casos del componente y las **Funcionalidades** (7.5) que se afectan si se cae. |

El **Estado** puede ser Desarrollo, En pruebas (QA), Listo para producción o En producción.

**Mover a otro proyecto** (pestaña Resumen) lo pasa a otro proyecto y desliga sus ambientes y módulos. **Eliminar componente** lo borra. Ninguna de las dos se permite mientras algún caso lo use.

### Ambientes de un componente

Elige dónde corre en **Ligar ambientes (dev, QA, prod…)** y pulsa **Guardar ambientes**. Solo se ofrecen los que sirven lo que el componente expone. **Verificar** prueba la conexión de un ambiente paso a paso (DNS, TCP, TLS, HTTP); con más de uno, **Verificar conexión (todos)** los prueba a la vez. **Abrir ambiente** lleva a su página.

Si el contrato declara un servidor y todavía no hay ambiente ligado, verás **Servidor declarado** y **Crear ambiente con esta URL**.

### Importar el contrato OpenAPI/Swagger

Es opcional. Permite explorar el servicio automáticamente y **comparar lo observado con lo declarado** ([capítulo 11](#cap-11)).

En **Catálogo**, la tarjeta **Importar contrato** aparece mientras el componente no tiene contrato, aunque ya tenga endpoints agregados a mano. Puedes escribir una URL y pulsar **Importar desde URL**, o arrastrar un archivo `.json`, `.yaml` o `.yml`. Con **Usar la URL base de un ambiente ya registrado** solo escribes el resto de la ruta.

| Qué pegas | Qué hace LTW |
|---|---|
| El enlace **directo** al contrato (`…/openapi.json`, un `.yaml`) | Lo descarga. Sigue redirecciones. |
| La **página de Swagger UI o Redoc** del servicio | Busca en ella el contrato que usa. Si hay varios, prefiere los del mismo servidor. |
| Un enlace de **GitHub** de un archivo (`github.com/…/blob/…`) | Descarga el archivo original. |
| La dirección de un servicio | Prueba las rutas habituales (`/openapi.json`, `/swagger.json`, `/v3/api-docs`…). |

- Se aceptan **OpenAPI 3.x** y **Swagger 2.0**, hasta **10 MB**. Se prueban como máximo 14 direcciones.
- Si el contrato declara etiquetas, puedes importar solo algunas; deja la lista vacía para importar todo.
- No cambia el nombre, los módulos ni el estado del componente.
- El servidor que declara el contrato se registra como ambiente (o se reutiliza el que ya tenga esa URL) y queda ligado. Si no declara ninguno, se usa el servidor desde el que se descargó.
- Las referencias `$ref` locales se resuelven; las externas se rechazan. Los modelos recursivos se aceptan: se cortan donde se repiten.

> **Importar de nuevo.** El formulario solo se ofrece mientras no hay contrato: para reemplazarlo, elimina antes sus operaciones. Lo agregado a mano se conserva al importar, salvo lo que el contrato declara con el mismo método y ruta.

### El catálogo de operaciones

![Catálogo de un componente con sus operaciones](img/75-componente-catalogo.png)

Con operaciones, el catálogo tiene las pestañas **Automático** y **Manual**. Las dos muestran la tabla completa, que se puede **Filtrar por etiqueta**. La marca **contrato** o **a mano** dice de dónde viene cada operación.

| Acción | Efecto |
|---|---|
| **Probar** | Abre el [Banco de trabajo](#cap-6) en otra pestaña con el método, la ruta y un ambiente. |
| **Crear caso** | Abre un caso API nuevo con el método y la ruta. |
| Editar / Eliminar (iconos) | Cambia el método, la ruta o el resumen, o quita la operación. |
| **Seleccionar todas** y **Eliminar seleccionadas** | Actúan sobre todo lo que muestra el filtro. |

**Agregar un endpoint a mano** (pestaña Manual, o el catálogo vacío) pide Método, Ruta y un Resumen opcional. Así dejas constancia de que existe aunque no haya contrato. Mientras no hay contrato también está **Crear un caso API a mano**.

**Exploración automática** (pestaña Automático) lee el contrato, consigue identificadores reales de los listados y llama solo a las lecturas (GET). Elige el **Ambiente** y, si el servicio la exige, una **Cabecera** con su **Valor** (por ejemplo `Bearer {{secret:NOMBRE}}`), y pulsa **Explorar automáticamente**. Puedes **Cancelar** en cualquier momento. Al final verás un informe; nada se guarda hasta **Guardar como casos**, que crea o actualiza Casos API con la etiqueta `auto-explorado`.

### El catálogo de vistas

Un componente que expone frontend cataloga sus pantallas: escribe el **Nombre de la vista** y su **Ruta (opcional)** y pulsa **Agregar vista**. Con un ambiente frontend ligado, cada vista permite copiar su URL, abrirla en una pestaña y **Verificar**, que la carga en un navegador real y avisa si responde pero muestra «página no encontrada». **Crear caso UI** abre un caso UI nuevo con el nombre y la ruta puestos.

**Detectar vistas automáticamente** recorre los enlaces del sitio y propone las vistas que faltan: marca las que quieras y pulsa **Agregar seleccionadas**. Recorre hasta 15 páginas desde la URL base; **Ruta inicial** lo acota a una sección y **Escaneo completo** sube el límite a 200. **Detener** conserva lo encontrado.

## 7.3 Ambientes y secretos

![Ambientes y secretos](img/31-ambientes.png)

Un **ambiente** define *dónde* se ejecutan las pruebas.

### Crear o editar un ambiente

Pulsa **Nuevo ambiente**, completa los campos y pulsa **Guardar ambiente**. En la lista, haz clic en una fila para editarla; el icono de papelera la elimina, salvo que algún flujo o suite la use.

| Campo | Descripción |
|---|---|
| **Nombre** | Único en el proyecto. Por ejemplo `QA`. |
| **URL base (API)** | Obligatoria, con `http://` o `https://`. |
| **URL base de la interfaz** | Opcional. Solo si tu sitio está en otra dirección que la API; la usan los **casos UI**. |
| **Hosts adicionales de confianza** | Opcional. Otros dominios a los que un Caso UI puede navegar, separados por coma. |
| **Sirve backend (API)** / **Sirve frontend (UI)** | Las dos marcadas por defecto; deja al menos una. Sin «backend» no se ofrece en la exploración automática. |
| **Autenticación** | **Sin autenticación**, **Bearer token**, **API Key**, **Basic** u **OAuth 2.0**: los mismos tipos que la pestaña **Auth** de una petición del banco (ver [6.4](#s-6-4)). |
| **Secreto guardado en el sistema** | Uno de los secretos de la lista (ver abajo). |
| **…o variable de entorno** | Alternativa: el nombre de una variable del sistema, por ejemplo `QA_TOKEN`. |
| **Header o parámetro (solo API Key)** | Dónde viaja la clave. Por defecto el header `X-API-Key`; **En la query** la manda como parámetro con ese nombre. |
| **Variables** | Pares nombre/valor, disponibles como `{{nombre}}` en rutas, headers, body y pasos UI. |

Con **Bearer** se envía `Authorization: Bearer <valor del secreto>`; con **API Key**, el header (o parámetro) elegido con el valor. **Basic** y **OAuth 2.0** se configuran igual que en la pestaña **Auth** del banco. Si falta un secreto, el caso termina en **Error** y **no se envía**. Una petición o caso usa la del ambiente salvo que tenga la suya.

### Conexión: certificado de cliente (mTLS) y proxy

En **Conexión: certificado de cliente (mTLS) y proxy** dices cómo llegan las peticiones API de este ambiente a su servicio. Vale para el banco, las ejecuciones, los flujos y las suites; no para las pruebas UI con navegador.

| Campo | Contenido |
|---|---|
| **Secreto del certificado** | El nombre del secreto cuyo valor es la **ruta del archivo** en esta máquina (`.pem`, `.pfx` o `.p12`) o el **PEM** mismo. El almacén de credenciales de Windows no admite valores tan largos como un PEM: guarda ahí la ruta, o pon el PEM en una variable de entorno con ese nombre. |
| **Secreto de la clave** | Solo si la clave privada va aparte del certificado (ruta o PEM). |
| **Secreto con su contraseña** | Si la clave o el `.pfx` la tienen. |
| **URL del proxy** | `http://` o `https://`, con su puerto. Sin usuario ni contraseña en la URL. |
| **Usuario** y **Secreto con su contraseña** | Si el proxy pide autenticación. |

En la base y en las exportaciones solo quedan nombres. Si falta un secreto, la ejecución termina en **Error** sin enviar nada. El historial anota que se usó el certificado y por qué proxy salió (sin credenciales), y el `curl` del brief de un fallo lleva `--cert`/`--proxy` para completar.

### Obtención de token o clave (opcional)

Con **Bearer** o **API Key** puedes describir cómo se consigue el valor. Si lo dejas en blanco, no se usa.

| Mecanismo | Qué hace |
|---|---|
| **Petición HTTP** | Llama a un endpoint (método, URL, headers y body, con `{{variables}}` y `{{secret:NOMBRE}}`), toma el valor con una ruta JSONPath (`$.access_token` por defecto) y, si indicas la ruta a la duración en segundos, recuerda cuándo vence. |
| **Comando del sistema** | Ejecuta un comando en esta máquina y toma su salida. Las programaciones lo corren sin supervisión: usa solo comandos de confianza. |

El valor se guarda en el secreto que indiques o, si lo dejas vacío, en el del ambiente. **Obtener token ahora** (o **Obtener clave ahora**) lo pide de inmediato; guarda antes el ambiente.

Con **Además, actualizar… automáticamente** marcado (así viene), LTW lo renueva antes de ejecutar si falta o venció, y reintenta una vez si el servicio responde `401`.

### Sesión para Casos UI (SSO/MFA)

Un Caso UI solo navega dentro del host de la URL base. Si el inicio de sesión pasa por otro dominio (PingID, Okta, Azure AD…), agrégalo en **Hosts adicionales de confianza**. Una aprobación en el teléfono no se puede automatizar: inicia sesión a mano y deja la sesión lista de una de estas tres formas. Solo una está activa, pero cambiar de una a otra no borra sus datos.

- **Sesión guardada**: **Capturar sesión ahora** abre una ventana; inicia sesión en ella y ciérrala (tienes 15 minutos). Las cookies quedan en el almacén de credenciales de esta máquina, y cada Caso UI arranca con ellas en un navegador nuevo. **Borrar sesión** la quita.
- **Navegador en vivo**: **Abrir navegador para esta sesión** abre un Chromium con un perfil propio del ambiente (puerto 9222 por defecto). Inicia sesión y déjalo abierto: los Casos UI se conectan a él. Úsalo si el proveedor ata la sesión al navegador. **Cerrar navegador** lo apaga.
- **Extensión de Chrome (MCP)**: usa tu Chrome o Edge de siempre, para sitios que rechazan navegadores automatizados. Necesita **Node.js** y la extensión **Playwright Extension** en el navegador. **Abrir puente** lo levanta (puerto 8931 por defecto); aprueba la conexión desde la extensión si te lo pide. **Perfil de Chrome** elige uno si tienes varios con la extensión. No guarda traza ni video, y no puede bloquear una navegación a otro host: el caso falla en cuanto la página está fuera. **Cerrar puente** lo apaga; también se cierra con la aplicación.

La sesión vive en esta máquina: cada persona captura o abre la suya.

### Secretos (almacén seguro del sistema)

Los **secretos** se guardan en el almacén de credenciales del sistema (en Windows, el Administrador de credenciales), no en la base de datos ni en las exportaciones. Escribe el **Nombre** (letras, números, `.`, `_` o `-`, hasta 64) y el **Valor**, y pulsa **Guardar secreto**. La lista muestra solo los nombres; la ✕ elimina uno.

Se usan en la autenticación de un ambiente o en cualquier parte de una petición como `{{secret:NOMBRE}}`. Si no existe, se busca una variable de entorno con ese nombre. Los valores usados se eliminan del historial y de los informes.

## 7.4 Módulos (agrupar por dominio)

Un **Módulo** (`/module-groups`) agrupa componentes por dominio o propiedad: quién es dueño de qué. Solo pide **Nombre** y **Descripción**. Los componentes se ligan desde su propia página (Resumen → Clasificación) y pueden estar en varios módulos. La página del módulo los lista con su tipo y estado. No se puede eliminar mientras tenga componentes.

## 7.5 Funcionalidades (trazabilidad de negocio)

Una **Funcionalidad** (`/features`) es una capacidad de negocio que puede cruzar varios componentes, por ejemplo «Checkout». Tiene **Nombre** (único en el proyecto), **Descripción** y **Referencia externa** (su ID en Jira o Azure DevOps, por ejemplo). Su página muestra:

- **Flujos que la validan**: los flujos que la eligen en **Funcionalidad**, con su última corrida y un resumen («3/4 pasan»). Es la columna **Salud** de la lista.
- **Especificación**: los requisitos y casos de prueba que la nombran.

No se puede eliminar mientras la use un flujo, un requisito, un caso de prueba o una conversación.

## 7.6 Especificación: Historias de usuario y Casos de prueba

Antes de ejecutar nada puedes escribir qué debe cumplir el producto y cómo se va a probar:

- **Historias de usuario** (`/stories`): los requisitos, con sus criterios de aceptación. Las pantallas los llaman **Requisitos**, porque también admiten otros tipos.
- **Casos de prueba** (`/test-specs`): el plan de una prueba (precondición, pasos y resultado esperado), se automatice o no. No es un Caso API ni un Caso UI, pero puede ligarse a uno.

Las dos listas se filtran por texto (código o título) y por **Estado**. Los requisitos, además, por **Funcionalidad**; los casos de prueba, por **Requisito**. Haz clic en una fila para abrirla, o usa **Nuevo requisito** y **Nuevo caso de prueba**. Solo el título es obligatorio.

### El editor: documento al centro, campos a la derecha, con paneles ajustables

![El editor de una Historia de usuario](img/70-historia-editor.png)

El **centro** muestra la Historia o el Caso de prueba **redactado como se leería**: se actualiza cuando dejas de escribir, antes de guardar. A la **derecha** están los **campos**, en un riel de paneles:

- Uno por cada sección del esquema de captura (General, Resumen, Criterios de aceptación, Negocio…).
- Los de la pantalla: **Casos de prueba** en una Historia; **Criterios** y **Automatización** en un Caso de prueba; y **Ficha**, **Versiones** (después de guardar) y **Exportar** en los dos.

Al final del riel están **Guardar** (o **Crear**), **Archivar** y **Eliminar**. Una Historia de la que dependen otras, o con casos de prueba ligados, no se puede eliminar. Arriba están **Mover a** y **Aprobar**, que cambian el estado de un registro ya guardado, y el botón que abre el visor (7.7).

Cómo acomodarlo:

- El separador reparte el ancho. Un clic en el ícono ya activo del riel cierra o abre los campos.
- Arrastra un panel al centro, o usa su botón **«**, para verlo junto al documento: hasta 3 a la vez, en pestañas o lado a lado. En su lugar queda **Traerlo aquí**.
- El **Asistente de IA** puede estar abajo, a la derecha o en el centro. Puedes moverlo mientras responde.
- El botón de la esquina alterna entre ajustar a la ventana y ver la página completa. El de **tT** cambia el tamaño, el tipo de letra y el espaciado del documento.

Se recuerda para ti el reparto, la vista, el lugar del asistente y la letra; los paneles llevados al centro, no.

### El esquema de captura cambia el formulario

Al crear una Historia o un Caso de prueba eliges arriba su **Esquema de captura**, si hay más de uno, y los paneles del riel cambian con él. Después de guardar, cada registro conserva el esquema, y la versión del esquema, con los que se capturó.

| Esquema incluido | Paneles y campos que trae |
|---|---|
| **Historia de usuario** (por defecto) | **General** (Título, Funcionalidad, Prioridad, Estado, Depende de), **Resumen** (Como, Quiero, Para), **Criterios de aceptación**, **Negocio** (Reglas de negocio, Supuestos, Riesgos, Fuera de alcance) y **Casos de prueba**. |
| **Requisito (formato libre)** | Igual, pero con **Contenido** (un único texto) en lugar de Resumen. Sirve cuando la Historia ya viene redactada en otra herramienta. |
| **Criterios de aceptación (Gherkin)** | **General**, **Criterios** (cada criterio nuevo empieza en Dado / Cuando / Entonces) y **Negocio**. |
| **Caso de prueba (ISTQB)** | **General** (Título, Historia de usuario, Funcionalidad, Prioridad, Tipo, Caso API/UI automatizado) y **Contenido** (Precondición, Pasos de ejecución). |

Para otros campos (por ejemplo **Definición de Listo**, **Definición de Hecho**, **Story points** o **Asignado a**), crea un esquema propio en el Diseñador (7.8).

### Lo que captura una Historia

- **Criterios de aceptación**: **Agregar criterio** y elige **Texto** o **Gherkin** (Dado, Cuando, Entonces, con un **Resumen** opcional que acompaña al criterio en los documentos). Incluye al menos un escenario negativo o de borde.
- **Depende de**: otras Historias del mismo proyecto.
- **Tipo de requisito** (panel Ficha): Negocio, Funcional, No funcional, Técnico, Regulatorio o Restricción.
- **Casos de prueba**: los ligados, con el resultado de su última corrida (o su estado, si no han corrido) y cuántos de los automatizados pasan. **Nuevo caso de prueba desde este requisito** crea uno ya ligado.

### Lo que captura un Caso de prueba

![El editor de un Caso de prueba](img/71-caso-prueba-editor.png)

- **Historia de usuario**: la que verifica. En el panel **Criterios** marcas cuáles; **Ver más** muestra el criterio completo y si ya se cumple: lo que lo verifica corrió y todo pasó. Si el esquema del Caso pide campos de su Historia (7.8), el documento empieza por ellos.
- **Tipo**: Funcional, Regresión, Smoke o Exploratorio.
- **Pasos**: **Agregar paso** crea una acción con su resultado esperado. Los iconos lo suben, lo configuran o lo eliminan.
- **Caso API/UI automatizado**: un caso ya existente que lo ejecuta. El panel **Automatización** dice si está automatizado, cómo fue su última corrida y si el caso cambió después.

El icono de engranaje de un paso abre **Configurar paso**: **Datos de entrada**, **Mapeo** (campo de negocio → ubicación técnica) y cómo se ejecuta.

| Tipo | Qué completas |
|---|---|
| **Manual** | Nada más. |
| **API** | Método, ruta, headers, query, variables, body y aserciones. |
| **UI (navegador)** | La acción y el elemento sobre el que actúa. |

Con un ambiente elegido, **Ejecutar este paso** lo prueba sin dejarlo en el historial. **Aceptar** conserva el cambio. Un paso API que pasó muestra **API ✓**, hasta que cambies su petición. Al guardar, los pasos API probados se convierten en un **flujo** de Casos API, que se pone al día con cada guardado; el proyecto debe numerar sus Casos de prueba (7.1). Si eliminas el Caso de prueba, el flujo queda suelto.

### Asistente de IA (generar, refinar, encadenar)

El editor de una Historia y el de un Caso de prueba tienen su **Asistente de IA**, que trabaja sobre lo que tienes abierto. Necesita un modelo configurado ([capítulo 17](#cap-17)). Lo que propone queda en los campos y en el documento para que lo revises: nada se guarda solo.

- **Generar una Historia**: describe lo que quieres («Genera una historia para que el cliente pueda…»).
- **Generar Casos de prueba**: en una Historia guardada, pide «Genera los casos de prueba»; ajusta y marca los que quieres, y **Crear seleccionados** los crea ya ligados. En un Caso de prueba, los propone a partir de su Historia (o de tu descripción) y **Usar este** carga uno en los campos.
- **Refinar**: «Enriquece los criterios», «Mejora los pasos»…
- **Validar la coherencia** de un Caso de prueba con los criterios que marcaste.
- Cualquier otro mensaje lo contesta en texto libre.

Su menú (⋮) permite **Recordar esta conversación**, **Compactar** (deja los últimos 20 turnos) o **Borrar**.

### Importar desde texto, archivo, imagen o URL

**Importar** (`/stories`) redacta con el modelo de IA un requisito y sus casos de prueba a partir de una fuente:

- Texto pegado, o un archivo `.md`, `.txt`, `.csv` o `.json`.
- Una **imagen** (captura, diagrama, historia escrita a mano); el modelo debe admitir imágenes.
- Una **URL**: **Traer texto** descarga la página (hasta 2 MB) y deja el texto legible.

El archivo y la URL reemplazan lo que haya en el cuadro de texto; la imagen se suma. **Generar propuesta** muestra una vista previa y nada se guarda hasta **Confirmar importación**.

### API para agentes: `ltw.spec_bundle/1`

Un agente externo puede leer o alimentar la Especificación sin usar las pantallas:

| Llamada | Qué hace |
|---|---|
| `GET /agent/v1/specs/schema` | El esquema del formato. |
| `POST /agent/v1/specs/import[?project=NOMBRE]` | Crea o actualiza Historias, criterios y Casos de prueba. |
| `GET /agent/v1/specs/export?project=NOMBRE` | Devuelve lo que ya existe. |

- Reconoce cada registro por su `code` si el proyecto tiene identificadores (7.1); si no, por su título. El `code` lo asigna LTW.
- Lo que el envío no trae no cambia. Si trae `criteria` o `steps`, esa es la lista completa.
- Todo o nada: con un error no entra nada y la respuesta dice dónde está. Un agente no cambia lo que aprobó una persona.
- El `status` de un criterio solo se lee: `met` si lo que lo verifica corrió y todo pasó.

Importar y exportar piden el mismo token que el resto de la API local ([capítulo 17](#cap-17)). El formato completo, con un ejemplo, está en `AGENTS.md`.

## 7.7 Reportes y visor

Los reportes salen en **HTML**, **PDF**, **Word** o **Markdown**. Una **Plantilla de salida** decide qué secciones llevan, siempre con los datos reales. Vienen tres: **Reporte ejecutivo**, **Especificación detallada** y **Matriz de trazabilidad**; puedes crear otras en el Diseñador (7.8).

### De un solo registro

En el panel **Exportar** de una Historia o un Caso de prueba guardado eliges la **Plantilla de salida** y pulsas el formato. **Vista previa** abre el documento en otra pestaña sin descargarlo y **Abrir en el visor** lo muestra en pantalla.

### La sección Reportes: uno, varios o todos en un solo documento

![Un reporte con varios elementos](img/72-reporte-historias.png)

| Pantalla | Qué reúne |
|---|---|
| **Reporte: Historias de usuario** | Las del proyecto. |
| **Reporte: Casos de prueba** | Los del proyecto. |
| **Reporte: Casos ejecutables** | Casos API y UI. |
| **Reporte: Suites** | Las suites y cómo les ha ido. |
| **Reporte: Evidencias** | Las 200 ejecuciones más recientes de casos, flujos y suites. |
| **Reporte: Matriz de trazabilidad** | Todo el proyecto, sin elegir. También con **Exportar matriz** en Historias. |

1. Marca los elementos. **Filtrar** acota la lista y **Seleccionar todos** marca lo que el filtro muestra.
2. Elige **Plantilla de salida / Diseño visual** (o deja **Por defecto**) y el **Formato**. Con un diseño visual y varios elementos, decide si el encabezado y el pie van por cada elemento o una sola vez.
3. **Vista previa** lo abre en una pestaña; **Generar** lo descarga en un solo documento.

### Visor

El visor muestra en pantalla el documento de una Historia o un Caso de prueba. Las secciones que la plantilla marca como **Pestaña en el visor** aparecen aparte, en pestañas o lado a lado. Un **(diseño visual)** se muestra entero, dibujado con los datos del registro. Arriba cambias la **Plantilla de salida**, la vista, el ajuste a la ventana y la letra.

## 7.8 El Diseñador de plantillas

**Diseñador de plantillas** (`/report-designer`) reúne dos cosas distintas: los **Esquemas de captura** (qué campos tiene el formulario) y los **Documentos** (cómo sale un reporte). Cada fila dice si es **Del sistema**, **Global** o **Propia** del proyecto. Puedes:

- **Nuevo diseño**: crear uno.
- **Clonar a este proyecto**: las que no son propias se abren solo para consulta; clónalas para adaptarlas.
- **Usar por defecto en este proyecto** (estrella): el esquema con que se crean las Historias o los Casos de prueba.
- **Archivar** un esquema o **Eliminar** un documento propio. Lo que ya usa un esquema archivado lo conserva.

En **Configuración** defines **Nombre**, **Descripción**, **Tipo** (no cambia después de crearlo) y **Aplica a**:

| Tipo | Aplica a | Se arma en |
|---|---|---|
| **Entrada (esquema de captura)** | Historia de usuario, Caso de prueba o Defecto | **Secciones y campos**, **Historias relacionadas** |
| **Salida (documento)** | Historia de usuario, Caso de prueba, Reporte, Suite, Caso ejecutable, Evidencia o Matriz de trazabilidad | **Elementos**, **Propiedades** y el Lienzo |

### Entrada: secciones y campos

![Un esquema de captura en el Diseñador](img/74-disenador-entrada.png)

- **Agregar sección** crea un panel del formulario, con su nombre e ícono. **Agregar campo** y **Agregar grupo** lo llenan, con los niveles que necesites. Las flechas ↑/↓ reordenan.
- En **Campo** eliges uno de los que ya existen para ese tipo de documento, o **Campo nuevo (definido por esta plantilla)** con su **Tipo**: Texto corto, Texto largo, Lista, Check, Tabla, Imagen, Adjunto o Radio (opción única). Un archivo puede pesar hasta 30 MB.
- **Ancho** Completo o Mitad: dos campos seguidos a Mitad quedan en la misma fila.
- **Vista de lista** o **Vista de lienzo**: en el lienzo arrastras los campos y eliges anchos de 12, 6, 4 o 3 columnas.
- **Historias relacionadas** (solo Caso de prueba): por cada esquema de Historia, qué campos suyos muestra el documento del Caso.
- El ícono de ojo abre la **Vista previa (campos)** con datos de ejemplo, para Historia de usuario y Caso de prueba.

Al cambiar un esquema que ya tiene registros puede crearse una versión nueva: los existentes conservan la anterior.

### Salida: el documento

![Un diseño de salida en el Diseñador](img/73-disenador-salida.png)

El **Lienzo** tiene el Cuerpo y, si los activas con **Incluye Encabezado** e **Incluye Pie de página**, esas dos regiones. Arrastra desde **Elementos**, haz clic en uno y ajústalo en **Propiedades**. El **Documento** muestra cómo queda; un botón de la esquina los pone lado a lado o en pestañas.

| Elemento | Qué es |
|---|---|
| **Contenedor (fila / columna)** | Agrupa otros, con separación, fondo y borde. |
| **Línea, Texto, Imagen, Lista, Checklist** | Contenido fijo. Un texto puede ser título (nivel 1 a 4). |
| **Campo** | Un dato del registro: los fijos de «Aplica a», los propios de una plantilla de entrada asociada, o uno manual. |
| **Tabla** | Contenido literal, un campo tipo Tabla o un listado de los registros del proyecto. |
| **Repetir filas** | Repite su contenido por cada fila de un campo tipo Tabla. Un Campo dentro puede tomar una **Columna de la fila**. |
| **Casos de prueba de la HU** | Repite su contenido por cada Caso de prueba de la Historia. Un Campo dentro puede mostrar sus datos o su última corrida. |

- **Plantillas de entrada asociadas** agrega los campos propios de esas plantillas a los que puedes elegir.
- **Vista previa con dato real** elige la Historia o el Caso de prueba con que se dibuja. Sin él se usa el **Valor de ejemplo** de cada elemento.
- En un documento que no es de Historia ni de Caso de prueba, un contenedor puede llevar **Título de la sección** y ser **Pestaña en el visor**.
- El panel **Exportar** descarga el diseño en HTML, PDF o Word. El encabezado y el pie se repiten en cada página del PDF y de Word.

Un documento de Historia de usuario o Caso de prueba aparece en Reportes y en Exportar como **(diseño visual)**. Uno de **Reporte** se ofrece en todos los reportes que conocen alguno de sus campos; los demás, en el suyo.

## 7.9 Variables y secuencias

**Variables y secuencias** (`/sequences`, menú Automatización) reúne los valores que no escribes a mano:

- **Variables integradas**: `{{now_date}}`, `{{now_time}}`, `{{now_iso}}`, `{{now_epoch}}`, `{{uuid}}` y `{{seq}}`, con lo que valdrían en este momento y un botón para copiarlas.
- **Consecutivo global `{{seq}}`**: compartido por todos los proyectos. Puedes cambiar su **Próximo valor**. Un flujo puede tener su propio consecutivo.
- **Consecutivos con nombre `{{seq:nombre}}`**: del proyecto activo. Aparecen la primera vez que se usan, o los creas antes para decidir **Empieza en**, **Avanza de a** y un **Formato** (`FAC-{n:04}` da `FAC-0001`). Puedes ajustarlos o eliminarlos después; uno eliminado que se vuelve a usar arranca en 1.

El nombre admite hasta 100 letras, números, `_`, `-`, `.` o `:`, sin espacios.
