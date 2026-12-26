"""What was observed of an interface against what its contract declares (CR-16). Pure: the operation comes in as the
contract's dict and `schema_of(status)` answers the schema it declares for a response."""
from __future__ import annotations

from .interface_shape import parent_path, path_segment

MAX_ISSUES = 40


def _types(schema: dict) -> set[str]:
    kind = schema.get('type')
    kinds = set(kind if isinstance(kind, list) else [kind] if kind else [])
    if schema.get('nullable'):
        kinds.add('null')
    if 'number' in kinds:
        kinds.add('integer')
    return kinds


def _merged(schema: dict) -> tuple[dict, set[str]]:
    """Properties and required of a schema, folding allOf."""
    props, required = dict(schema.get('properties') or {}), set(schema.get('required') or [])
    for part in schema.get('allOf') or []:
        sub_props, sub_required = _merged(part)
        props.update(sub_props)
        required |= sub_required
    return props, required


def _section_issues(section: dict, schema: dict, label: str) -> list[str]:
    fields, issues = section['fields'], []

    def check(node, path):
        if len(issues) >= MAX_ISSUES or path not in fields:
            return
        if node.get('oneOf') or node.get('anyOf'):
            return                                     # cannot be judged structurally: left alone, not guessed
        allowed, observed = _types(node), set(fields[path]['types'])
        if allowed and not observed <= allowed:
            issues.append(f'{label}: {path} llega como {"/".join(sorted(observed - allowed))} y el contrato dice {"/".join(sorted(allowed))}')
        props, required = _merged(node)
        for key, sub in props.items():
            sub_path = path + path_segment(key)
            if sub_path not in fields:
                if key in required and fields[path]['count'] > 0:
                    issues.append(f'{label}: {sub_path} es requerido por el contrato y nunca se observó')
                continue
            if key in required and fields[sub_path]['count'] < fields[path]['count']:
                issues.append(f'{label}: {sub_path} es requerido por el contrato pero no siempre viene')
            check(sub, sub_path)
        if props or node.get('type') == 'object':
            declared = {path + path_segment(k) for k in props}
            if node.get('additionalProperties') in (None, False):
                for other in fields:
                    if parent_path(other) == path and not other.endswith('[*]') and other not in declared:
                        issues.append(f'{label}: {other} se observa pero el contrato no lo declara')
        if 'items' in node and path + '[*]' in fields:
            check(node['items'], path + '[*]')
    if '$' in fields:
        check(schema, '$')
    return issues[:MAX_ISSUES]


def _request_schema(operation: dict) -> dict | None:
    for media in ((operation.get('requestBody') or {}).get('content') or {}).values():
        if isinstance(media, dict) and isinstance(media.get('schema'), dict):
            return media['schema']
    return None


def compare(doc: dict, operations: list[dict], contract_name: str, schema_of) -> dict:
    """{matched: the contract declares that operation, issues}. `schema_of(operation, status)`."""
    operation = next((o for o in operations if o['method'] == doc['method'] and o['path'] == doc['path_template']), None)
    if operation is None:
        return {'matched': False,
                'issues': [f'El contrato «{contract_name}» no declara {doc["method"]} {doc["path_template"]}']}
    issues, declared = [], {str(k) for k in operation.get('responses', {})}
    for status, section in doc['responses'].items():
        if status not in declared:
            issues.append(f'respuesta {status}: el contrato no declara ese código')
            continue
        schema = schema_of(operation, status)
        if schema is None:
            issues.append(f'respuesta {status}: el contrato no declara un schema')
        else:
            issues += _section_issues(section, schema, f'respuesta {status}')
    body = _request_schema(operation)
    if doc['request']['total'] and body is None:
        issues.append('solicitud: se observa un body pero el contrato no declara schema de petición')
    elif doc['request']['total']:
        issues += _section_issues(doc['request'], body, 'solicitud')
    return {'matched': True, 'issues': issues}
