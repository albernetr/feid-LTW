"""A Playwright Codegen script (Python) as browser-test steps: it is NEVER executed, only parsed with `ast`; a
whitelisted subset of calls becomes declarative steps and everything else is reported as unsupported."""
import ast
from urllib.parse import urlparse

LOCATORS = {'get_by_label': 'label', 'get_by_text': 'text', 'get_by_test_id': 'testid',
            'get_by_placeholder': 'placeholder', 'get_by_role': 'role'}
ACTIONS = {'click': 'click', 'fill': 'fill', 'press': 'press', 'check': 'check', 'uncheck': 'uncheck',
           'select_option': 'select_option', 'dblclick': None, 'hover': None}
EXPECTS = {'to_be_visible': 'assert_visible', 'to_contain_text': 'assert_text', 'to_have_text': 'assert_text',
           'to_have_value': 'assert_value', 'to_be_hidden': 'assert_not_visible'}


def _literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return _MISSING


_MISSING = object()


def _locator(node):
    """page.get_by_xxx(...) [.first | .nth(n)] -> locator spec, or None."""
    if isinstance(node, ast.Attribute) and node.attr == 'first':
        spec = _locator(node.value)
        return dict(spec, first=True) if spec and 'nth' not in spec else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'nth' and len(node.args) == 1:
        index = _literal(node.args[0])
        spec = _locator(node.func.value)
        return dict(spec, nth=index) if spec and isinstance(index, int) and not isinstance(index, bool) and 'first' not in spec else None
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return None
    kind = LOCATORS.get(node.func.attr)
    if kind is None or not isinstance(node.func.value, ast.Name) or node.func.value.id != 'page':
        return None
    if not node.args:
        return None
    value = _literal(node.args[0])
    if not isinstance(value, str):
        return None
    spec = {'by': kind}
    if kind == 'role':
        spec['role'] = value
        for keyword in node.keywords:
            if keyword.arg == 'name':
                name = _literal(keyword.value)
                if not isinstance(name, str):
                    return None
                spec['name'] = name
            elif keyword.arg == 'exact':
                if _literal(keyword.value) is True:
                    spec['exact'] = True
            else:
                return None
    else:
        spec['value'] = value
        for keyword in node.keywords:
            if keyword.arg != 'exact':
                return None
            if _literal(keyword.value) is True:
                spec['exact'] = True
    return spec


def steps_from_codegen(script: str) -> dict:
    """{'steps': [...], 'unsupported': [{'line', 'code', 'reason'}]}. Raises ValueError when it is not Python."""
    try:
        tree = ast.parse(script)
    except SyntaxError as exc:
        raise ValueError(f'El script no es Python válido: {exc.msg} (línea {exc.lineno})')
    steps, unsupported = [], []
    lines = script.splitlines()

    def report(node, reason):
        line = getattr(node, 'lineno', 0)
        unsupported.append({'line': line, 'code': lines[line - 1].strip() if 0 < line <= len(lines) else '', 'reason': reason})

    for node in ast.walk(tree):
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        func = call.func
        if not isinstance(func, ast.Attribute):
            # expect(...).to_x() is also an Attribute; bare calls (print, etc.) are ignored
            continue
        # page.goto("url")
        if isinstance(func.value, ast.Name) and func.value.id == 'page':
            if func.attr == 'goto':
                url = _literal(call.args[0]) if call.args else _MISSING
                if not isinstance(url, str) or urlparse(url).scheme not in ('http', 'https', ''):
                    report(node, 'URL no literal o con esquema no permitido')
                else:
                    steps.append({'action': 'navigate', 'url': url, '_line': node.lineno})
            elif func.attr in ('wait_for_timeout', 'wait_for_load_state', 'set_default_timeout', 'close', 'pause'):
                pass
            elif func.attr in LOCATORS:
                pass
            else:
                report(node, f'page.{func.attr}() no está soportado')
            continue
        # expect(page.get_by_xxx(...)).to_be_visible()
        if func.attr in EXPECTS and isinstance(func.value, ast.Call) and isinstance(func.value.func, ast.Name) and func.value.func.id == 'expect':
            target = func.value.args[0] if func.value.args else None
            spec = _locator(target) if target is not None else None
            if spec is None:
                report(node, 'expect() sobre un locator no soportado')
                continue
            step = {'action': EXPECTS[func.attr], 'locator': spec, '_line': node.lineno}
            if EXPECTS[func.attr] in ('assert_text', 'assert_value'):
                expected = _literal(call.args[0]) if call.args else _MISSING
                if not isinstance(expected, str):
                    report(node, 'texto esperado no literal (regex u otro)')
                    continue
                step['expected'] = expected
            steps.append(step)
            continue
        # page.get_by_xxx(...).click() / .fill("v")
        if func.attr in ACTIONS:
            action = ACTIONS[func.attr]
            if action is None:
                report(node, f'{func.attr}() no está soportado')
                continue
            spec = _locator(func.value)
            if spec is None:
                report(node, 'locator no soportado (solo label/text/role/testid/placeholder directos)')
                continue
            step = {'action': action, 'locator': spec, '_line': node.lineno}
            if action in ('fill', 'press', 'select_option'):
                value = _literal(call.args[0]) if call.args else _MISSING
                if not isinstance(value, str):
                    report(node, 'valor no literal')
                    continue
                step['value'] = value
            steps.append(step)
            continue
        housekeeping = isinstance(func.value, ast.Name) and func.value.id in ('browser', 'context', 'playwright') and func.attr in ('close', 'launch')
        if not housekeeping:
            report(node, f'llamada {func.attr}() no reconocida; se ignora y no se ejecuta')
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = getattr(node, 'module', None) or ', '.join(a.name for a in node.names)
            if not module.split('.')[0] in ('playwright', 're'):
                report(node, f'import «{module}» no permitido; no se ejecuta código importado')
    steps.sort(key=lambda s: s['_line'])
    for step in steps:
        step.pop('_line')
    unsupported.sort(key=lambda u: u['line'])
    return {'steps': steps, 'unsupported': unsupported}
