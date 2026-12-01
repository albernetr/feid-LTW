# Guía de desarrollo

## Entorno

```bat
scripts\install.bat
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest -q
```

Cada prueba usa su carpeta de datos y un almacén de secretos en memoria (`tests/conftest.py`); nunca tocan tus datos ni el Administrador de credenciales.

## Estructura de pruebas

| Carpeta | Cubre |
|---|---|
| `tests/architecture` | las reglas de dependencia y que el producto se importa solo |
| `tests/unit` | dominio y casos de uso |
| `tests/integration` | las capacidades sobre una instalación de verdad: ejecución, exploración, documentos, instalación |
| `tests/contract` | el protocolo de agentes: línea de comandos y API |
| `tests/e2e` | Chromium real, el conductor MCP y la aplicación con un navegador simulado (todas las páginas) |
| `tests/test_release.py` | el paquete que se entrega y que el manual coincide con el producto |

`sample_app/` es un servidor local (`python -m sample_app.server`) con API (`/health`, `/api/login`, `/api/items`) y UI (`/login`, `/clientes`). `scripts/seed_demo.py` crea un proyecto de demostración contra él (con `FEID_QUALITY_HOME` apuntando a una carpeta vacía).

## Manual de usuario

Las fuentes están en `docs/manual/src/*.md` y las capturas en `docs/manual/img/`. Para regenerar `MANUAL_DE_USUARIO.md`, el HTML autocontenido y el PDF: `python scripts/build_manual.py` (`--no-pdf` omite el PDF). `tests/test_release.py` falla si el manual cita una imagen o enlace inexistente, o si deja de mencionar una aserción, acción UI, pantalla o variable de entorno que existe en el código: al añadir una función, documenta y regenera.

## Añadir algo

- **Una operación**: una `Capability` en `capabilities/catalog/` (contrato, efecto y qué hace llamando a fachadas), y su línea en `docs/architecture/capability-registry.md`.
- **Una pantalla**: un módulo en `entrypoints/web/<contexto>/` con `register()`, que se llama desde `entrypoints/web/routes.py`; solo llama a capacidades y compone piezas del `design_system`.
- **Una aserción**: `materialization/domain/assertions` (etiqueta y campos) y `execution/domain/evaluation` (cómo se evalúa).
- **Una acción de navegador**: `materialization/domain/ui_steps` y los dos conductores de `execution/infrastructure` (`playwright_driver`, `mcp_driver`).
- **Una tabla o columna**: en las tablas del módulo, y una migración en `platform/persistence/migrations/versions`.
- **Un módulo**: su carpeta, y `python tools/architecture/generate_import_contracts.py --write`.

## Convenciones

- Mensajes al usuario en español; errores de negocio como `InvalidValue`, `NotFound`, `PreconditionFailed`….
- Nada que escriba secretos en la base, logs o exportaciones.
- Cualquier cambio de formato del ZIP exige subir `schema_version`.

## Empaquetado

`scripts\build_exe.bat` (PyInstaller vía `nicegui-pack`). Si PyInstaller se queja del paquete `pathlib`, desinstálalo del entorno (`pip uninstall pathlib`) o compila en un venv limpio. `python scripts/make_release.py 1.0.0` genera el ZIP distribuible en `dist/`.
