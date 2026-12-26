# ADR-0003 — Stack tecnológico con conectividad opcional

| | |
|---|---|
| **Estado** | `ACCEPTED` (2026-11-26, aprobado por el propietario) |
| **Fecha** | 2026-11-26 |
| **Relacionado** | [technology-stack.md](../technology-stack.md) · ADR-0002 · P9, P12 |

## Contexto
La solución debe operar igual en entornos cerrados y abiertos, con conectividad autorizada por servicio (§2.2 del documento rector): p. ej. Foundry permitido y Azure SQL prohibido. La v1 usa NiceGUI, httpx, Playwright, keyring y python-tds, y tiene dos dependencias de red: una CDN para `html2canvas-pro` y un instalador que descarga de PyPI y de Playwright.

## Problema
¿Qué tecnologías usar en cada capa de la arquitectura aprobada sin depender de la red y sin multiplicar piezas?

## Alternativas
Las de cada capa, en `technology-stack.md`. Las decisivas: interfaz (NiceGUI frente a una SPA, Reflex o Streamlit) y persistencia (SQL a mano frente a SQLAlchemy Core + Alembic).

## Decisión
Conservar la base actual (NiceGUI/FastAPI, httpx + truststore, Playwright, keyring, python-tds, python-docx). Agregar Pydantic v2 para los contratos, SQLAlchemy Core + Alembic para la persistencia y un bus de eventos en proceso con *outbox*. Todo servicio externo entra como conector opcional con su alternativa local. Distribución por `pip` con conexión o por wheelhouse sin ella. Python mínimo 3.11, probado en 3.11–3.14 (Q-019).

## Justificación
Casi todo el stack ya funciona y es compatible con un entorno cerrado. Los tres agregados resuelven brechas reales (contratos para agentes, migraciones versionadas en dos motores, trazabilidad por eventos) sin introducir servicios externos.

## Consecuencias
- Eliminar la CDN de `html2canvas-pro` y reemplazar el instalador actual.
- La interfaz queda acotada a `entrypoints/web/`, por si algún día hubiera que reemplazarla.

## Riesgos
- Integración de SQLAlchemy con `python-tds` (Q-020). *Alternativa:* adaptador SQL propio solo para SQL Server.
- Límite de usuarios simultáneos de NiceGUI. Aceptable para uso local o de equipo.

## Condiciones de revisión
Si aparece un requisito de interfaz que NiceGUI no puede cubrir, o un despliegue multiusuario a gran escala.
