"""What the AI model is asked to write an ltw.spec/1 from (CR-3): a description of what to test, a digest of a
component's contract and the environments that already exist; when the spec it answers does not validate, the
errors go back to it for one repair. Nothing it writes is saved until a person imports it."""
from __future__ import annotations

from feid_quality.shared_kernel.model_text import clip

from ..domain.assertions import ASSERTION_TYPES

GENERATE_SYSTEM = f'''Eres un ingeniero de QA. Conviertes una descripción (y, si se da, un resumen de contrato OpenAPI) en una especificación JSON de pruebas de API con formato "ltw.spec/1".
Responde SOLO con un objeto JSON válido, sin texto antes ni después. Estructura:
{{"format": "ltw.spec/1", "name": "...", "environments": [{{"name": "...", "base_url": "http://..."}}],
 "cases": [{{"name": "...", "method": "GET|POST|PUT|PATCH|DELETE", "path": "/ruta", "environment": "...", "headers": {{}}, "query": {{}}, "body": {{}},
   "assertions": [{{"type": "status", "expected": 200}}, {{"type": "json_exists", "path": "$.id"}}], "extract": [{{"name": "id", "source": "json", "path": "$.id"}}], "tags": []}}],
 "suites": [{{"name": "...", "steps": [{{"case": "nombre de un caso", "alias": "paso1", "enrich": [{{"action": "set", "target": "headers", "path": "Authorization", "source": {{"type": "template", "value": "Bearer {{{{@paso1:$.token}}}}"}}}}]}}]}}]}}
Tipos de aserción válidos: {', '.join(sorted(ASSERTION_TYPES))}.
Reglas: rutas JSON con sintaxis $.a.b[0].c; variables {{{{nombre}}}}; secretos solo por nombre como {{{{secret:NOMBRE}}}}, JAMÁS valores reales de credenciales; cada caso con al menos una aserción de estado y otra sobre el cuerpo cuando haya cuerpo JSON;
los nombres de casos y ambientes son únicos; los pasos de una suite solo pueden enriquecerse con pasos anteriores; no inventes endpoints que no estén en la descripción o el contrato; si usas ambientes ya existentes, repite su nombre sin definirlos de nuevo.'''


def operations_digest(module, limit=60):
    """Compact text of an imported OpenAPI module: enough for the model, small enough for a local one."""
    lines = [f'Contrato «{module["name"]}» {module.get("version", "")}']
    for operation in module.get('operations', [])[:limit]:
        params = ', '.join(f'{p.get("name")}({p.get("in")}{"*" if p.get("required") else ""})' for p in operation.get('parameters', []) if isinstance(p, dict))
        body = ''
        for media in ((operation.get('requestBody') or {}).get('content') or {}).values():
            props = ((media.get('schema') or {}).get('properties') or {}) if isinstance(media, dict) else {}
            body = ' body{' + ', '.join(f'{k}:{(v or {}).get("type", "?")}' for k, v in list(props.items())[:15]) + '}' if props else ''
        codes = ','.join(sorted(str(c) for c in (operation.get('responses') or {})))
        lines.append(f'- {operation["method"]} {operation["path"]} — {operation.get("summary", "")} [{params}]{body} → {codes}')
    if len(module.get('operations', [])) > limit:
        lines.append(f'… y {len(module["operations"]) - limit} operaciones más')
    return '\n'.join(lines)


def messages(description: str, component: dict | None = None, environment_names=()) -> tuple[str, str]:
    """`component`: {name, version, operations} of the contract given as context, if any."""
    parts = [f'Descripción de lo que hay que probar:\n{description.strip()}']
    if component:
        parts.append(operations_digest(component))
    if environment_names:
        parts.append('Ambientes que ya existen (úsalos por nombre): ' + ', '.join(environment_names))
    return GENERATE_SYSTEM, clip('\n\n'.join(parts))


def repair_prompt(user: str, errors: list[dict]) -> str:
    """The same request with the validation errors of the previous answer, to correct them."""
    return clip(user.split('\n\nTu respuesta anterior')[0] + '\n\nTu respuesta anterior tenía estos errores de '
                'validación; devuelve el JSON completo corregido:\n' +
                '\n'.join(f'- {e["path"]}: {e["message"]}' for e in errors[:15]))
