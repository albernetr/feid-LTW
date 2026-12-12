---

# 6. Banco de trabajo

El **Banco de trabajo** es la pantalla donde pruebas, guardas y ejecutas. Todo se abre en pestañas: peticiones API, pruebas de navegador, conversaciones, flujos y suites.

![Banco de trabajo: pruebas a la izquierda, pestañas al centro, inspector a la derecha](img/10-espacio-vacio.png)

| Zona | Qué contiene |
|---|---|
| **Izquierda** | **Pruebas**, **Colecciones** e **Historial**, con un buscador. |
| **Centro** | Las pestañas abiertas. Cada una tiene su editor arriba y su resultado abajo. |
| **Derecha** | El inspector: **Detalles**, **Vínculos** y los paneles propios del tipo de pestaña. |

Arrastra los separadores para cambiar el tamaño de las zonas. LTW recuerda tu disposición, el panel elegido y las pestañas abiertas (lo escrito, no los resultados).

> **Puedes explorar sin proyecto.** Enviar peticiones no necesita proyecto ni ambiente. El proyecto activo (arriba a la derecha) hace falta para guardar pruebas, ver el detalle y la evidencia, capturar la pantalla y reportar defectos.

## 6.1 Banco completo, de un tipo o de varios

| Menú | Qué muestra |
|---|---|
| **Banco de trabajo** | Todos los tipos. Es donde se arman los flujos y las suites. |
| **Casos API** | Solo peticiones API (capítulo [8](#cap-8)). |
| **Casos UI** | Solo pruebas de navegador (capítulo [9](#cap-9)). |
| **Conversaciones** | Solo conversaciones (capítulo [10](#cap-10)). |

En las tres últimas, el panel izquierdo indica el tipo (por ejemplo **Solo peticiones API**). Arriba del árbol, un selector elige qué tipos ves: marca **Peticiones API**, **Pruebas UI** y/o **Conversaciones**; la vista cambia al cerrar la lista. Con uno, es esa vista; con varios (por ejemplo API + UI), el árbol, el historial, las colecciones, las pestañas y **Nueva** muestran solo esos tipos; sin ninguno (o con los tres) es el **Banco completo**, el único con flujos y suites, porque mezclan tipos. Lo que tienes abierto te acompaña: al banco completo van todas las pestañas; a otra vista, solo las de sus tipos. Cada vista recuerda sus propias pestañas, y su dirección (`/workbench?focus=api,ui`) se puede guardar como favorito.

## 6.2 Las pestañas

- **＋ Nueva** abre una pestaña nueva. En el banco completo eliges el tipo: **Petición API**, **Prueba UI**, **Conversación**, **Flujo** o **Suite**.
- **‹ ›** desplazan las pestañas cuando no caben. **Ver todas las pestañas** (⇕) las muestra en varias líneas, para compararlas; vuelve a pulsarlo para una sola fila.
- La **estrella** de una pestaña (aparece al pasar el ratón) la marca como favorita: las favoritas van primero y se recuerdan.
- A la derecha de las pestañas están las acciones de la pestaña activa: en una petición API, **Conectividad**, **Código** (`</>`), **Cookies** (🍪), captura, video y **Reportar un defecto**; en una prueba UI, captura, video y defecto; en una conversación, las suyas (capítulo [10](#cap-10)). El último ícono pone el resultado **al lado** o **debajo** de lo que configuras; se recuerda.
- Todas las pestañas tienen la misma distribución: arriba el nombre con su **Ambiente**; debajo la barra (método, protocolo y dirección) con la acción principal al final (**Enviar**; **Navegar**, **Grabar** y **Ejecutar**; o **Ejecutar** en flujos y suites); luego sus sub-pestañas y el resultado.
- Si abres algo guardado que ya está abierto, LTW te lleva a su pestaña.
- El punto **●** indica cambios sin guardar en algo guardado. El marcador indica que viene de una colección.
- La **✕** cierra la pestaña. Si tiene algo escrito que no está guardado (cambios en algo guardado, o un borrador nunca guardado), pide confirmación. Lo que enviaste queda en el historial de todos modos.

Junto al nombre, un distintivo dice de dónde viene lo que ves:

| Distintivo | Significado |
|---|---|
| **Sin guardar** | Borrador nuevo. |
| **Del historial** | Lo abriste desde tu historial. |
| **Guardado · vN** | Prueba, flujo o suite del proyecto. **Guardar** la actualiza. |
| **En una colección** | Elemento de una colección. Ejecutarlo nunca cuenta. |

## 6.3 El panel izquierdo

**Buscar en todo** (lupa junto a **Filtrar**, o **Ctrl + K** desde cualquier parte del banco) abre un buscador que encuentra a la vez las **pruebas**, **flujos** y **suites** del proyecto, los elementos de las **colecciones** que ves y tu **historial**: por nombre, método, dirección, carpeta o colección. Primero lo que empieza con lo que escribes, después lo que lo tiene en el nombre y luego el resto, agrupado por tipo. **↑/↓** elige, **Enter** (o un clic) lo abre en una pestaña y **Esc** cierra. **Filtrar** sigue filtrando solo la sección que tienes abierta.

### Pruebas

![Pruebas del proyecto agrupadas por componente](img/14-izquierda-guardados.png)

Muestra lo guardado en el proyecto activo, agrupado por **componente** (o **Sin componente**). En el banco completo aparecen además los grupos **Flujos** y **Suites**. Un clic abre el elemento en una pestaña.

- El icono de enlace indica que la prueba implementa un caso de prueba.
- Mientras tienes abierto un flujo o una suite, cada elemento que se le puede agregar muestra un **+**.
- El botón de compartir (arriba a la derecha) **exporta las pruebas API a Postman o a Bruno**, con una carpeta por componente (ver «Exportar a Postman o Bruno» en [6.10](#s-6-10)).

### Historial

Guarda lo que pruebas sin que cuente: cada petición, prueba UI o mensaje de una conversación. **Solo lo ves tú.**

- Está agrupado por día (**Hoy**, **Ayer**, fechas). Lo enviado sin proyecto dice **suelta**.
- Un clic abre lo enviado en una pestaña, con el resultado que obtuvo.
- **Agregar a una colección** (marcador) lo conserva en una colección.
- La **estrella** lo protege: no se borra al limpiar ni por antigüedad.
- **Limpiar historial** borra lo no marcado de este proyecto y lo suelto (pide confirmación).
- Se conservan los últimos **300** registros de cada tipo por proyecto; la lista muestra hasta 200. De cada respuesta se guardan hasta 50 000 caracteres; si era más larga, la respuesta lo avisa y las pruebas se evalúan con la respuesta completa.

El buscador filtra por nombre y, en el historial, también por método y URL.

## 6.4 Enviar una petición

![Petición enviada con su respuesta](img/11-espacio-respuesta.png)

| Control | Función |
|---|---|
| **Petición sin nombre** | El nombre de la petición. Opcional para enviar. |
| **Ambiente** (junto al nombre) | Es **de la pestaña**: **URL completa** o un ambiente de cualquiera de tus proyectos. Con ambiente escribes solo la ruta; su URL base, sus variables y su autenticación se aplican solas. En una prueba guardada, elegir otro ambiente no es un cambio de la prueba: es dónde corre esta vez. |
| **Método** (al inicio de la barra, en color) | GET, POST, PUT, PATCH, DELETE, HEAD u OPTIONS. Un clic abre la lista. |
| Protocolo (en la barra) | **https** o **http**. Solo sin ambiente. Si pegas una URL con protocolo, el selector la sigue. |
| Dirección | Dirección completa o ruta. Admite `{{variables}}`. |
| **Enviar** | Envía. También **Ctrl+Enter**. |
| **Conectividad** (junto a las pestañas) | Comprueba la dirección paso a paso. |
| **Código** `</>` (junto a las pestañas) | La petición como código en **curl**, **Python** (requests), **JavaScript** (fetch, Node.js 18+), **C#** (HttpClient), **Java** (java.net.http), **PowerShell** 7+ o **Go**; el último elegido se recuerda. Es la petición que enviaría el banco: con los `:parámetros` aplicados, las `{{variables}}` que conoce reemplazadas (ambiente < colección < petición; las demás quedan escritas), su autenticación, redirecciones, TLS y tiempo de espera. Los secretos nunca van en el código: se leen de una variable de entorno con su nombre (`os.environ["TOKEN"]`, `$env:TOKEN`…), y un comentario dice cuáles definir. Lo que un lenguaje no hace con su biblioteca estándar (multipart en Java o Go, TLS sin verificar en Java) se dice en un comentario. **Copiar** lo deja en el portapapeles. |
| **Capturar la pantalla del banco (como evidencia)** y **Capturar video** (junto a las pestañas) | Evidencia de la pantalla. |
| **Reportar un defecto con la evidencia de esta pestaña** (junto a las pestañas) | Abre el reporte de defecto. |
| **Guardar** (en el riel del inspector, o **Ctrl+S**) | Guarda la petición. |

![Código de la petición en Python](img/63-codigo-peticion.png)

Con un ambiente elegido, una URL completa solo se acepta si es de ese ambiente.

La dirección colorea, dentro del mismo campo y mientras escribes, cada `{{variable}}` y cada `:parámetro` de ruta: **verde** si tiene valor, **gris** si se calcula sola en cada envío y **rojo** si falta (azul, un instante, mientras se comprueba). Bajo la barra, **Variables:** lista las `{{variables}}` que usa la petición: en verde las que tienen valor, en gris las que se calculan solas y en ámbar las que están **sin valor**. Si falta alguna, la petición **no se envía** y el error dice cuáles.

Debajo están las pestañas **Params**, **Headers**, **Body**, **Pruebas** y **Variables**, cada una con cuántos elementos tiene (Body muestra un punto si tiene contenido); **»** abre **Ajustes**. Si la dirección tiene segmentos `:nombre` (por ejemplo `/users/:id`, como en Postman y Bruno), **Params** muestra la sección **Ruta** con un valor por cada uno (admite `{{variables}}`); un segmento sin valor detiene el envío antes de salir. Las filas desactivadas se guardan con la prueba y nunca se envían. Params, Headers y Variables son tablas con **Descripción** por fila: para qué sirve cada una (se guarda con la prueba y viaja en `ltw.spec/1`; el modo **Texto** no la muestra, pero la conserva). **Pruebas** define lo que debe cumplir la respuesta y se explica en el capítulo [8](#cap-8). **Ajustes** tiene el **Tiempo de espera (s)** de la petición (20 por omisión, hasta 600): si el servicio no responde en ese tiempo, el envío termina en error. También **Verificar el certificado TLS** (activado): apágalo solo para un servidor de pruebas con certificado propio o vencido; entonces junto a las pestañas aparece **TLS sin verificar** en rojo, la respuesta lo avisa y queda anotado en el historial, el detalle, la evidencia y el brief (el curl lleva `-k`). Y **Seguir redirecciones**: por omisión no se siguen (un 301 o 302 se ve tal cual, con su `Location`, y la respuesta avisa «Redirección no seguida»). Si la activas, junto a las pestañas aparece **Sigue redirecciones** y la respuesta muestra en ámbar cada salto y el destino final; los saltos quedan en el historial, el detalle, la evidencia y el brief para agente. Las pruebas evalúan la respuesta final, `Authorization` no viaja a otro origen y se admiten hasta 10 saltos.

### Params y Headers

![Headers con la fila de autorización](img/16-inspector-headers.png)

- Cada fila tiene una casilla, un nombre, un valor y una **✕**. Sin la casilla, la fila se conserva pero no se envía.
- **Agregar** crea una fila. En **Headers** hay atajos: **+ Content-Type**, **+ Accept** y **+ Bearer** (agrega `Authorization: Bearer {{secret:TOKEN}}`).
- **Texto** cambia a edición masiva: una línea por elemento, `Nombre: valor` o `nombre=valor`. Con `#` al inicio queda desactivada. Se aplica al salir del cuadro.
- Los parámetros escritos en la URL se combinan con los de **Params**.
- La autenticación (pestaña **Auth**) se agrega sola.

### Auth

Cómo se autentica esta petición. Por omisión **Heredar del ambiente**: usa la del ambiente elegido, y la pestaña dice cuál es. Si eliges otra, la petición usa la suya aunque el ambiente tenga una, y la pestaña lleva un punto (**Auth •**).

| Tipo | Qué se envía |
|---|---|
| **Heredar del ambiente** | La del ambiente (ver [7.3](#s-7-3)). Sin ambiente, ninguna. |
| **Sin autenticación** | Nada, aunque el ambiente tenga una. |
| **Bearer token** | `Authorization: Bearer <token>`. El token sale de un secreto o de una variable de entorno. |
| **API Key** | La clave en un header (por omisión `X-API-Key`) o en un parámetro de la query. |
| **Basic** | `Authorization: Basic` con el usuario y la contraseña (de un secreto). |
| **OAuth 2.0** | **Client credentials** o **Password**: URL del token, Client ID, el secreto con el client secret (opcional), scope y si las credenciales del cliente van en el body o en un header Basic. Con Password, además el usuario y el secreto con la contraseña. |

Los campos de secreto guardan solo el **nombre** de un secreto (de **Secretos**, o una variable de entorno con ese nombre, que puedes escribir); el valor nunca se guarda en la prueba, el historial, la evidencia ni las exportaciones. Usuario, URL del token, Client ID y scope admiten `{{variables}}`.

Con **OAuth 2.0** el token se pide la primera vez que hace falta y se reutiliza mientras la aplicación está abierta, hasta poco antes de expirar; nunca se guarda. Si el servicio responde **401**, se pide uno nuevo y se reintenta una vez. Si no se puede obtener (URL equivocada, credenciales rechazadas), la ejecución termina en **Error** sin enviar la petición, con la respuesta del servidor de tokens. El detalle de una ejecución y el brief dicen qué autenticación salió («OAuth 2.0 (client credentials) · de la petición»), nunca sus valores.

### Body

![Editor de body JSON](img/17-inspector-body.png)

Arriba eliges el tipo de cuerpo:

| Tipo | Cómo se edita y cómo se envía |
|---|---|
| **JSON** (por omisión) | El distintivo dice **vacío**, **JSON válido** o **JSON inválido** (pasa el ratón para ver el error). Botones: **Formatear**, **Minificar** y **Usar la última respuesta** (copia lo recibido como body). |
| **Texto** / **XML** | Un editor de texto. Sin un header `Content-Type`, se envía `text/plain` o `application/xml`. |
| **Formulario** | Una tabla de campos; se envía `application/x-www-form-urlencoded`. |
| **Multipart** | Una tabla de partes: cada una es un texto o un archivo (📎 **Adjuntar**). Se envía `multipart/form-data`. |
| **GraphQL** | **Query** y **Variables (JSON)**; se envía como JSON `{query, variables}`. |
| **Ninguno** | Sin cuerpo. |

Todos admiten `{{variables}}`.

**Archivos en multipart.** El archivo se guarda en la base, dentro del proyecto, y la prueba lleva solo su referencia (nombre, tipo y tamaño): corre igual en otra máquina o en una base compartida, y viaja con **Exportar/Importar**. El historial, la evidencia y el brief muestran el nombre del archivo, nunca su contenido; el `curl` lo pone como `-F campo=@archivo`. Para cambiarlo, quita el archivo (✕) y adjunta otro. Si el archivo ya no existe, la ejecución termina en error **sin enviar nada**. Borrar el proyecto borra sus archivos.

Por omisión un archivo puede pesar hasta **5 MB** y la petición completa (archivos y campos) **20 MB**. Se cambian en **Configuraciones → Base de datos → Límites** (ver [15.7](#s-15-7)); un archivo más grande se rechaza al adjuntarlo, y una petición más pesada termina en error antes de enviarse.

## 6.5 Variables y secretos

![Variables de la petición y extracciones](img/20-inspector-variables.png)

Escribe `{{nombre}}` en la URL, los headers, la query o el body.

| Forma | De dónde sale |
|---|---|
| `{{nombre}}` | De la pestaña **Variables**, del ambiente o del flujo. |
| `{{secret:NOMBRE}}` | Del almacén seguro. El valor no se guarda con la petición y se oculta en los resultados. |
| `{{now_date}}` `{{now_time}}` `{{now_iso}}` `{{now_epoch}}` | Fecha y hora del envío, en la hora local del equipo donde corre LTW (`now_iso` incluye su desfase). |
| `{{uuid}}` | Identificador único. |
| `{{seq}}` | Consecutivo global; avanza con cada envío que lo usa. |
| `{{seq:nombre}}` | Consecutivo con nombre del proyecto. |
| `{{random:conjunto.columna}}` | Una fila al azar de un conjunto de datos. Sin columna, si el conjunto tiene una sola. |

Si un nombre se repite, gana el último de esta lista: los que se calculan solos → ambiente → petición → flujo.

En la misma pestaña, **Extraer de la respuesta (para encadenar en un flujo)** guarda un valor para los pasos siguientes de un flujo. Cada fila tiene **Guardar como** (nombre), **De** y lo que se busca:

| De | Qué escribes | Qué guarda |
|---|---|---|
| **Body (JSONPath)** | Una ruta, p. ej. `$.token`. | Ese valor del cuerpo. |
| **Header** | El nombre del header. | Su valor. |
| **Código HTTP** | Nada. | El código de la respuesta. |
| **Body (regex)** | Una expresión regular. | El primer grupo entre paréntesis o, sin grupos, todo lo que coincide. |

**Agregar extracción** crea una fila. Si un valor no se encuentra, el envío falla y dice cuál.

## 6.6 La respuesta

Al enviar ves la línea de estado (por ejemplo **200 OK · 1,4 s · 12,3 KB**, en verde, ámbar o rojo según el código) y, si hay pruebas, cuántas pasaron (`n/m pruebas`). Sin respuesta todavía, la zona muestra los atajos del banco. Si no hubo respuesta, el motivo aparece en rojo. **Ver detalle y evidencia** abre el detalle completo; solo está para lo recién enviado.

| Pestaña | Contenido |
|---|---|
| **Cuerpo** | Como **Texto** (con números de línea, plegado y colores de JSON, HTML o XML) o, si es JSON, **Árbol**. **Filtrar con JSONPath** muestra solo una parte (`$.items[0].name`, `$.items[*].id`), con las mismas rutas que las pruebas. Una página HTML se ve también como **Vista previa**, aislada: se dibuja pero nada de ella se ejecuta. A la derecha, **Copiar** el cuerpo y **Guardar** como archivo de su tipo (`.json`, `.html`, `.xml` o `.txt`). Debajo, los **campos que suelen cambiar** (fechas, identificadores). |
| **Headers (n)** | Los headers recibidos (la pestaña dice cuántos) en una tabla: **Filtrar headers** por nombre o valor, copiar uno con su icono o **Copiar todos** como `Nombre: valor`, uno por línea. |
| **Pruebas** | Cada prueba con ✓ o ✗ y, si falló, el valor obtenido. |
| **Tiempos** | Dónde se fue el tiempo, en cascada: una barra por petición enviada (cada redirección seguida es otra) con **Conexión (DNS + TCP)**, **TLS**, **Envío**, **Espera (primer byte)** y **Descarga**, en milisegundos. Una conexión reusada no tiene conexión ni TLS propios, y lo dice. También aparecen en el detalle de la ejecución, la evidencia y el brief de un fallo. |
| **Diff** | Las diferencias con tu respuesta anterior al mismo método y URL que esté en tu historial. |
| **Conectividad** | Solo si la comprobaste. |

![Tiempos por fase de una petición](img/62-tiempos.png)

![Respuesta como árbol plegable](img/12-respuesta-arbol.png)

![Diferencias con la respuesta anterior](img/28-respuesta-diff.png)

### Cookies

Como en un navegador, las cookies que pone un servicio (`Set-Cookie`, también en las redirecciones seguidas) se guardan y se envían en tus próximas peticiones del banco a ese dominio: por ejemplo, un login que deja una sesión. Se guardan por **ambiente** o, con **URL completa**, por **origen** (`https://host:puerto`). Solo para ti y **solo en memoria**: duran mientras la aplicación está abierta y nunca van a la base ni al disco. Las ejecuciones programadas, los flujos y las suites no las usan: empiezan limpias, para que su resultado no dependa de lo que quedó de una exploración.

Junto al estado de la respuesta, **🍪 n · +m** dice cuántas se enviaron y cuántas nuevas llegaron (sus nombres, al pasar el ratón). El botón **Cookies** (🍪) de la barra de la pestaña abre las de su ambiente u origen: nombre, valor (oculto; el ojo lo muestra), dominio y ruta. Puedes cambiarlas, **Agregar** una, quitar una o **Borrar todas**, y **Guardar**. El historial anota solo los nombres: el valor de una cookie se tapa como un secreto, también si el servicio lo devuelve en el cuerpo.

## 6.7 Conectividad

![Resultado de conectividad](img/23-conectividad.png)

| Paso | Qué comprueba |
|---|---|
| **DNS** | Que el nombre se resuelva. |
| **TCP** | Que se abra la conexión al puerto. |
| **TLS** | Solo https: versión y vencimiento del certificado. |
| **HTTP** | Que un `GET` obtenga respuesta: código, tamaño y servidor. |

Cada paso muestra su tiempo. Si uno falla, los siguientes no se ejecutan. No guarda nada.

## 6.8 Guardar

**Guardar** actualiza lo que la pestaña tiene abierto. Si nunca se guardó, pregunta **¿Dónde la guardas?**

![Dónde guardar lo que probaste](img/21-inspector-guardar.png)

| Destino | Para qué |
|---|---|
| **Como prueba del proyecto** | Tiene versiones, entra en flujos y suites e implementa casos de prueba. Sus ejecuciones cuentan. |
| **En una colección** | Para tenerla a mano, personal o compartida. Nunca cuenta; luego puedes convertirla en prueba. |

Los flujos y las suites se guardan siempre en el proyecto activo, sin preguntar.

- Si la petición usa **URL completa** o un ambiente de otro proyecto, se usa el ambiente del proyecto con esa misma URL base. Si no existe, se crea (con la autenticación y las variables del original, si lo hay).
- Una petición sin nombre toma su método y su ruta. Las demás pestañas necesitan un nombre.
- Si otra persona cambió lo mismo mientras lo editabas, LTW **no sobrescribe**: te pide abrirlo de nuevo.

### Qué ejecución cuenta

| Lo que ejecutas | Resultado |
|---|---|
| Una prueba guardada **sin cambios**, en un ambiente de su proyecto | **Ejecución de la prueba · cuenta**: queda en el historial de ejecuciones (capítulo [13](#cap-13)) y cuenta para cobertura, reportes y defectos. Corre en el ambiente que elijas. |
| Un borrador, una prueba con cambios o en un ambiente de otro proyecto, algo del historial o de una colección | **Exploración · no cuenta**: queda solo en tu historial. |
| Un flujo o una suite | Siempre cuenta, por eso hay que guardarlo antes. |

## 6.9 El inspector

| Panel | Aparece en | Contenido |
|---|---|---|
| **Detalles** | Todas | Dónde está guardado y su componente. |
| **Documentación** | Peticiones, pruebas UI y conversaciones | Su documentación en Markdown (más abajo). |
| **Vínculos** | Todas | Caso de prueba que implementa y dónde se usa. |
| **Lote** | Petición API | La misma petición con varias entradas (capítulo [8](#cap-8)). |
| **Agente** y **Asistente IA** | Petición API | Trabajo con agentes y con un modelo de IA (más abajo). |
| **Parámetros**, **Asistente de IA** y **Háblale al Asistente** | Conversación | Capítulo [10](#cap-10). |

Los paneles son íconos en un riel vertical a la derecha (su nombre aparece al pasar el ratón). Pulsar el ícono del panel abierto lo **colapsa** y deja solo el riel; cualquier ícono lo vuelve a abrir. Se recuerda si lo dejaste abierto o colapsado.

**Documentación** es lo que hay que saber de la prueba o del elemento de colección: para qué sirve, qué datos usa, qué esperar. Se escribe en Markdown (`#` títulos, `-` listas, `**negrita**`, `` `código` ``, enlaces) con **Editar** y se lee con **Ver**. Se guarda con **Guardar** (Ctrl+S): en una prueba queda con su versión; en un elemento de colección es su nota. Viaja al exportar a Postman o Bruno y en los documentos de la colección.

**Detalles** muestra dónde está guardado y el **Componente**, que agrupa la prueba en el árbol (se aplica al guardar; no está en flujos ni suites).

Debajo de los paneles, el riel tiene las **acciones** de lo que muestra la pestaña, visibles también con el inspector colapsado:

| Acción | Función |
|---|---|
| **Guardar** (también **Ctrl+S**) | Guarda la pestaña. Una conversación se guarda aquí o con **Guardar configuración**. |
| **Guardar como nueva** | Crea otra y deja la original como estaba. Solo en algo guardado. |
| **Agregar a una colección** | Una copia para tenerla a mano. La pestaña queda como está. No está en flujos ni suites. |
| **Reporte: cómo le ha ido** | En pruebas y suites guardadas: **Vista previa**, **HTML**, **PDF**, **Word** o **Markdown**. |
| **Eliminar del proyecto** | Pide confirmación. El historial de ejecuciones se conserva y la pestaña queda abierta sin guardar. Un flujo no se elimina si lo usa una programación o una suite, ni una prueba si la usa un flujo o una suite: el mensaje dice cuáles. |

Para eliminar una prueba que usa un flujo, quítala antes de él: **Vínculos** dice qué flujos la usan.

**Vínculos** de una prueba: **Caso de prueba** (el que implementa; se guarda al elegirlo) y **Flujos que la usan**. Si el caso de prueba cambió después, avisa que implementas una versión anterior: revisa y guarda para ponerla al día. En un flujo: el caso de prueba que implementa y **Suites que lo usan**. En un elemento de colección: la prueba en que se convirtió, con **Abrir la prueba**.

## 6.10 Colecciones

![Colecciones con una respuesta fijada y una nota](img/29-colecciones.png)

Una colección guarda lo que quieres tener a mano sin que sea una prueba. Puedes ejecutar sus elementos cuantas veces quieras y **nunca cuentan**.

- **Nueva colección** (botón de carpeta): **Nombre** y **Compartida con el proyecto**. Sin proyecto activo queda personal y **suelta**. Dos colecciones que ves no pueden llamarse igual (sin distinguir mayúsculas).
- Al agregar un elemento indicas **Nombre**, **Colección** (o **… o una colección nueva**, que puede ser **La nueva, compartida con el proyecto**), **Fijar la respuesta** y **Nota (opcional)**, que es el comienzo de su documentación.
- En la lista, la chincheta indica respuesta fijada, la hoja que tiene documentación y la marca verde que ya se convirtió en prueba.
- **Carpetas**: una colección puede tener carpetas dentro de carpetas, plegables, cada una con cuántos elementos tiene. **Arrastra** un elemento a una carpeta (o al nombre de la colección, para dejarlo arriba) para moverlo, o sobre otro elemento para dejarlo justo antes de él. Una carpeta también se arrastra, con todo lo que tiene, a otra o al nombre de la colección. Solo dentro de la misma colección. El menú ⋮ de una carpeta ofrece **Nueva subcarpeta**, **Renombrar** y **Eliminar la carpeta**: lo que tenía sube a la carpeta de arriba, nunca se borra un elemento. Las carpetas de lo importado de Postman, Bruno o Insomnia se conservan, y viajan al exportar.

| Menú de la colección (⋮) | Función |
|---|---|
| **Exportar a Markdown**, **HTML**, **PDF** o **Word** | Descarga toda la colección como documento. |
| **Exportar a Postman** / **Exportar a Bruno** | La descarga para abrirla en ese cliente (ver abajo). |
| **Nueva carpeta** | Una carpeta arriba de la colección; aunque esté vacía, se conserva. |
| **Documentación** | La de la colección, en Markdown (es su descripción). Una carpeta tiene la suya en su propio menú ⋮; la sigue si la renombras o la mueves. Al exportar la colección (documento, Postman o Bruno) va con ella. |
| **Copiar como brief para un agente** | La copia en Markdown para pegarla en otro agente. |
| **Variables** | Las de la colección: valen para todos sus elementos. Las del ambiente quedan debajo y las de cada petición encima. Nunca escribas credenciales: usa `{{secret:NOMBRE}}`. |
| **Renombrar** | Solo quien la creó. |
| **Compartir con el proyecto** / **Dejar de compartir** | Solo quien la creó y si es de un proyecto. |
| **Eliminar** | Solo quien la creó. Las pruebas en que se convirtieron sus elementos se conservan. |

Con un elemento abierto, **Detalles** ofrece:

| Control | Función |
|---|---|
| **Documentación** (en el riel) | Su documentación en Markdown; se guarda con **Guardar**. |
| **Fijar la respuesta actual** / **Quitar la respuesta fijada** | Guarda o quita la respuesta con el elemento. |
| **Guardar** (en el riel, o **Ctrl+S**) | Actualiza lo que ejecuta. |
| **Convertir en prueba** | Crea una prueba del proyecto. El elemento sigue en su colección. Si no elegiste **Componente**, se propone el que declara en su contrato la operación que llama (método y ruta), primero entre los que corren en su ambiente; si no hay uno solo, queda sin componente. |
| **Quitar de la colección** | Pide confirmación. |
| **Exportar esta página** | **Markdown**, **HTML**, **PDF** o **Word**. |

### Importar de Postman, Bruno, Insomnia o un HAR

El botón **Importar** (junto a **Nueva colección**) trae una colección de otro cliente:

| Formato | Qué se elige |
|---|---|
| **Postman** v2.1 | El `.json` de la colección, o un `.zip` con la colección y sus ambientes (`.postman_environment.json`). |
| **Bruno** | La carpeta de la colección comprimida en `.zip` (con `bruno.json`, sus `.bru` y `environments/`). |
| **Insomnia** v4 | La exportación `.json` («Insomnia v4»). |
| **HAR** | Lo que guarda el panel de red del navegador o un proxy. |

Primero ves lo que traería, sin que nada cambie:

- **Resumen**: cuántas peticiones y carpetas, y qué ambientes trae el archivo.
- **A dónde van**: cada URL base de sus peticiones (o de cada ambiente del archivo). Si el proyecto ya tiene un ambiente con esa URL, se propone **Usar** ese; si no, **Crear el ambiente** (puedes cambiarle la URL base o elegir otro ambiente del proyecto) o **Sin ambiente**, y la petición guarda su dirección completa. En un HAR solo se propone el host con más llamadas; los demás (analítica, CDN) quedan sin ambiente.
- **Secretos a crear**: ningún valor de credencial se importa (tokens, contraseñas, claves, un `Authorization` del tráfico). Cada uno queda como el **nombre** de un secreto, que creas en **Secretos** con su valor del archivo original.
- **Lo que no se tradujo o cambió**: scripts y tests de Postman o Bruno, archivos de multipart, OAuth 2.0 con *authorization code*, llamadas repetidas de un HAR…

**Importar** lo hace todo de una vez: crea la colección (compartida con el proyecto, si lo marcas), los ambientes nuevos y sus elementos. Nunca crea pruebas ni componentes: una URL dice dónde corre, no qué se prueba. Las carpetas del archivo se conservan, las variables de la colección quedan en **Variables** y las de cada ambiente en su ambiente (a un ambiente existente solo se le agregan las que no tiene). La autenticación de cada petición, o la heredada de su carpeta o colección, queda en su pestaña **Auth**. Sin proyecto activo, entra como colección personal suelta y sin ambientes.

### Exportar a Postman o Bruno

Una colección (menú ⋮) o las pruebas API del proyecto (botón de compartir de **Pruebas**) se descargan para el otro cliente:

- **Postman**: la colección v2.1 (`.json`); si sus peticiones usan ambientes, un `.zip` con la colección y un `.postman_environment.json` por ambiente.
- **Bruno**: la carpeta de la colección en `.zip` (`bruno.json`, un `.bru` por petición, `environments/`). Descomprímela y ábrela en Bruno.

Qué viaja: peticiones, carpetas (o una por componente), headers y parámetros (también los desactivados), parámetros de ruta, cuerpo de cada tipo, autenticación (la heredada del ambiente queda en cada petición) y las variables. Cada ambiente usado se exporta con su URL como `{{baseUrl}}` (con varios ambientes, `{{baseUrl_<ambiente>}}`, para que elegir uno nunca mande una petición al servicio de otro). Las reglas de **Pruebas** se escriben como tests del otro cliente (`pm.test` en Postman, `tests` en Bruno); las que no tienen equivalente fiel (por ejemplo `json_schema`) se avisan.

Ningún valor de credencial sale: `{{secret:NOMBRE}}` y los secretos de la autenticación van como la variable `{{NOMBRE}}` **sin valor** (secreta en el ambiente), para completarla en el otro cliente. Los archivos de multipart tampoco viajan. Al terminar, si algo no se exportó, se dice qué.

## 6.11 El detalle de una ejecución

**Ver detalle y evidencia** abre el mismo detalle que el historial de ejecuciones:

- Estado, nombre, fecha y quién la ejecutó. En un flujo, las filas sorteadas.
- **API**: código, tiempo, **Petición enviada (lo que salió)** con los secretos ocultos, reglas de enriquecimiento aplicadas (✎), cada prueba con su resultado, **Variables extraídas** y **Respuesta**. Si falló y está en el historial de ejecuciones, **Brief para agente**.
- **UI**: cada paso, la captura, el video y la traza, con **Descargar captura**, **Descargar video**, **Guardar video en mi carpeta** y **Descargar traza (Playwright)**.
- **Flujo o suite**: cada paso o miembro, con **Ver detalle**.
- **Pedir veredicto al modelo** (API y UI): el modelo de IA argumenta si la ejecución cumple su objetivo. Va en la evidencia que descargues después; no se guarda.
- **Descargar evidencia**: **Ver en pestaña nueva**, **Guardar en mi carpeta**, **HTML**, **PDF**, **Word**, **Markdown** y **Enviar a Jira/Azure DevOps**.
- **Reportar defecto**, si falló.

## 6.12 Capturas y defectos

**Capturar la pantalla del banco** guarda una foto de la zona central. **Capturar video** toma una foto por segundo hasta que pulsas **Detener grabación**. Cada captura queda en el historial de ejecuciones con su propio detalle. Funciona sin conexión a internet.

**Reportar un defecto** pide **Qué está mal**, **Severidad**, **Prioridad** (Crítica, Alta, Media o Baja) y una descripción opcional. Incluye como evidencia lo último que ejecutó la pestaña. Si la prueba ya tiene defectos abiertos, te los muestra antes. Lo encuentras después en **Defectos**.

## 6.13 Panel Agente

![Panel Agente con el brief del último fallo](img/26-inspector-agente.png)

Intercambia casos y fallos con otros agentes (capítulo [17](#cap-17)).

| Sección | Qué hace |
|---|---|
| **Brief del último fallo** | Cuando una petición con pruebas falla: qué se envió, qué se esperaba, qué llegó y dónde mirar. **Copiar brief (Markdown)** y **Descargar failure.json**. |
| **Esta petición como especificación** | La petición como `ltw.spec/1`. **Copiar** y **Descargar**. |
| **Importar una especificación** | Pega un `ltw.spec/1`. **Validar y cargar el primer caso** lo abre en una pestaña; **Importar todo al proyecto** lo guarda en el proyecto activo. Los errores y avisos salen con su ruta. |
| **API local y línea de comandos** | El token (mostrar, copiar, **Regenerar**) y ejemplos. Al regenerarlo, el anterior deja de valer. Si lo fija `LTW_AGENT_TOKEN`, no se regenera aquí: se cambia en esa variable. |

## 6.14 Panel Asistente IA

Necesita un modelo conectado. Si no lo hay, **Ir a Modelos de IA** te lleva a conectarlo. **Modelo activo** cambia entre los modelos registrados.

- **Explicar el último fallo**: **Ver exactamente lo que se enviará** muestra el texto antes de mandarlo (los secretos ya van quitados, y dice si sale hacia un modelo de esta máquina o de fuera); **Explicar con el modelo** lo envía y muestra la respuesta: qué pasó, causa más probable, dónde corregir y siguiente paso. Cuenta como fallo un error, una prueba que no pasa o una respuesta 4xx/5xx, aunque la petición aún no tenga pruebas. La respuesta no se guarda. Si escribiste **Documentación** de la prueba (tal como está en la pestaña, aunque no la hayas guardado) o la prueba viene de una colección, el texto de su colección y de sus carpetas va al final, en **Documentación del equipo**: ayuda al modelo a entender qué se quería comprobar, y lo ves en **Ver exactamente lo que se enviará**.

Tras la explicación puedes **seguir preguntando** («¿y si es el token?»): escribe en el campo y pulsa **Preguntar** (o Enter). Cada pregunta reenvía el mismo informe, la documentación y lo hablado hasta ahora (las últimas ocho intervenciones), con los secretos quitados. Si la pestaña es una **prueba guardada**, la conversación se **recuerda** (solo tú la ves, y la comparte con el asistente del banco): al volver a abrir la explicación sigue ahí; apaga **Recordar lo hablado sobre esta prueba** para que no se guarde, o pulsa **Olvidar lo hablado**. Se borra sola con la prueba, y también la ves y la borras en Configuración. En una pestaña sin guardar vive solo en la ventana y se pierde al cerrarla.

Lo mismo está donde ves el fallo, sin abrir este panel: **Explicar con IA**, junto a **Ver detalle y evidencia** bajo la respuesta, y **Explicar el fallo con IA** en el detalle de una ejecución que falló.
- **Generar casos con el modelo**: escribe **Qué quieres probar**, elige si quieres un **Contrato OpenAPI como contexto** y pulsa **Generar especificación**. Si es válida, puedes **Cargar el primer caso** o **Importar todo al proyecto**. No se guarda nada hasta que lo importas.

## 6.15 Atajos y trucos

![Búsqueda global con Ctrl+K](img/61-busqueda-global.png)

| Acción | Cómo |
|---|---|
| Enviar o ejecutar la pestaña | **Ctrl+Enter** (en una conversación, **Enter** en la caja de escribir) |
| Guardar la pestaña | **Ctrl+S** |
| Buscar en todo el banco | **Ctrl+K** (ver [6.3](#s-6-3)) |
| Elegir el ambiente de la pestaña | **Ctrl+E** abre su lista; ↑/↓ y **Enter** eligen, **Esc** la cierra |
| Pestaña nueva / cerrar la pestaña | **Alt+N** / **Alt+W** (Ctrl+N y Ctrl+W son del navegador) |
| Ver todos los atajos | **?**, fuera de un campo de texto (dentro de uno, es un carácter más) |
| Repetir algo anterior | Clic en el historial → **Enviar** |
| Comparar con la respuesta anterior | Pestaña **Diff** |
| Reenviar lo recibido con cambios | **Body → Usar la última respuesta** |
| Desactivar un header sin borrarlo | Quita su casilla (o `#` en modo **Texto**) |
| Duplicar una prueba | **Guardar como nueva**, en el riel del inspector |
| Expandir el menú | Pasa el ratón por el borde izquierdo |
