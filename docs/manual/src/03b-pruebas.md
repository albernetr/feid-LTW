---

# 8. Casos API

Un **caso API** es una petición HTTP guardada en el proyecto con las pruebas que debe cumplir su respuesta. **Casos API** abre el banco solo con peticiones. La petición, la respuesta y el guardado se explican en el capítulo [6](#cap-6).

## 8.1 Crear un caso

| Desde | Cómo |
|---|---|
| **Casos API** | **＋ Nueva** (**Nueva petición API**), arma la petición, agrega pruebas y **Guardar → Como prueba del proyecto**. |
| El historial | Abre un envío anterior y guárdalo. |
| Un componente con contrato | **Probar** y **Crear caso** abren la operación con su método, su ruta y un ejemplo de query y body (capítulo [7](#cap-7)). |
| Una colección | **Detalles → Convertir en prueba**. |
| Un agente o el modelo de IA | Paneles **Agente** y **Asistente IA**. |

Un caso sin pruebas se puede guardar, pero al ejecutarlo no pasa: sin una regla que se cumpla, nada confirma el resultado.

## 8.2 Pruebas

![Pruebas generadas desde la respuesta](img/18-inspector-pruebas.png)

**Agregar prueba** crea una regla (por defecto, código HTTP igual a 200). Elige su tipo y completa sus campos. Los 26 tipos están en el capítulo [20](#cap-20). El caso pasa solo si pasan **todas**.

- **JSONPath** ofrece los campos de la última respuesta; también puedes escribir la ruta.
- **Cuerpo JSON idéntico al esperado** y **Cuerpo cumple JSON Schema** abren un editor JSON y un campo **Ignorar (JSONPath, coma)** para lo que cambia en cada envío.
- Tras **Enviar**, cada regla muestra ✓ o ✗ y, si falla, el valor obtenido.

![Una prueba que falla, con lo obtenido](img/25-pruebas-fallan.png)

### Generar desde la respuesta actual

| Opción | Qué genera |
|---|---|
| **Respuesta exacta (ignorando campos volátiles)** | El código y el cuerpo idéntico, salvo lo indicado en **Ignorar campos (JSONPath, coma)**. |
| **Solo estructura (JSON Schema)** | El código y los mismos campos y tipos. Solo con respuestas JSON. |
| **Solo código HTTP** | El código. |

Los campos que suelen cambiar se rellenan solos en **Ignorar campos** tras enviar. **Generar pruebas** reemplaza las reglas que tengas.

**Proponer con IA** (necesita un modelo conectado) le pide al modelo reglas a partir de la última respuesta y de la documentación de la prueba. **Ver exactamente lo que se enviará** muestra el texto antes (sin secretos ni `Set-Cookie`). Cada propuesta trae su razón y se **prueba contra esa misma respuesta**: las que se cumplen vienen marcadas; las que no, sin marcar y con lo que se encontró. Las inválidas y las que ya tienes se descartan. **Agregar las marcadas** las suma a tus reglas sin quitar ninguna; son sugerencias, contrástalas con el contrato.

**Proponer casos con IA** (necesita un modelo conectado y que la petición corresponda a una operación del contrato de un componente) le pide al modelo casos nuevos para esa operación: negativos (un campo ausente, un tipo equivocado, un id que no existe), de límites y otros válidos. **Ver exactamente lo que se enviará** muestra el texto antes (sin secretos). Cada caso trae su razón, el código que espera y, si el contrato no declara ese código, un aviso. **Abrir las marcadas** los abre como pestañas nuevas **sin enviar ni guardar**: revisa cada una, envíala y guarda las que sirvan. El código esperado es lo que el modelo cree que dice el contrato; contrástalo. Para que el parámetro de ruta (`{id}` en el contrato, `:id` en el banco) se use, elige un ambiente en la pestaña.

**Asistente del banco** (el icono ✦ de la barra de la petición; necesita un modelo conectado) es una conversación sobre la petición abierta. Dile qué necesitas («apunta esta petición a la operación de datasets», «agrega las reglas que faltan») y el modelo puede **mirar** la última respuesta y los contratos del proyecto; lo que quiera **cambiar** no lo hace él: te lo propone como una lista que marcas y aplicas con **Aplicar las marcadas** (cambiar el método, la ruta, la query, los headers, el cuerpo o los parámetros de ruta; agregar reglas). No cambia credenciales ni cookies. **Enviar** la petición también te lo propone y pide tu confirmación cada vez; lo mismo **importar un contrato**: si le das la dirección de un contrato OpenAPI (el `.json`/`.yaml`, su Swagger UI o Redoc) y el componente, te propone «Importar el contrato de … en el componente …», y solo al pulsar **Importar…** y confirmar se descarga y se guarda en ese componente (con sus etiquetas, si pidió solo algunas) y se liga el ambiente del servidor que declara; el componente tiene que existir ya, y el modelo ve cuáles hay y si tienen contrato; también puede proponer **dejar la petición en una colección** («guarda la petición en la colección …»): la propuesta dice si usa una que ya tienes o si creará una nueva, **personal** (nunca la comparte con el proyecto), y solo al pulsar **Guardar…** y confirmar se guarda como elemento de la colección, con su respuesta fijada si ya se envió. Es lo mismo que «Agregar a una colección» (algo a mano que nunca cuenta, no una prueba del proyecto); en una pestaña sin guardar, la pestaña pasa a ser ese elemento, y en una que viene de otro lado se guarda una copia; lo que responda el servicio se le cuenta al modelo para que siga. No guarda la prueba (eso lo haces tú). Si la pestaña es una prueba guardada, **lo hablado se recuerda** (solo tú lo ves; es el mismo hilo que el de «Explicar con IA»): apaga **Recordar lo hablado sobre esta prueba** para que no se guarde, o pulsa **Olvidar lo hablado**; en una pestaña sin guardar se pierde al cerrar. **Ver exactamente lo que se enviará** muestra el texto antes, sin secretos.

**Agregar validación del contrato** agrega una regla **JSON Schema** con lo que el contrato declara para la respuesta 2xx de esa operación. Busca la operación con el mismo método y ruta en el componente de la prueba o, si no tiene, en los componentes del proyecto. Si el contrato no la declara o no declara un schema, lo dice.

> **Respuestas que cambian.** **Respuesta exacta** sirve cuando las entradas y los datos son fijos. Si la respuesta crece o cambia, usa datos estables o **Solo estructura**.

## 8.3 Lote: la misma petición con varias entradas

![Lote con tres filas y sus resultados](img/22-lote.png)

1. Escribe `{{variables}}` en la petición, por ejemplo `/api/users/{{id}}`.
2. Abre el panel **Lote**. Si cambiaste la petición, pulsa **Actualizar columnas**: hay una columna por variable.
3. Completa las filas con **Agregar fila**, o escribe en **Pegar filas** (una por línea, valores separados por coma, en el orden de las columnas) y pulsa **Cargar filas**.
4. **Ejecutar lote** envía cada fila y muestra su código, su tiempo y su cuerpo. No cuenta ni entra en tu historial.
5. Para conservarlo, escribe **Nombre del flujo**, elige cómo comprobar (exacta, estructura o código) e **Ignorar campos**, y pulsa **Guardar lote como flujo**. Crea en el proyecto activo una prueba por fila, con la respuesta observada como esperada, y un flujo que las reúne.

Solo se puede guardar si todas las filas obtuvieron respuesta. Las filas no se conservan: guárdalas antes de cambiar de pestaña o enviar otra petición.

## 8.4 Estados de una ejecución

| Estado | Significado |
|---|---|
| **Pasó** | Se cumplieron todas las pruebas y extracciones. |
| **Falló** | Hubo respuesta pero algo no se cumplió, o el caso no tiene pruebas. |
| **Error** | No se envió o no hubo respuesta: servicio caído, tiempo agotado (20 segundos por defecto), variable o secreto sin valor, URL inválida o regla de enriquecimiento imposible. |

---

# 9. Casos UI (pruebas de navegador)

Un **caso UI** ejecuta pasos en un navegador real (Chromium) y comprueba la página. Requiere Chromium instalado (`python -m playwright install chromium`). **Casos UI** abre el banco solo con pruebas de navegador (capítulo [6](#cap-6)).

![Prueba UI con sus pasos y el resultado](img/58-casos-ui-workspace.png)

## 9.1 La barra de la prueba

| Control | Función |
|---|---|
| **Prueba UI sin nombre** | El nombre. Obligatorio para guardar. |
| **Ambiente** | Dónde se ejecuta. Obligatorio para ejecutar. |
| **Proto.** y **Dirección a navegar o grabar** | Adónde van **Navegar** y **Grabar**. |
| **Navegar** | Abre una ventana aparte en tu escritorio, solo para mirar. |
| **Grabar** | Abre el navegador con el grabador. Lo que haces se agrega **al final** de los pasos cuando cierras la ventana. |
| **Ejecutar** | Ejecuta la prueba. También **Ctrl+Enter**. |
| Capturas, **Reportar un defecto** y **Guardar** | Como en el capítulo [6](#cap-6). |

Al terminar de grabar, LTW dice cuántos pasos agregó y qué instrucciones no admite, con su línea y motivo. Si la dirección no responde o el protocolo es incorrecto, el aviso dice por qué. La ventana se cierra sola a los 15 minutos.

**Crear caso UI**, en una vista de un componente, empieza una prueba con su nombre y su ruta (capítulo [7](#cap-7)).

## 9.2 Los pasos

![Pasos de una prueba UI](img/59-casos-ui-pasos-cargados.png)

**Agregar paso** crea un paso. Se ejecutan en orden y cada uno tiene:

| Elemento | Descripción |
|---|---|
| **Acción** | Qué hacer (tabla siguiente). |
| **Tipo de locator** | **Etiqueta (label)**, **Texto**, **Rol ARIA**, **data-testid** o **Placeholder**. |
| **Valor del locator** | El texto que identifica el elemento. Con **Rol ARIA**: **Rol** y **Nombre accesible**. |
| **URL o ruta**, **Valor**, **Esperado** | Según la acción. |
| **Iframe CSS (opcional)** | Selector del iframe que contiene el elemento. |
| **Solo el primero que coincida** | Evita el error cuando hay varios. |
| **Subir**, **Bajar**, **Quitar** | Ordenan o quitan el paso. |

| Acción | Qué hace | Campos |
|---|---|---|
| **Ir a URL** | Navega a una ruta del ambiente o a una URL de un host permitido. | URL o ruta |
| **Clic** | Hace clic. | locator |
| **Escribir texto** | Rellena un campo. | locator, valor |
| **Presionar tecla** | Pulsa una tecla (`Enter`, `Tab`…). | locator, valor |
| **Marcar casilla** | Marca una casilla. | locator |
| **Desmarcar casilla** | La desmarca. | locator |
| **Elegir opción** | Elige una opción de una lista. | locator, valor |
| **Esperar visible** | Espera a que aparezca. | locator |
| **Verificar visible** | Comprueba que se vea. | locator |
| **Verificar oculto** | Comprueba que no se vea. | locator |
| **Verificar texto** | El texto contiene lo esperado. | locator, esperado |
| **Verificar valor** | El valor del campo es el esperado. | locator, esperado |
| **Verificar URL contiene** | La URL actual contiene el texto. | esperado |

Los valores admiten `{{variables}}` del ambiente o del flujo y `{{secret:NOMBRE}}`. Las que se calculan solas en una petición API (`{{uuid}}`, `{{now_date}}`…) no valen en un paso UI. Etiqueta, texto, rol y placeholder coinciden por contenido parcial.

> **Verifica contenido, no solo la URL.** Termina con **Verificar visible** o **Verificar texto** sobre algo propio de la página correcta.

> **Hosts permitidos.** Solo se navega al host del ambiente (su URL de la interfaz o, si no hay, su URL base) y a sus hosts de confianza. Lo demás se bloquea.

## 9.3 Opciones

| Opción | Qué hace |
|---|---|
| **Tiempo de espera por paso (ms)** | De 500 a 120 000. Por defecto, 10 000. |
| **Grabar video de la ejecución** | Guarda un video. No disponible con el navegador en vivo ni con la sesión MCP del ambiente. |
| **Capturar pantalla en cada paso** | Una captura tras cada paso, además de la del final. |

## 9.4 Codegen: importar un script

![Importar pasos desde Codegen](img/60-casos-ui-grabador-rail.png)

En la pestaña **Codegen** pega un script de Playwright Codegen en Python y pulsa **Importar pasos**. Se agregan al final. El script **nunca se ejecuta**: se lee como texto.

Se importan: navegar, clic, escribir, presionar tecla, marcar, desmarcar, elegir opción y verificar visible, oculto, texto o valor, con locators por etiqueta, texto, rol, `testid` o placeholder (también el primero o el enésimo, y la coincidencia exacta). Las esperas se omiten. Lo demás se informa y no se importa. Agrega después tus verificaciones de contenido.

## 9.5 El resultado

Abajo ves el estado, el tiempo y cada paso con ✓ o ✗. **Ver detalle y evidencia** abre la captura final, la traza si falló, el video y las capturas por paso (icono de foto junto a cada paso). Cómo se ejecuta —sin ventana, con sesión guardada, en el navegador en vivo o por la extensión— lo decide el ambiente (capítulo [7](#cap-7)).

---

# 10. Flujos, Suites y Conversaciones

| Concepto | Qué es |
|---|---|
| **Flujo** | Pruebas API y UI guardadas que corren **en orden** y se pasan datos. Cada paso puede ir a otro ambiente. |
| **Suite** | Flujos y pruebas API que corren juntos para un solo reporte, sin pasarse datos. |
| **Conversación** | Hablar en vivo con un chatbot o una API conversacional. |

Los flujos y las suites se editan en pestañas del banco (capítulo [6](#cap-6)). Los menús **Flujos** y **Suites** abren sus listas, para ejecutar y administrar.

## 10.1 La lista de flujos

![Lista de flujos](img/40-suites.png)

Cada tarjeta muestra el nombre, su último resultado, la funcionalidad, cuántos casos tiene, los ambientes por los que pasa, la política de fallo, los reintentos, los pasos enriquecidos y quién lo creó.

| Botón | Función |
|---|---|
| **Nuevo flujo** | Abre un flujo en el banco. |
| **Ejecutar todos los Flujos** / **Ejecutar seleccionados** | Uno tras otro. Marca cada tarjeta con su casilla. |
| **Eliminar seleccionados** | Pide confirmación. |
| **Ejecutar** | Ejecuta el flujo. |
| **Ejecutar solo algunos pasos (retest parcial)** | Eliges los pasos. Los demás no se envían; si un paso elegido los necesita, usa su última respuesta registrada. |
| **Ejecutar N veces (datos aleatorios distintos en cada una)** | De 1 a 500. Cada corrida sortea sus datos de nuevo. |
| **Generar N copias con sus Sorteos ya resueltos** | De 1 a 500 flujos nuevos con valores fijos. |
| **Editar** / **Duplicar** | Lo abre en el banco / crea una copia con «(copia)». |
| **Eliminar** | Pide confirmación. No se puede si lo usa una programación o una suite. |

## 10.2 Editar un flujo

![Flujo abierto en el banco](img/42-suite-editor.png)

| Control | Función |
|---|---|
| **Ambiente por defecto** | Donde corren los pasos que no indican otro. Se toma de la primera prueba que agregas. |
| **Política de fallo** | **Continuar tras un fallo** o **Detener al primer fallo** (el resto queda omitido). |
| **Reintentos por paso** | De 0 a 5. |
| **Espera entre reintentos (s)** | De 0 a 300. |
| **Ejecutar** y **Guardar y ejecutar** (y **Guardar** en el riel del inspector, o **Ctrl+S**) | **Ejecutar** usa lo guardado; con cambios pendientes pide guardar. |

### Pasos

Agrega pruebas con **Agregar una prueba** → **Agregar**, o con el **+** del árbol. Cada paso tiene:

| Elemento | Función |
|---|---|
| Nombre de la prueba | Un clic la abre en una pestaña. |
| **Nombre del paso** | Con él lo citan los pasos siguientes. Letras, números, `_` y `-`, hasta 41; único en el flujo. |
| **Ambiente** | El del flujo u otro del proyecto. |
| **Enriquecer** | Reglas para usar datos de pasos anteriores. Solo pasos API. |
| **↑ ↓** y **Quitar** | Ordenan o quitan el paso. |

### Opciones

| Opción | Función |
|---|---|
| **Funcionalidad (opcional)** | La que valida el flujo. |
| **Variables compartidas iniciales** | `{{nombre}}` en todos los pasos. Lo que extrae un paso que pasó se suma para los siguientes. |
| **Consecutivo propio del flujo (opcional)** | `{{seq}}` arranca en ese número y sube uno por paso. |
| **Sorteos** | Una fila al azar de un conjunto de datos por corrida, compartida por todos los pasos: `{{draw:alias.columna}}`. **Agregar sorteo** pide **Nombre del sorteo** y **Conjunto de datos**. |

## 10.3 Enriquecer un paso

![Reglas de enriquecimiento con vista previa](img/43-suite-enriquecer.png)

Agrega o cambia campos de lo que enviará ese paso con datos de pasos anteriores. No cambia la prueba: solo vale en ese flujo. **Agregar regla** crea una regla:

| Parte | Opciones |
|---|---|
| **Acción** | **Asignar / agregar**, **Quitar** o **Combinar objeto**. |
| **Destino** | **Body** (ruta como `$.cliente.id`), **Header**, **Query** o **Ruta** (reemplaza la ruta; solo **Asignar**). |
| **Origen** | **Valor fijo**, **Respuesta de un paso anterior** (paso y ruta; vacía = toda), **Variable** o **Texto con referencias** (`Bearer {{@login:$.token}}`). |

- Un valor tomado de una respuesta conserva su tipo.
- **Asignar** crea los niveles que falten. **Combinar** mezcla un objeto dentro de otro.
- **Quitar regla** la borra.
- **Vista previa** muestra lo que se enviaría con la última respuesta registrada de cada paso anterior, las reglas aplicadas (✓) y los problemas (✗). No envía nada.
- **Listo** cierra el cuadro. Las reglas se guardan con el flujo.

Una regla solo puede usar pasos **anteriores**, y **Asignar** o **Quitar** en el body necesitan un campo (`$.` solo no basta); se valida al guardar. Si al ejecutar falta el dato, el paso termina en **Error** con el motivo y **no se envía nada**.

**Ejemplo.** *Iniciar sesión y crear un pedido con ese token.* Crea las pruebas **Login** y **Crear pedido**, agrégalas a un flujo como `login` y `pedido`, elige en `pedido` el ambiente **Pedidos** y enriquécelo:

1. Asignar **Header** `Authorization` ← texto `Bearer {{@login:$.token}}`.
2. Asignar **Body** `$.name` ← respuesta del paso `login`, ruta `$.user.name`.
3. Asignar **Body** `$.origen` ← valor fijo `web`.

Comprueba con **Vista previa** y pulsa **Guardar y ejecutar**.

## 10.4 Ejecutar y seguir una corrida

Al ejecutar, un cuadro muestra cada paso o miembro a medida que termina. **Cancelar tras el paso en curso** detiene el resto. Al terminar:

![Resultado de un flujo en el banco](img/41-suite-resultado.png)

- En el banco, el resultado queda bajo el editor: estado de cada paso, su ambiente, intentos y error, con **Ver detalle y evidencia**.
- En las listas se abre el detalle. Si ejecutaste varios, un resumen dice cuántos pasaron, con **Ver** en cada uno.

Toda corrida queda en el historial de ejecuciones (capítulo [13](#cap-13)). Para ejecutar flujos a una hora fija, consulta el capítulo [12](#cap-12).

## 10.5 Suites

![Lista de suites](img/48-suites.png)

La lista tiene **Nueva suite**, **Ejecutar todas las Suites**, **Ejecutar seleccionadas** y **Eliminar seleccionadas**. Cada tarjeta muestra su último resultado, cuántos flujos y casos sueltos tiene, su política de fallo y quién la creó, con **Ejecutar**, **Reporte** (**Vista previa**, **HTML**, **PDF**, **Word**, **Markdown**), **Editar** y **Eliminar**.

Al editarla en el banco:

- **Ambiente (para las pruebas sueltas)**: obligatorio si las hay. Los flujos usan sus propios ambientes.
- **Política de fallo**: igual que en un flujo.
- Agrega miembros con **Agregar un flujo o una prueba API** → **Agregar**, o con el **+** del árbol. Ordénalos o quítalos. Una prueba UI entra por medio de un flujo.
- **Ejecutar** y **Guardar y ejecutar**; **Guardar** está en el riel del inspector (o **Ctrl+S**).

La suite pasa si pasan todos sus miembros.

## 10.6 Conversaciones

![Conversación con su panel de parámetros](img/23-chat.png)

Escribes un mensaje y la respuesta del bot aparece como burbuja. Cada turno queda en tu historial y no cuenta. Lo que se conserva como prueba es lo que guardas como flujo.

### Configurarla

Arriba: **Nombre de este chat**, **Plantilla**, **Ambiente**, **Método**, **Proto.** y la dirección. El resto está en el panel **Parámetros**:

| Campo | Función |
|---|---|
| **Headers** | Como en una petición. |
| **Variables** | `{{nombre}}` para el body y los headers. Debajo, las que se calculan solas (un clic las copia) y **Ver / ajustar consecutivos**. |
| **Body base (JSON)** | Lo que no cambia turno a turno. |
| **Ruta del mensaje saliente** | Dónde va tu mensaje en la petición. |
| **Ruta del id de hilo en la petición** y **en la respuesta** | Por dónde viaja el hilo. |
| **Ruta de la respuesta del bot** | Dónde viene el texto. |
| **Ruta de las opciones de respuesta (opcional)** | La lista de botones de respuesta rápida, si el bot los manda. |
| **Historia de usuario / criterios de aceptación** y **O ligar a una Funcionalidad** | Criterio para el veredicto del modelo. |
| **Contexto adicional (opcional)** | **Subir archivo**, u **O cargar por ruta local** y **Cargar**: `.md`, `.txt` o `.csv`, hasta 10 MB. |

Un `.md` o `.txt` se suma a la historia de usuario. Un `.csv` pregunta: **Solo esta exploración** (el modelo lo usa para elegir valores realistas) o **Guardar como Conjunto de datos** (reusable en el proyecto).

**Guardar configuración** guarda la conversación en el proyecto activo y la deja en **Plantilla**, para empezar otras sin repetir nada. Necesita un nombre y las cuatro primeras rutas.

### Conversar

- Escribe y pulsa **Enter** o el botón de enviar. El hilo se actualiza solo; puedes editarlo en **Hilo:**.
- Si el bot manda opciones, aparecen como botones; un clic envía esa opción.
- **Reiniciar conversación** borra los mensajes y el hilo, y conserva la configuración. No pide confirmación.
- **Petición / Respuesta (último turno)**, al pie, muestra el último envío.
- Una conversación guardada se retoma tal como quedó al volver a abrirla.

| Icono de cada respuesta | Función |
|---|---|
| **Guardar este intercambio como caso** | Crea una prueba con ese turno y la agrega al flujo de la conversación. Comprueba el código y que lleguen respuesta e hilo. Ya guardado, muestra ✓. |
| **Ver detalle y evidencia** | El detalle del turno. No está en los turnos de una conversación retomada. |
| **Ver petición/respuesta de este turno** | El JSON enviado y recibido. Igual. |

### Acciones de la conversación

Están siempre a la derecha de las pestañas, y también tras el **+** junto a la caja de escribir:

| Acción | Función |
|---|---|
| **Guardar todo lo pendiente como Flujo** | Guarda los turnos que faltan, encadenados por el hilo, en el flujo de **Nombre del flujo**. |
| **Evidencia de la conversación (todos los turnos)** | Eliges los turnos, pides si quieres el veredicto del modelo y la descargas (**HTML**, **PDF**, **Word**, **Markdown**), la ves en una pestaña o la guardas en tu carpeta. |
| **Reproducir conversación** | Reenvía lo que ya escribiste, hasta el turno que elijas en **Reproducir hasta**. |
| **Retomar un Flujo guardado** | Reenvía los mensajes de un flujo guardado desde una conversación. |
| **Capturar pantalla de la conversación** y **Capturar video** | Como en el capítulo [6](#cap-6). |

Las dos formas de reproducir ofrecen **Usar un hilo nuevo (el bot arranca de cero)** y **Empezar pausado (paso a paso)**. Mientras corren: **Reproducir seguido**, **Pausar**, **Un paso**, **Saltar** (no reenvía ese turno: ya lo respondiste a mano) y **Detener aquí**. Reemplazan lo que hay en pantalla.

## 10.7 Conversaciones con IA

Necesitan un modelo conectado en **Modelos de IA**. Todo es a demanda.

### Veredicto

En el panel **Asistente de IA**, **Pedir veredicto** evalúa la conversación completa y **Analizar hasta aquí** dice si va bien encaminada. El criterio es, por orden: la historia de usuario, la descripción de la funcionalidad ligada o lo que se infiera del nombre y la conversación. **Criterio en uso** dice cuál. El resultado es **Pasa** o **No pasa** con su razonamiento.

### Conversación conducida por IA

**Iniciar conversación conducida por IA**: el modelo escribe tus mensajes.

| Campo | Función |
|---|---|
| **Instrucción inicial** | El objetivo y las preferencias. Obligatoria. |
| **Objetivo de datos a obtener** | Uno por línea. Opcional. |
| **Retomar un Flujo guardado (opcional)** | Primero reenvía sus turnos y luego sigue el modelo. |
| **Máximo de turnos a generar** | De 1 a 50; por defecto, 12. |
| **Usar un hilo nuevo (el bot arranca de cero)** | Si lo quitas, sigue la conversación actual. |
| **Empezar pausado (revisar cada turno antes de mandarlo)** | Si lo quitas, arranca de corrido. |

- **Paso a paso**: el turno sugerido queda en la caja de escribir. Edítalo si quieres y mándalo para seguir.
- **De corrido**: los manda solo. Aun así pausa si el bot ofrece opciones y el modelo no elige ninguna.
- Los botones permiten seguir de corrido, pausar o detener.
- Termina cuando el modelo la da por cumplida, al llegar al máximo o si la detienes. Los turnos sin guardar se guardan solos como flujo.

### Árbol de exploración

![Árbol de exploración con ramas pendientes](img/49-arbol-exploracion.png)

**Ver árbol de exploración** muestra los caminos guardados desde una conversación guardada y, en ámbar, las opciones que el bot ofreció y nadie tomó. **Ejecutar todas las ramificaciones** recorre las pendientes una por una, sin supervisión, y guarda cada una como un flujo propio. Elige **Máximo de ramas a correr ahora** y **Máximo de turnos por rama** (de 1 a 50). Si en una rama el bot ofrece opciones y el modelo no elige ninguna, esa rama termina ahí.

### Háblale al Asistente

Un chat con el modelo, aparte de la conversación con el bot:

- **Pregunta** lo que quieras: responde sin tocar la conversación.
- **Da instrucciones**: se usan en la corrida en curso o quedan listas para la próxima.
- **Pídele que siga**: sugiere un turno para que lo revises, en el hilo actual. Si le pides que la lleve sola, sigue de corrido. Genera hasta 12 turnos. **Mandar ya el turno sugerido** lo envía sin ir a la caja.
- **Captura o video**: un mensaje con «captura» o «screenshot» toma una foto; con «video» o «grabar» empieza o detiene la grabación. Se abren en una pestaña nueva y quedan en el historial de ejecuciones.
- **Subir archivo**: igual que en **Parámetros**.

El menú **⋮** controla lo que recuerda: **Recordar esta conversación** (apagado por defecto), **Compactar** (deja los últimos 20 turnos) y **Borrar** (pide confirmación).
