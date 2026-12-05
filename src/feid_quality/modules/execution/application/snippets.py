"""A request of the bench as code (WB-12): curl, Python, JavaScript, C#, Java, PowerShell and Go. The request is the
one the bench would send — path parameters applied, the {{variables}} it knows replaced (environment < collection <
request), its authentication as headers or query — and a secret is never written: each language reads it from an
environment variable of the same name. What a language cannot do with its standard library is said in a comment."""
from __future__ import annotations

import dataclasses
import json
import re
from urllib.parse import quote

from ..domain.urls import apply_path_parameters

_VARIABLE = re.compile(r'\{\{\s*([^{}:]+?)\s*\}\}')
_SECRET = re.compile(r'\{\{\s*secret:([^{}]+?)\s*\}\}')
LANGUAGES = {'curl': 'curl', 'python': 'Python (requests)', 'javascript': 'JavaScript (fetch)',
             'csharp': 'C# (HttpClient)', 'java': 'Java (java.net.http)', 'powershell': 'PowerShell', 'go': 'Go'}
HIGHLIGHT = {'curl': 'bash', 'python': 'python', 'javascript': 'javascript', 'csharp': 'csharp', 'java': 'java',
             'powershell': 'powershell', 'go': 'go'}


# A value is a list of segments: ('t', text) | ('e', NAME: an environment variable) | ('basic', (user, password))
@dataclasses.dataclass
class Snippet:
    method: str
    url: list
    headers: list = dataclasses.field(default_factory=list)         # [(name, value)]
    body_kind: str = 'none'                                          # none | raw | form | multipart
    body: list = dataclasses.field(default_factory=list)            # raw: a value
    fields: list = dataclasses.field(default_factory=list)          # form: [(name, value)] · multipart: [(name, value|None, filename|None)]
    follow: bool = False
    verify: bool = True
    timeout: float = 20
    notes: list = dataclasses.field(default_factory=list)
    env: set = dataclasses.field(default_factory=set)


def _substitute(text: str, values: dict) -> str:
    """The {{variables}} it knows, replaced (twice: a value may name another); the rest stay as written."""
    for _ in range(2):
        text = _VARIABLE.sub(lambda m: str(values[m.group(1).strip()]) if m.group(1).strip() in values else m.group(0),
                             text)
    return text


def _value(text, values: dict, env: set) -> list:
    text = _substitute('' if text is None else str(text), values)
    out, position = [], 0
    for match in _SECRET.finditer(text):
        if match.start() > position:
            out.append(('t', text[position:match.start()]))
        out.append(('e', match.group(1).strip()))
        env.add(match.group(1).strip())
        position = match.end()
    if position < len(text):
        out.append(('t', text[position:]))
    return out or [('t', '')]


def _env(name: str, env: set) -> list:
    env.add(name)
    return [('e', name)]


def prepare(technical: dict, base_url: str, auth: dict, values: dict) -> Snippet:
    """`auth`: the one that goes (its own, or its environment's); `values`: the variables known for it."""
    env: set = set()
    path = apply_path_parameters(_substitute(technical.get('path') or '/', values),
                                 {k: _substitute(str(v), values) for k, v in (technical.get('path_params') or {}).items()},
                                 strict=False)
    url = _value(base_url.rstrip('/') + path, values, env)
    query = list((technical.get('query') or {}).items())
    headers = [(k, _value(v, values, env)) for k, v in (technical.get('headers') or {}).items()]
    snippet = Snippet(method=technical.get('method') or 'GET', url=url, headers=headers,
                      follow=bool(technical.get('follow_redirects')), verify=technical.get('verify_tls') is not False,
                      timeout=technical.get('timeout') or 20, env=env)
    kind = (auth or {}).get('type') or 'none'
    secret = (auth or {}).get('secret') or (auth or {}).get('env_var') or ''
    if kind == 'bearer':
        headers.append(('Authorization', [('t', 'Bearer ')] + _env(secret or 'TOKEN', env)))
    elif kind == 'api_key':
        if auth.get('in') == 'query':
            query.append((auth.get('header') or 'api_key', '{{secret:' + (secret or 'API_KEY') + '}}'))
        else:
            headers.append((auth.get('header') or 'X-API-Key', _env(secret or 'API_KEY', env)))
    elif kind == 'basic':
        headers.append(('Authorization', [('basic', (_value(auth.get('username'), values, env),
                                                     _env(secret or 'PASSWORD', env)))]))
    elif kind == 'oauth2':
        headers.append(('Authorization', [('t', 'Bearer ')] + _env('OAUTH2_TOKEN', env)))
        snippet.notes.append(f'OAuth 2.0 ({auth.get("grant") or "client_credentials"}): obtén el token en '
                             f'{_substitute(auth.get("token_url") or "", values)} y déjalo en la variable de entorno '
                             'OAUTH2_TOKEN.')
    if query:     # the query, encoded; a secret goes as it is read
        joined = []
        for i, (key, raw) in enumerate(query):
            joined.append(('t', ('&' if i or '?' in path else '?') + quote(str(key), safe='') + '='))
            for kind_, text in _value(raw, values, env):
                joined.append((kind_, quote(text, safe='') if kind_ == 't' else text))
        snippet.url = url + joined
    _body(snippet, technical, values, env)
    return snippet


def _has(headers: list, name: str) -> bool:
    return any(k.lower() == name.lower() for k, _ in headers)


def _body(snippet: Snippet, technical: dict, values: dict, env: set) -> None:
    mode, body = technical.get('body_mode') or 'json', technical.get('body')
    types = {'json': 'application/json', 'graphql': 'application/json', 'text': 'text/plain', 'xml': 'application/xml'}
    if body is None or mode == 'none':
        return
    if mode in ('json', 'graphql'):
        snippet.body_kind = 'raw'
        snippet.body = _value(json.dumps(body, indent=2, ensure_ascii=False), values, env)
    elif mode in ('text', 'xml'):
        snippet.body_kind, snippet.body = 'raw', _value(body, values, env)
    elif mode == 'form':
        snippet.body_kind = 'form'
        snippet.fields = [(k, _value(v, values, env)) for k, v in body.items()]
        if not _has(snippet.headers, 'Content-Type'):
            snippet.headers.append(('Content-Type', [('t', 'application/x-www-form-urlencoded')]))
        return
    elif mode == 'multipart':
        snippet.body_kind = 'multipart'
        snippet.fields = [(p['name'], None, p.get('filename') or p['name']) if p.get('attachment_id')
                          else (p['name'], _value(p.get('value', ''), values, env), None) for p in body]
        if any(f[2] for f in snippet.fields):
            snippet.notes.append('Los archivos se leen de la carpeta donde corre el código, por su nombre.')
        return
    if mode in types and not _has(snippet.headers, 'Content-Type'):
        snippet.headers.append(('Content-Type', [('t', types[mode])]))


# --------------------------------------------------------------------------- the languages

def _literal(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def merged(value: list) -> list:
    """Adjacent texts as one: one literal, not several joined."""
    out = []
    for kind, item in value:
        if kind == 't' and out and out[-1][0] == 't':
            out[-1] = ('t', out[-1][1] + item)
        elif kind != 't' or item:
            out.append((kind, item))
    return out


def _concat(value: list, env, basic, literal=_literal, plus=' + ') -> str:
    parts = []
    for kind, item in merged(value):
        if kind == 't':
            if item:
                parts.append(literal(item))
        elif kind == 'e':
            parts.append(env(item))
        else:
            parts.append(basic(_concat(item[0], env, basic, literal, plus), _concat(item[1], env, basic, literal, plus)))
    return plus.join(parts) or literal('')


def _comments(snippet: Snippet, mark: str) -> list[str]:
    lines = [f'{mark} {note}' for note in snippet.notes]
    if snippet.env:
        lines.append(f'{mark} Secretos: define las variables de entorno {", ".join(sorted(snippet.env))} (nunca en el código).')
    return lines


def _curl(s: Snippet) -> str:
    def quote_(text: str) -> str:
        return "'" + text.replace("'", "'\\''") + "'"

    def word(value: list) -> str:
        out = ''
        for kind, item in merged(value):
            out += quote_(item) if kind == 't' else f'"${item}"' if kind == 'e' else ''
        return out or "''"
    lines = [f'curl -X {s.method} {word(s.url)}']
    for name, value in s.headers:
        if value and value[0][0] == 'basic':
            user, password = value[0][1]
            lines.append(f'  -u {word(user + [("t", ":")] + password)}')
        else:
            lines.append(f'  -H {word([("t", name + ": ")] + value)}')
    if s.body_kind == 'raw':
        lines.append(f'  --data-raw {word(s.body)}')
    elif s.body_kind == 'form':
        lines += [f'  --data-urlencode {word([("t", k + "=")] + v)}' for k, v in s.fields]
    elif s.body_kind == 'multipart':
        lines += [f'  -F {quote_(k + "=@" + f)}' if f else f'  -F {word([("t", k + "=")] + v)}' for k, v, f in s.fields]
    if s.follow:
        lines.append('  -L')
    if not s.verify:
        lines.append('  -k')
    lines.append(f'  --max-time {s.timeout:g}')
    return '\n'.join(_comments(s, '#') + [' \\\n'.join(lines)])


def _python(s: Snippet) -> str:
    env = lambda n: f'os.environ[{_literal(n)}]'                                         # noqa: E731
    basic = lambda u, p: f'"Basic " + base64.b64encode(({u} + ":" + {p}).encode()).decode()'   # noqa: E731
    c = lambda v: _concat(v, env, basic)                                                  # noqa: E731
    imports = ['import requests'] + (['import os'] if s.env else []) + \
        (['import base64'] if any(v and v[0][0] == 'basic' for _, v in s.headers) else [])
    lines = [*sorted(imports), '', *_comments(s, '#')]
    lines.append(f'url = {c(s.url)}')
    lines.append('headers = {' + ', '.join(f'{_literal(k)}: {c(v)}' for k, v in s.headers) + '}')
    extra = []
    if s.body_kind == 'raw':
        lines.append(f'data = {c(s.body)}')
        extra.append('data=data.encode("utf-8")')
    elif s.body_kind == 'form':
        lines.append('data = {' + ', '.join(f'{_literal(k)}: {c(v)}' for k, v in s.fields) + '}')
        extra.append('data=data')
    elif s.body_kind == 'multipart':
        parts = [f'({_literal(k)}, ({_literal(f)}, open({_literal(f)}, "rb")))' if f else f'({_literal(k)}, (None, {c(v)}))'
                 for k, v, f in s.fields]
        lines.append('files = [' + ', '.join(parts) + ']')
        extra.append('files=files')
    extra += [f'allow_redirects={s.follow}', f'timeout={s.timeout:g}'] + ([] if s.verify else ['verify=False'])
    lines.append(f'response = requests.request({_literal(s.method)}, url, headers=headers, {", ".join(extra)})')
    lines.append('print(response.status_code, response.text)')
    return '\n'.join(lines)


def _javascript(s: Snippet) -> str:
    env = lambda n: f'process.env.{n}' if re.fullmatch(r'[A-Za-z_]\w*', n) else f'process.env[{_literal(n)}]'   # noqa: E731
    basic = lambda u, p: f'"Basic " + Buffer.from({u} + ":" + {p}).toString("base64")'   # noqa: E731
    c = lambda v: _concat(v, env, basic)                                                    # noqa: E731
    lines = ['// Node.js 18+ (fetch incluido)', *_comments(s, '//')]
    options = [f'method: {_literal(s.method)}',
               'headers: {' + ', '.join(f'{_literal(k)}: {c(v)}' for k, v in s.headers) + '}']
    if s.body_kind == 'raw':
        options.append(f'body: {c(s.body)}')
    elif s.body_kind == 'form':
        lines.append('const body = new URLSearchParams({' + ', '.join(f'{_literal(k)}: {c(v)}' for k, v in s.fields) + '});')
        options.append('body')
    elif s.body_kind == 'multipart':
        lines.append('const fs = require("fs");')
        lines.append('const body = new FormData();')
        for k, v, f in s.fields:
            lines.append(f'body.append({_literal(k)}, new Blob([fs.readFileSync({_literal(f)})]), {_literal(f)});' if f
                         else f'body.append({_literal(k)}, {c(v)});')
        options.append('body')
    options += [f'redirect: {_literal("follow" if s.follow else "manual")}',
                f'signal: AbortSignal.timeout({int(s.timeout * 1000)})']
    if not s.verify:
        lines.append('// TLS sin verificar: en Node, ejecuta con NODE_TLS_REJECT_UNAUTHORIZED=0 (solo para pruebas)')
    lines.append(f'const response = await fetch({c(s.url)}, {{\n  ' + ',\n  '.join(options) + '\n});')
    lines.append('console.log(response.status, await response.text());')
    return '\n'.join(lines)


def _csharp(s: Snippet) -> str:
    env = lambda n: f'Environment.GetEnvironmentVariable({_literal(n)})'               # noqa: E731
    basic = lambda u, p: f'"Basic " + Convert.ToBase64String(Encoding.UTF8.GetBytes({u} + ":" + {p}))'   # noqa: E731
    c = lambda v: _concat(v, env, basic)                                                  # noqa: E731
    lines = ['using System.Net.Http;', 'using System.Text;', '', *_comments(s, '//')]
    handler = [f'AllowAutoRedirect = {str(s.follow).lower()}']
    if not s.verify:
        handler.append('ServerCertificateCustomValidationCallback = (_, _, _, _) => true')
    lines.append('var handler = new HttpClientHandler { ' + ', '.join(handler) + ' };')
    lines.append(f'using var client = new HttpClient(handler) {{ Timeout = TimeSpan.FromSeconds({s.timeout:g}) }};')
    lines.append(f'var request = new HttpRequestMessage(new HttpMethod({_literal(s.method)}), {c(s.url)});')
    content_type = next((c(v) for k, v in s.headers if k.lower() == 'content-type'), None)
    for name, value in s.headers:
        if name.lower() != 'content-type':
            lines.append(f'request.Headers.TryAddWithoutValidation({_literal(name)}, {c(value)});')
    if s.body_kind == 'raw':
        lines.append(f'request.Content = new StringContent({c(s.body)}, Encoding.UTF8);')
        if content_type:
            lines.append(f'request.Content.Headers.ContentType = System.Net.Http.Headers.MediaTypeHeaderValue.Parse({content_type});')
    elif s.body_kind == 'form':
        pairs = ', '.join(f'new KeyValuePair<string, string>({_literal(k)}, {c(v)})' for k, v in s.fields)
        lines.append(f'request.Content = new FormUrlEncodedContent(new[] {{ {pairs} }});')
    elif s.body_kind == 'multipart':
        lines.append('var form = new MultipartFormDataContent();')
        for k, v, f in s.fields:
            lines.append(f'form.Add(new ByteArrayContent(File.ReadAllBytes({_literal(f)})), {_literal(k)}, {_literal(f)});' if f
                         else f'form.Add(new StringContent({c(v)}), {_literal(k)});')
        lines.append('request.Content = form;')
    lines.append('var response = await client.SendAsync(request);')
    lines.append('Console.WriteLine($"{(int)response.StatusCode} {await response.Content.ReadAsStringAsync()}");')
    return '\n'.join(lines)


def _java(s: Snippet) -> str:
    env = lambda n: f'System.getenv({_literal(n)})'                                       # noqa: E731
    basic = lambda u, p: (f'"Basic " + Base64.getEncoder().encodeToString(({u} + ":" + {p})'
                          '.getBytes(StandardCharsets.UTF_8))')
    c = lambda v: _concat(v, env, basic)                                                  # noqa: E731
    lines = ['import java.net.URI;', 'import java.net.http.*;', 'import java.nio.charset.StandardCharsets;',
             'import java.time.Duration;', 'import java.util.Base64;', '', *_comments(s, '//')]
    if not s.verify:
        lines.append('// TLS sin verificar: java.net.http necesita un SSLContext que confíe en todo (no incluido aquí).')
    if s.body_kind == 'multipart':
        lines.append('// multipart/form-data: java.net.http no tiene un constructor estándar; usa una librería '
                     '(p. ej. Apache HttpClient MultipartEntityBuilder).')
    lines.append('HttpClient client = HttpClient.newBuilder()')
    lines.append(f'    .followRedirects(HttpClient.Redirect.{"NORMAL" if s.follow else "NEVER"})')
    lines.append(f'    .connectTimeout(Duration.ofSeconds({int(s.timeout)}))')
    lines.append('    .build();')
    if s.body_kind == 'raw':
        publisher = f'HttpRequest.BodyPublishers.ofString({c(s.body)})'
    elif s.body_kind == 'form':
        joined = ' + "&" + '.join(f'"{k}=" + java.net.URLEncoder.encode({c(v)}, StandardCharsets.UTF_8)' for k, v in s.fields)
        publisher = f'HttpRequest.BodyPublishers.ofString({joined})'
    else:
        publisher = 'HttpRequest.BodyPublishers.noBody()'
    lines.append(f'HttpRequest request = HttpRequest.newBuilder(URI.create({c(s.url)}))')
    lines.append(f'    .timeout(Duration.ofSeconds({int(s.timeout)}))')
    for name, value in s.headers:
        lines.append(f'    .header({_literal(name)}, {c(value)})')
    lines.append(f'    .method({_literal(s.method)}, {publisher})')
    lines.append('    .build();')
    lines.append('HttpResponse<String> response = client.send(request, HttpResponse.BodyHandlers.ofString());')
    lines.append('System.out.println(response.statusCode() + " " + response.body());')
    return '\n'.join(lines)


def _powershell(s: Snippet) -> str:
    literal = lambda t: "'" + t.replace("'", "''") + "'"                                  # noqa: E731
    env = lambda n: f'$env:{n}' if re.fullmatch(r'[A-Za-z_]\w*', n) else f'${{env:{n}}}'   # noqa: E731
    basic = lambda u, p: f"('Basic ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes({u} + ':' + {p})))"   # noqa: E731
    c = lambda v: _concat(v, env, basic, literal)                                          # noqa: E731
    group = lambda v: c(v) if len(v) == 1 else f'({c(v)})'                                  # noqa: E731
    lines = ['# PowerShell 7+', *_comments(s, '#')]
    lines.append('$headers = @{' + '; '.join(f'{literal(k)} = {group(v)}' for k, v in s.headers
                                             if k.lower() != 'content-type') + '}')
    args = [f'-Method {s.method}', f'-Uri {group(s.url)}', '-Headers $headers', f'-TimeoutSec {int(s.timeout)}',
            '-SkipHttpErrorCheck']
    content_type = next((group(v) for k, v in s.headers if k.lower() == 'content-type'), None)
    if content_type and s.body_kind != 'multipart':
        args.append(f'-ContentType {content_type}')
    if s.body_kind == 'raw':
        lines.append(f'$body = {c(s.body)}')
        args.append('-Body $body')
    elif s.body_kind == 'form':
        lines.append('$body = @{' + '; '.join(f'{literal(k)} = {group(v)}' for k, v in s.fields) + '}')
        args.append('-Body $body')
    elif s.body_kind == 'multipart':
        lines.append('$form = @{' + '; '.join(f'{literal(k)} = Get-Item {literal(f)}' if f else f'{literal(k)} = {group(v)}'
                                              for k, v, f in s.fields) + '}')
        args.append('-Form $form')
    if not s.follow:
        args.append('-MaximumRedirection 0')
    if not s.verify:
        args.append('-SkipCertificateCheck')
    lines.append('$response = Invoke-WebRequest ' + ' `\n  '.join(args))
    lines.append('"$($response.StatusCode) $($response.Content)"')
    return '\n'.join(lines)


def _go(s: Snippet) -> str:
    env = lambda n: f'os.Getenv({_literal(n)})'                                            # noqa: E731
    basic = lambda u, p: f'"Basic " + base64.StdEncoding.EncodeToString([]byte({u} + ":" + {p}))'   # noqa: E731
    c = lambda v: _concat(v, env, basic)                                                    # noqa: E731
    uses_basic = any(v and v[0][0] == 'basic' for _, v in s.headers)
    imports = ['"fmt"', '"io"', '"net/http"', '"strings"', '"time"'] + (['"os"'] if s.env else []) + \
        (['"encoding/base64"'] if uses_basic else []) + (['"crypto/tls"'] if not s.verify else []) + \
        (['"net/url"'] if s.body_kind == 'form' else [])
    lines = ['package main', '', 'import (', *[f'\t{i}' for i in sorted(imports)], ')', '', 'func main() {',
             *[f'\t{line}' for line in _comments(s, '//')]]
    if s.body_kind == 'multipart':
        lines.append('\t// multipart/form-data: arma el cuerpo con mime/multipart (no incluido aquí).')
    if s.body_kind == 'raw':
        lines.append(f'\tbody := strings.NewReader({c(s.body)})')
    elif s.body_kind == 'form':
        lines.append('\tform := url.Values{}')
        lines += [f'\tform.Set({_literal(k)}, {c(v)})' for k, v in s.fields]
        lines.append('\tbody := strings.NewReader(form.Encode())')
    else:
        lines.append('\tvar body io.Reader')
    lines.append(f'\treq, _ := http.NewRequest({_literal(s.method)}, {c(s.url)}, body)')
    lines += [f'\treq.Header.Set({_literal(k)}, {c(v)})' for k, v in s.headers]
    client = [f'Timeout: {int(s.timeout)} * time.Second']
    if not s.verify:
        client.append('Transport: &http.Transport{TLSClientConfig: &tls.Config{InsecureSkipVerify: true}}')
    if not s.follow:
        client.append('CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }')
    lines.append('\tclient := &http.Client{' + ', '.join(client) + '}')
    lines += ['\tresp, err := client.Do(req)', '\tif err != nil {', '\t\tpanic(err)', '\t}', '\tdefer resp.Body.Close()',
              '\tdata, _ := io.ReadAll(resp.Body)', '\tfmt.Println(resp.StatusCode, string(data))', '}']
    if 'io' not in ''.join(lines[lines.index('func main() {'):]).replace('"io"', ''):
        pass
    return '\n'.join(lines)


_RENDER = {'curl': _curl, 'python': _python, 'javascript': _javascript, 'csharp': _csharp, 'java': _java,
           'powershell': _powershell, 'go': _go}


def render(snippet: Snippet, language: str) -> str:
    if language not in _RENDER:
        raise ValueError(f'Lenguaje no admitido: {language}')
    return _RENDER[language](snippet)
