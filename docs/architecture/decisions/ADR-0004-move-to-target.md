# ADR-0004 — Mover al destino definitivo; lo nuevo nunca depende de la v1

| | |
|---|---|
| **Estado** | `ACCEPTED` (2026-11-26, decisión del propietario) — reemplaza la propuesta inicial «encapsular primero». Cumplida el 2026-12-01 (CR-30) |
| **Fecha** | 2026-11-26 |
| **Relacionado** | [roadmap.md](../roadmap.md) · ADR-0001 · ADR-0002 |

## Contexto
El propietario necesita reestructurar sobre bases sólidas y reutilizar rápido lo que la v1 ya resuelve. Ya tuvo una mala experiencia reutilizando código nuevo que apuntaba a lo existente: la dependencia hacia lo viejo se vuelve permanente y no se puede retirar.

## Problema
¿Cómo reutilizar la v1 sin que el código nuevo quede atado a ella?

## Alternativas
1. Diseñar todo y luego implementar (cascada).
2. Refactorizar la v1 en su lugar.
3. Puerta única que delega en la v1 mediante un adaptador (*branch by abstraction*). **Rechazada por el propietario**: lo nuevo dependería de lo viejo.
4. **Mover cada pieza a su lugar definitivo, adaptada al deber ser**, de forma que retirar la v1 sea borrar sus carpetas sin romper nada.

## Decisión
Alternativa 4, con estas reglas:

| Regla | |
|---|---|
| M1 | `src/feid_quality/` **nunca importa** `app/` ni lee sus tablas en tiempo de ejecución. Se verifica con `import-linter` (contrato *forbidden*). |
| M2 | Una pieza de la v1 se **mueve** (no se copia ni se envuelve) a su carpeta objetivo y se adapta allí a las reglas de la arquitectura. |
| M3 | Mientras conviven, la v1 puede usar lo ya movido (`app/` → `feid_quality`), nunca al revés. Así la v1 sigue funcionando y no hay dos copias. |
| M4 | Los datos se migran con scripts de una sola vez (`tools/migration/`) que leen el esquema viejo y escriben el nuevo; esos scripts también se borran al final. |
| M6 | **Reutilizar por defecto.** No se rehace nada que la v1 ya resuelva bien. Cada pieza se trata según su veredicto en `gap-matrix.md`: KEEP → se mueve tal cual; ENCAPSULATE/REFACTOR → se mueve y se ajusta a su contrato; REDESIGN → se conserva su lógica útil y se rehace solo lo que el modelo objetivo cambia. Reescribir desde cero exige justificación. |
| M5 | **Prueba de retiro**: una ejecución de las pruebas de `feid_quality` sin la carpeta `app/` presente. Si pasa, la v1 se puede borrar. |

## Justificación
El código nuevo nace limpio y sin deudas hacia la v1; la funcionalidad existente se aprovecha moviéndola, no reescribiéndola; el retiro final es verificable en todo momento.

## Riesgos
- Mover una pieza obliga a ajustar las importaciones de la v1 que la usaban (M3). *Mitigación:* se mueve por contexto completo y se corren las pruebas de la v1 en cada paso.
- Piezas de la v1 muy mezcladas (`core.py`, páginas grandes) no se pueden mover tal cual. *Mitigación:* se extrae solo la lógica que corresponde al destino; el resto se reescribe según el modelo objetivo.
