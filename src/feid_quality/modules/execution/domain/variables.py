"""`{{name}}` and `{{secret:NAME}}` placeholders, and keeping secret values out of anything that is stored."""
from __future__ import annotations

import re
from collections.abc import Callable

__all__ = ['VAR_RE', 'SENSITIVE_HEADERS', 'substitute', 'find_unresolved', 'is_dynamic', 'scrub', 'redact_headers']

VAR_RE = re.compile(r'\{\{\s*((?:random|draw):[^{}]*?|[\w.:-]+)\s*\}\}')   # a dataset or a column may have spaces
SENSITIVE_HEADERS = ('authorization', 'cookie', 'set-cookie', 'x-api-key', 'proxy-authorization')

SecretResolver = Callable[[str], 'str | None']


def substitute(value, variables: dict, secrets_used: set | None = None, resolve_secret: SecretResolver | None = None):
    """Replaces {{name}} and {{secret:NAME}}; unknown names (and secrets nobody can resolve) are left untouched.
    Every secret value used is added to `secrets_used`, so it can be scrubbed later."""
    def replace(match):
        name = match.group(1)
        if name.startswith('secret:'):
            secret = resolve_secret(name[7:]) if resolve_secret else None
            if secret is None:
                return match.group(0)
            if secrets_used is not None:
                secrets_used.add(secret)
            return secret
        return str(variables[name]) if name in variables else match.group(0)

    if isinstance(value, str):
        return VAR_RE.sub(replace, value)
    if isinstance(value, list):
        return [substitute(x, variables, secrets_used, resolve_secret) for x in value]
    if isinstance(value, dict):
        return {k: substitute(v, variables, secrets_used, resolve_secret) for k, v in value.items()}
    return value


def find_unresolved(*values) -> list[str]:
    """Names of {{variables}} still present after substitution."""
    found = set()

    def walk(value):
        if isinstance(value, str):
            found.update(m.group(1) for m in VAR_RE.finditer(value))
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
    for value in values:
        walk(value)
    return sorted(found)


def is_dynamic(name: str) -> bool:
    """Worked out only when a request uses it: {{seq}}, {{seq:name}}, {{random:set.column}}."""
    return name == 'seq' or name.startswith(('seq:', 'random:'))


def scrub(value, secrets):
    """Removes known secret values from any nested structure before it is stored."""
    secrets = [s for s in secrets if s and len(s) >= 4]
    if not secrets:
        return value
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, '[REDACTED]')
        return value
    if isinstance(value, list):
        return [scrub(x, secrets) for x in value]
    if isinstance(value, dict):
        return {k: scrub(v, secrets) for k, v in value.items()}
    return value


def redact_headers(headers) -> dict:
    return {k: ('[REDACTED]' if k.lower() in SENSITIVE_HEADERS else v) for k, v in headers.items()}
