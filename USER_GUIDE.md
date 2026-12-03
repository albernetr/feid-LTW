# Guía de usuario

> Esta es la guía resumida. El **manual completo** (con capturas, recetas por perfil, referencia y solución de problemas) es [MANUAL_DE_USUARIO.md](MANUAL_DE_USUARIO.md); se regenera con `python scripts/build_manual.py` a partir de [docs/manual/src/](docs/manual/src/), que también produce el HTML y el PDF.

## Arrancar

1. `scripts\install.bat` (una vez) y `scripts\run.bat`. La aplicación se abre en `http://127.0.0.1:8080`.
2. La primera vez creas tu cuenta, con contraseña o con tu usuario de Windows; las siguientes, entras con ella. Todas las cuentas tienen el mismo acceso.
3. Elige o crea un **proyecto** en el selector del encabezado: casi todo pertenece al proyecto activo.

## Orden recomendado

1. **Proyecto → Ambientes**: dónde se prueba (URL base, autenticación y variables). Los valores sensibles van al almacén del sistema y se citan como `{{secret:NOMBRE}}`.
2. **Proyecto → Componentes**: las piezas de la solución. Importa su contrato OpenAPI (URL, página de Swagger, GitHub o archivo) o agrega endpoints a mano; lo agregado a mano se conserva si después importas el contrato.
3. **Banco de trabajo**: explora y guarda pruebas; compón flujos y suites.
4. **Automatización → Programaciones**: ejecútalas solas, con el scheduler abierto (`scripts\scheduler.bat`).
5. **Automatización → Observador**: vigila el tráfico real y los cambios sin aviso.

Para explorar no necesitas nada de eso: abre el **Banco de trabajo**, escribe una URL y envíala. Guardar sí pide un proyecto activo.

## La regla: qué cuenta

| Lo que ejecutas | Resultado |
|---|---|
| Una prueba guardada **sin cambios**, en un ambiente de su proyecto | Una **ejecución**: queda en **Resultados → Historial** y cuenta para cobertura, reportes y defectos. |
| Un borrador, una prueba con cambios, algo del historial o de una colección | **Exploración**: queda solo en tu historial del banco. |
| Un flujo o una suite | Siempre cuenta; por eso se guardan antes de ejecutarse. |

Cambiar solo el **ambiente** de una prueba guardada no es un cambio: la prueba corre ahí y cuenta.

## Banco de trabajo

Una pantalla con pestañas: peticiones API, pruebas UI, conversaciones, flujos y suites. **Casos API**, **Casos UI** y **Conversaciones** del menú abren el mismo banco con un solo tipo.

- **Izquierda**: las pruebas del proyecto (por componente), las **colecciones** y tu **historial**.
- **Centro**: la petición (ambiente, método, URL, **Enviar** o **Ctrl+Enter**) con las pestañas **Params**, **Headers**, **Body**, **Pruebas**, **Variables** y **Ajustes** (tiempo de espera), y la respuesta (**Cuerpo**, **Headers**, **Pruebas**, **Diff**).
- **Derecha, el inspector**: **Detalles** (guardar, eliminar), **Vínculos**, **Lote** (la misma petición con varias entradas), **Agente** y **Asistente IA**.
- **Pruebas**: aserciones con su resultado al lado, **Generar pruebas** desde la respuesta y **Agregar validación del contrato** (el JSON Schema que declara el contrato del componente).
- **Variables**: las de la petición y las **extracciones** para encadenar en un flujo: de un JSONPath del cuerpo, de un header, del código HTTP o con una expresión regular.

## Pruebas UI

Pasos en un navegador real: ir a URL, clic, escribir, teclas, marcar, elegir opción, esperar y verificar (visible, oculto, texto, valor, URL). Los elementos se ubican por etiqueta, texto, rol, `data-testid` o placeholder. **Codegen** importa un script de Playwright grabado y avisa de las líneas que no puede convertir. Una prueba solo navega dentro del host de su ambiente.

## Flujos y suites

- **Flujo**: pruebas guardadas en orden. Cada paso puede ir a otro ambiente y **enriquecer** su petición con datos de pasos anteriores (acciones asignar, quitar o combinar; destino body, header, query o ruta; origen fijo, de un paso, de una variable o un texto con `{{@paso:$.ruta}}`). Una regla solo mira pasos anteriores; si falta el dato, el paso termina en error **sin enviar nada**. **Vista previa** muestra lo que se enviaría.
- **Suite**: flujos y pruebas API que corren juntos para un solo resultado, sin encadenarse.
- Un flujo admite política ante fallos, reintentos, sorteos de conjuntos de datos y consecutivos propios.

## Conversaciones

Una charla con un chatbot o API conversacional, turno a turno: se mapea dónde va el mensaje y dónde viene la respuesta, se retoma, se guarda como flujo y puede evaluarla un modelo de IA.

## Especificación

**Historias de usuario** con sus criterios de aceptación (texto o Gherkin, con un resumen opcional) y **Casos de prueba** (precondiciones, pasos y resultado esperado), que implementa una prueba o un flujo. Los reportes y el visor usan las plantillas de salida y los diseños visuales del **Diseñador de plantillas**.

## Resultados

- **Historial**: cada ejecución con su detalle, su evidencia (HTML, PDF, Word o Markdown, con las capturas dentro) y, si falló, el **Brief para agente**.
- **Defectos**: se reportan desde un fallo con su evidencia, siguen un ciclo de vida y se entregan a Jira o Azure DevOps. El prefijo del código se elige en el proyecto, en **Identificadores**.
- **Resumen** y `python run.py --status-report`: el estado del proyecto.
- **Importar / Exportar**: paquetes sin secretos; al importar se ve una vista previa y la escritura es todo o nada.

## Observador

Aprende, solo de JSON, la forma real de las llamadas entre componentes: con un **tap** (un proxy local que reenvía sin modificar) o del **historial** de ejecuciones. Detecta campos nuevos, tipos distintos, requeridos ausentes y códigos nuevos respecto a una línea base, y compara lo observado con el contrato.

## Variables y secretos

- `{{nombre}}` en URL, headers, query, body y pasos UI: de la petición, del ambiente o del flujo.
- `{{secret:NOMBRE}}` toma el valor del almacén seguro, o de una variable de entorno con ese nombre.
- `{{now_date}}`, `{{now_time}}`, `{{now_iso}}`, `{{now_epoch}}` (hora local del equipo), `{{uuid}}`, `{{seq}}`, `{{seq:nombre}}` y `{{random:conjunto.columna}}` se calculan solos.
- Si queda una variable sin valor, la petición **no se envía** y el error dice cuáles faltan.
- Las rutas JSON empiezan con `$` y el índice va entre corchetes: `$.items[0].id`.

## Trabajar con agentes

Un agente entrega casos en `ltw.spec/1` y recibe los fallos como `ltw.failure/1`, por la línea de comandos (`python run.py --run spec.json`), la API local (`/agent/v1/...`, con token) o el panel **Agente** del banco. Detalle en [AGENTS.md](AGENTS.md).

## Trabajo en equipo

Cada persona entra con su cuenta. Para compartir datos: una carpeta compartida (`FEID_QUALITY_HOME`) para pocas personas, o una base **Azure SQL** (**Configuraciones → Base de datos**) para el equipo. Si dos personas cambian lo mismo, la segunda en guardar recibe un aviso y no sobrescribe.

Límites conocidos: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).
