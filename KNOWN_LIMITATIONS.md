# Limitaciones conocidas

> Qué tan maduro está cada sección (estable / beta / experimental), con el aviso de responsabilidad completo: [README.md](README.md#qué-tan-maduro-está-cada-parte).

## Seguridad y alcance
- **Cuentas sin roles**: se entra con correo y contraseña o con el usuario de Windows, pero todas las cuentas tienen el mismo acceso. La interfaz escucha solo en `127.0.0.1`; no la expongas a la red.
- Los ambientes pueden apuntar a hosts internos (por diseño). Ejecuta solo contra sistemas autorizados.
- La redacción de secretos elimina los **valores registrados** (almacén del sistema, variables de entorno de autenticación) y los headers sensibles conocidos. Un dato sensible que el servidor devuelva en el cuerpo y que no sea un secreto registrado (p. ej. el token de una respuesta de login) se guarda en el historial. Trata el historial como restringido y usa la retención.
- Los valores escritos como texto literal en pasos UI (sin `{{secret:…}}`) quedan en la prueba y en el historial.
- El bloqueo de hosts de las pruebas UI corta las **navegaciones** a otros hosts; no es un sandbox: imágenes y scripts de otros hosts siguen cargándose.
- En Linux sin servicio de secretos (Secret Service/KWallet), `keyring` puede fallar; se usa la variable de entorno del mismo nombre.
- **Renovación de token en modo comando** (experimental): el ambiente ejecuta, sin supervisión y en este equipo, el comando que escribiste, también desde el scheduler. Úsalo solo con scripts o CLIs de confianza. El modo **Petición HTTP** no ejecuta nada local.

## Protocolo para agentes
- El diagnóstico de un fallo es **heurístico** (por código HTTP, forma de la respuesta y tipo de error): orienta, no decide. `where_to_look` solo contiene los `code_hints` de la spec, el contrato OpenAPI importado y los cambios observados; la herramienta **no lee tu código**.
- `ltw.spec/1` describe casos API (método y ruta), no pruebas UI ni conversaciones, y no importa Postman ni OpenAPI: eso lo hace el agente al escribir la spec.
- `POST /agent/v1/run` guarda en el proyecto de la spec; para no dejar rastro, usa la línea de comandos sin `--persist`.
- El token de la API local se guarda en la base de la instalación: con una base compartida, quien tenga acceso a ella lo ve. Regéneralo desde **Banco de trabajo → Agente**, o fíjalo con `LTW_AGENT_TOKEN` (entonces solo se cambia en esa variable).
- La API solo acepta llamadas cuya IP de origen **y** cuyo header `Host` sean locales (esto último bloquea el acceso estilo DNS-rebinding desde un navegador). No la publiques por un proxy, túnel o contenedor que reescriba la IP de origen.
- Rechaza (413) un cuerpo de más de 5 MB y bloquea (429) una dirección tras 10 tokens incorrectos en 60 segundos.

## Banco de trabajo
- **Importar** Postman (v2.x), Bruno (carpeta en zip), Insomnia (exportación v4) y HAR: los scripts de Postman y Bruno **no se importan** (las aserciones se escriben en «Pruebas»), ni los flujos ni los mocks; una autenticación o un cuerpo que LTW no soporta queda vacío y la importación lo avisa; hay un máximo de peticiones por importación. Lo importado va a Colecciones, nunca crea componentes. Al **exportar** a Postman y Bruno, las aserciones se traducen a scripts de chai; las reglas sin equivalente allí no se exportan, y se avisa.
- **Cookies**: viven en la memoria del proceso, por persona, y se pierden al cerrar la aplicación; solo las usa el banco (no flujos, suites ni programaciones).
- **Certificado de cliente**: el almacén de Windows rechaza valores de unos 3 KB, así que el secreto es la **ruta** al `.pem`/`.pfx`/`.p12` (o el PEM en una variable de entorno), no el contenido. Proxy y certificado valen para peticiones API, no para pruebas UI.
- **Archivos adjuntos** (multipart): se guardan en la base, con un límite por archivo y por proyecto configurable (5 y 20 MB por omisión). Quitar un archivo de una prueba no lo borra: queda hasta borrar el proyecto.
- Las carpetas de una colección se ordenan por nombre. La documentación de una prueba no viaja en su evidencia de ejecución.
- **Tema oscuro**: las pantallas del banco, historias y ajustes están adaptadas; los documentos exportados (PDF, Word, HTML) siempre salen con el aspecto claro.
- Sin ejecución de colecciones con un «runner» como el de Postman: para eso están los flujos y suites.
- **Asistente del banco** (✦): el modelo nunca ejecuta nada: propone, y **enviar**, **importar un contrato** y **dejar la petición en una colección** piden tu confirmación cada vez. Guardar la prueba como prueba del proyecto no es algo que pueda hacer. Lo que sale al modelo es la vista previa que ves (sin secretos ni `Set-Cookie`); un modelo de la nube solo si el proyecto lo autoriza. Su conversación se guarda solo para una **prueba guardada** (una por persona y por prueba, no por fallo); una pestaña sin guardar vive solo en la ventana. La calidad de lo que propone depende del modelo que conectes.
- De cada respuesta se guardan hasta 50 000 caracteres (en el historial del banco y en el de ejecuciones). Las aserciones se evalúan con la respuesta completa y la pantalla avisa del corte. El historial guarda también el cuerpo enviado: usa datos de preproducción.
- El visor de respuestas muestra hasta 200 000 caracteres; el editor JSON no autocompleta.
- Se conservan los últimos 300 registros del historial de cada tipo por proyecto (los marcados con estrella no se borran).
- Una ejecución que **cuenta** corre en un ambiente del proyecto de la prueba; en uno de otro proyecto es exploración.
- Las capturas y el video de pantalla usan html2canvas, que viene dentro de la aplicación: funcionan sin conexión. El video es una sucesión de fotos, no una grabación fluida.

## Observador de interfaces
- Solo JSON: lo que no es JSON se cuenta pero no se analiza; no hay WebSockets ni streaming.
- El tap escucha solo en `127.0.0.1`, habla HTTP simple con quien llama (no termina TLS; hacia el destino sí puede usar https), atiende una petición por conexión y rechaza (413) cuerpos de más de 5 MB. Se detiene al cerrar la aplicación.
- Cada llamada que pasa por un tap escribe en la base: no es para carga alta.
- **Mocks**: escuchan solo en `127.0.0.1`, hablan HTTP simple (sin TLS), atienden una petición por conexión y rechazan (413) cuerpos de más de 5 MB. Se detienen al cerrar la aplicación y **no arrancan solos**; los contadores de los escenarios también viven en memoria. Responden solo por las operaciones del contrato del componente (otra ruta, `404`) y casan por método y ruta. Lo observado se sirve con los valores sensibles tapados (`***`). Las plantillas valen solo en el cuerpo de un paso de escenario (no en lo fijado ni en lo observado), no hay condicionales ni estado compartido entre llamadas, y un mock no recibe `Authorization` ni `Cookie`. No es para carga alta, ni lo incluye el protocolo para agentes.
- El enmascarado se basa en nombres de campo; un dato sensible con un nombre no previsto quedaría en ejemplos y muestras. Úsalo en preproducción.
- Lo «obligatorio» y los cambios se infieren de lo observado: un campo que aún no apareció no se conoce, y un cambio de comportamiento que no altera la forma del JSON no se detecta (para eso están las pruebas de regresión).
- Las interfaces se identifican por el nombre del componente: un tap y el historial solo se unen si usan el mismo nombre.

## Reiniciar, eliminar y deshabilitar
- **Reiniciar el workspace** borra toda la base y, salvo que marques **Conservar evidencias**, las evidencias; no se puede deshacer ni hay papelera. Con una base compartida (Azure SQL) la borra para todo el equipo. No toca los secretos del Administrador de credenciales. Por línea de comandos (`python run.py --reset-workspace --yes`) actúa sobre la instalación que resuelva `FEID_QUALITY_HOME` en ese momento: cierra antes el scheduler y la interfaz.
- **Eliminar un proyecto con su contenido** es irreversible: se lleva su historial, sus ambientes, taps, interfaces observadas, conversaciones y su historial del banco. Exporta antes si quieres conservar algo.
- **Deshabilitar un proyecto** solo impide elegirlo como activo; sus programaciones no se disparan mientras está deshabilitado, pero lo que ya está corriendo termina.
- No se elimina una prueba que usa un flujo o una suite, ni un flujo que usa una programación o una suite: hay que quitarlos de ahí antes.

## Componentes
- Sin contrato no hay exploración automática; sí se pueden agregar operaciones a mano, con **Crear caso** para cada una, y se conservan al importar el contrato después.
- Para cambiar lo que declara un contrato importado hay que reimportarlo (con el catálogo de contrato vacío).
- «Frontend» es informativo (inventario y filtros); no conecta el componente con las pruebas UI.

## Base de datos compartida
- Una carpeta compartida con SQLite depende de que el sistema de archivos respete los bloqueos (en red se evita el modo WAL); algunos NAS no lo hacen bien. Para un equipo, usa Azure SQL (**Configuraciones → Base de datos**).
- La detección de conflictos («Otra persona cambió…») cubre lo que se edita en el banco (pruebas, flujos, suites, elementos de colección) y las conversaciones; el resto de las pantallas guarda «el último gana».
- Las reglas de enriquecimiento de un flujo se aplican a los pasos API; un paso UI recibe las variables del flujo, pero no reglas de enriquecimiento.

## Sitios de terceros
- **Google bloquea la automatización**: una búsqueda en `google.com` devuelve su página de «tráfico inusual». La herramienta no intenta evadir esas verificaciones; para probar, usa sitios propios o autorizados. El modo de sesión **Extensión de Chrome (MCP)** ayuda (el sitio ve tu navegador habitual), pero no lo garantiza.
- Una prueba UI solo navega dentro del host de su ambiente; dos sitios distintos requieren dos pruebas o dos ambientes. En modo MCP el corte se detecta después de navegar, leyendo la URL a la que se llegó.
- **Cuidado con aserciones débiles**: verificar la URL no prueba que la página cargó (cambia antes, y también en páginas de bloqueo). Espera un elemento del contenido y, si aplica, verifica que *no* aparece un mensaje de error.

## Funcionalidad
- La autenticación de un ambiente o de una petición es Bearer, API Key, Basic u OAuth2 (client credentials y password); no hay OAuth2 con navegador (authorization code), AWS Signature, Digest ni NTLM. El token OAuth2 se obtiene al ejecutar y vive solo en memoria.
- Las pruebas de una suite y los pasos de un flujo corren uno tras otro, no en paralelo.
- **Exploración automática de un contrato**: solo lecturas (GET). Empareja identificadores con parámetros de ruta por **nombre** (`dataset_id` ↔ un listado `datasets`), así que puede probar con un identificador del formato equivocado y mostrar un «400» que no es un hallazgo. Si el servicio pide token, pásalo con `--header` (línea de comandos) o con la cabecera de la pantalla.
- JSONPath es un subconjunto: `$.a.b[0]['k'][*]`, siempre con `$` y el índice entre corchetes; sin filtros `?()` ni recursión `..`.
- **Codegen** convierte solo locators directos (`get_by_label/text/role/test_id/placeholder`, con `.first` o `.nth`), las acciones de clic, escribir, teclas, marcar y elegir, y las verificaciones `expect` de visible, oculto, texto y valor. El resto (selectores CSS, `dblclick`, `hover`, `evaluate`, esperas…) se **reporta** para recrearlo a mano; el script nunca se ejecuta.
- Pruebas UI en modo **Extensión de Chrome (MCP)**: necesita Node.js (`npx`) y, una vez, la extensión «Playwright Extension» del navegador; nada de eso se instala solo.
- Los contratos OpenAPI con `$ref` externos se rechazan; los recursivos se aceptan cortando donde se repiten, y ahí la validación contra el contrato es más permisiva.
- Las corridas de flujos y suites avanzan en un hilo de la aplicación: cerrar la pestaña no las detiene, cerrar la aplicación sí, y la corrida queda «en curso» en el historial hasta cancelarla. Cancelar espera a que termine el paso en curso.
- El scheduler no es un servicio de Windows: hay que mantener `scripts\scheduler.bat` abierto (o crear una tarea programada). Evalúa cada programación perdida una vez al arrancar, según su política, sin recuperar todas las ocurrencias intermedias. Si murió sin liberar su candado, otro puede tomarlo 120 segundos después del último latido.

## Plataformas y entrega
- Alcance actual: **Windows con Python 3.11 o superior**. Probado en Windows 11 con Python 3.13; Linux y macOS no se han validado.
- Los datos van en `FEID_QUALITY_HOME`; si no está definida, en `data/` junto al programa (se crea sola); solo si esa carpeta no se puede escribir, en `%LOCALAPPDATA%\FEID Quality`. Los secretos **no** viajan con los datos: están en el Administrador de credenciales de cada equipo.
- El ejecutable de PyInstaller no incluye Chromium: las pruebas UI necesitan `python -m playwright install chromium` en el equipo destino.
- Requiere NiceGUI 3.x.
- Azure SQL necesita `pyOpenSSL` 24.x (la 25 rompe `python-tds`); está fijado en `requirements.txt`.
