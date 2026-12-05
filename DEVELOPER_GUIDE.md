# Guía de desarrollo

## Entorno

```bat
scripts\install.bat
.venv\Scripts\activate
pip install -r requirements-dev.txt
python run.py
```

`install.bat` crea `.venv`, instala `requirements.txt` y Chromium de Playwright. Se requiere Python 3.11 o superior. `python run.py --help` lista los modos de la línea de comandos: la aplicación web, el scheduler (`--scheduler`), el protocolo de agentes (`--run`, `--validate`, `--schema`), el reporte de estatus, la exploración de contratos, la base de datos (`--check-storage`, `--prepare-storage`) y el reinicio (`--reset-workspace`).

Los datos de una instalación van en la carpeta que da `FEID_QUALITY_HOME`; si no está definida, en `data/` junto al programa (la raíz del repo al correr desde el código; junto al ejecutable en `dist/`), que se crea si no existe. Solo si esa carpeta no se puede escribir se usa la del usuario (`%LOCALAPPDATA%\FEID Quality`). Para probar sin tocar tus datos, apunta `FEID_QUALITY_HOME` a una carpeta vacía.

## Cómo está hecho

Monolito modular, con un hexágono por módulo y una sola puerta a la lógica de negocio. El diseño completo está en [ARCHITECTURE.md](ARCHITECTURE.md) y en [docs/architecture/](docs/architecture/) (empieza por `source-structure.md`).

| Carpeta (`src/feid_quality/`) | Qué hay |
|---|---|
| `modules/<contexto>/` | El negocio: `domain` (puro), `application` (casos de uso), `infrastructure` (tablas, repositorios, adaptadores) y `api.py`, la única fachada que ven los demás. Contextos: `projects`, `requirements`, `test_design`, `materialization`, `execution`, `exploration`, `test_items`, `representation`, `defects`, `governance`, `traceability`. |
| `capabilities/` | El catálogo de operaciones (`catalog/`) y el `pipeline` por el que pasa cada llamada: permiso, autonomía, contrato (Pydantic), una transacción, versiones, auditoría y eventos. |
| `entrypoints/` | Las puertas: `web` (NiceGUI), `cli`, `http_api` y `agents` (protocolo de agentes), `worker` (corridas). Solo llaman capacidades. |
| `platform/` | Lo técnico compartido: persistencia y migraciones, configuración, archivos, HTTP, secretos, modelos de IA, gestores (Jira/Azure DevOps). |
| `shared_kernel/` | Lo mínimo común: errores, tipos de artefacto, efectos. |
| `bootstrap/` | El arranque: instalación, runtime, actores, scheduler y servidor web. |

Las reglas de dependencia las hacen cumplir 32 contratos de import-linter, generados por `tools/architecture/generate_import_contracts.py` y guardados en `pyproject.toml`:

```bat
lint-imports
```

## Pruebas

```bat
python -m pytest -q
```

Cada prueba usa su propia carpeta de datos y un almacén de secretos en memoria (`tests/conftest.py`): nunca toca tus datos ni el Administrador de credenciales. La batería completa tarda unos 3 minutos.

| Carpeta | Cubre |
|---|---|
| `tests/architecture` | Los contratos de importación y que el producto se importa solo. |
| `tests/unit` | Dominio, casos de uso y capacidades, por contexto. |
| `tests/integration` | Las capacidades sobre una instalación de verdad: ejecución, exploración, documentos, instalación. |
| `tests/contract` | El protocolo de agentes: línea de comandos y API local. |
| `tests/e2e` | Chromium real, el conductor MCP y la aplicación con un navegador simulado. |
| `tests/test_release.py` | El paquete que se entrega y que el manual coincide con el producto. |

`sample_app/` es un servidor local (`python sample_app/server.py [puerto]`) con API (`/health`, `/api/login`, `/api/users/{id}`, `/api/items`) y UI (`/login`, `/clientes`). `scripts/seed_demo.py` crea un proyecto de demostración contra él.

## Manual de usuario

Las fuentes están en `docs/manual/src/*.md` y las capturas en `docs/manual/img/`. `python scripts/build_manual.py` regenera `MANUAL_DE_USUARIO.md`, el HTML autocontenido y el PDF (`--no-pdf` omite el PDF). `tests/test_release.py` falla si el manual cita una imagen o un enlace inexistente, o si deja de mencionar una aserción, una acción UI, una pantalla o una variable de entorno que existe en el código: al añadir una función, documéntala y regenera.

## Añadir algo

- **Una operación**: una `Capability` en `capabilities/catalog/` (contrato de entrada y salida, efecto, y lo que hace llamando a las fachadas `api.py`), y su línea en `docs/architecture/capability-registry.md`.
- **Una pantalla**: un módulo en `entrypoints/web/<contexto>/` con `register()`, llamado desde `entrypoints/web/routes.py`. Solo llama capacidades (`session.invoke`) y compone piezas de `design_system`.
- **Una aserción**: `modules/materialization/domain/assertions.py` (etiqueta, campos y validación) y `modules/execution/domain/evaluation.py` (cómo se evalúa).
- **Una acción de navegador**: `modules/materialization/domain/ui_steps.py` y los dos conductores de `modules/execution/infrastructure` (`playwright_driver.py`, `mcp_driver.py`).
- **Una tabla o columna**: en `infrastructure/persistence/tables.py` del módulo, y una migración en `platform/persistence/migrations/versions/` (la prueba de esquema compara las dos).
- **Un módulo**: su carpeta en `modules/`, y `python tools/architecture/generate_import_contracts.py --write`.

## Convenciones

- Identificadores y comentarios del código en inglés; textos para el usuario y documentación en español, tratando de «tú».
- Errores de negocio como `InvalidValue`, `NotFound`, `PreconditionFailed` o `Conflict` (`shared_kernel/errors.py`); el pipeline los traduce a códigos.
- Nada escribe secretos en la base, los logs ni las exportaciones: se guardan por nombre (`{{secret:NOMBRE}}`).
- Los formatos que salen del producto llevan versión (`ltw.spec/1`, `ltw.report/1`, `ltw.failure/1`, `ltw.spec_bundle/1`, `ltw.package/1`, `ltw.evidence/1`): un cambio incompatible sube el número; añadir campos no.
- La versión del producto está solo en `pyproject.toml`; el protocolo de agentes, el manual y `make_release.py` la leen de ahí.

## Empaquetado

`scripts\build_exe.bat` arma el ejecutable con PyInstaller (vía `nicegui-pack`) e incluye las migraciones. Si PyInstaller se queja del paquete `pathlib`, desinstálalo del entorno (`pip uninstall pathlib`) o compila en un venv limpio. El ejecutable no incluye Chromium: en el equipo destino hace falta `python -m playwright install chromium`.

`python scripts/make_release.py [versión]` genera el ZIP distribuible en `dist/`, sin cachés, bases, evidencias ni credenciales; sin versión usa la de `pyproject.toml`.
