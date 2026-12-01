# Arquitectura

Un monolito modular con puertos y adaptadores. El diseño y sus decisiones están en [docs/architecture](docs/architecture/README.md); aquí, lo necesario para orientarse.

```
run.py ─► bootstrap/main ─┬─► (sin comando)  bootstrap/web ─► entrypoints/web   la aplicación (NiceGUI, 127.0.0.1)
                          ├─► --scheduler    entrypoints/worker                 el programador
                          └─► comandos       entrypoints/cli                    agentes, reportes, base de datos
        /agent/v1/… ─────────► entrypoints/http_api
                                     │
                                     ▼
                          capabilities        cada operación: contrato, permiso, política, auditoría
                                     │
                                     ▼
                          modules/<módulo>    domain ◄ application ◄ infrastructure, tras su fachada api.py
                                     │
                                     ▼
                          platform            persistencia, secretos, modelos, MCP, archivos (no conoce ningún módulo)
```

| Regla | |
|---|---|
| Una sola puerta | Pantallas, línea de comandos, API y agentes llaman a capacidades; ninguna llega a un módulo. |
| Un módulo se usa por su fachada | Nadie importa su dominio, su aplicación ni sus tablas. |
| El dominio es puro | Sin base de datos, red ni marco web. |
| Solo `bootstrap` conoce todo | Une cada puerto con su adaptador. |

Se comprueban solas: 32 contratos de `import-linter` en `pyproject.toml`, generados por `tools/architecture/generate_import_contracts.py`.

- **Datos**: SQLite local o Azure SQL, con migraciones de Alembic. La base guarda **nombres** de secretos; sus valores están en el almacén del sistema.
- **Quién actúa**: toda llamada lleva un actor. Lo destructivo y lo que aprueba lo decide una persona.
- **Ejecución**: un motor HTTP y uno de navegador; lo que se prueba sin guardar es exploración y no cuenta.
- **Red**: la aplicación escucha solo en este equipo.
