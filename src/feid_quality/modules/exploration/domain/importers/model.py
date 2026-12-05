"""What an imported collection becomes (WB-10, Q-024), whatever it came from: requests with their folder, body by
kind and authentication (the AuthSpec of shared_kernel), the collection's variables, the environments the file
declares, the secrets to create and what could not be translated. No credential value is ever kept: a sensitive
value becomes a reference to a secret the person creates (its value stays in the original file)."""
from __future__ import annotations

import dataclasses
import re
import unicodedata

MAX_ITEMS = 2000

# what an API client writes that is a credential, by the name of its variable
_SECRET_NAME = re.compile(r'(token|secret|password|passwd|pwd|api[_-]?key|apikey|credential|private|cookie|session)',
                          re.I)
_VARIABLE = re.compile(r'\{\{\s*([^{}]+?)\s*\}\}')
# Postman's dynamic variables that the bench has too (the rest are reported)
DYNAMIC = {'$guid': 'uuid', '$randomUUID': 'uuid', '$timestamp': 'now_epoch', '$isoTimestamp': 'now_iso'}


@dataclasses.dataclass
class Row:
    key: str
    value: str = ''
    on: bool = True
    description: str = ''

    def as_draft(self) -> dict:
        return {'on': self.on, 'key': self.key, 'value': self.value, 'description': self.description}


@dataclasses.dataclass
class ImportedRequest:
    title: str
    method: str
    url: str                                   # as written: a full URL, or one that starts with {{variable}}
    folder: str = ''                           # 'Usuarios / Admin'
    headers: list[Row] = dataclasses.field(default_factory=list)
    query: list[Row] = dataclasses.field(default_factory=list)
    path_params: dict = dataclasses.field(default_factory=dict)
    body_mode: str = 'json'
    body: object = None                        # json/text/xml: text · form/multipart: [Row] · graphql: {query, variables}
    auth: dict = dataclasses.field(default_factory=lambda: {'type': 'inherit'})
    description: str = ''
    assertions: list = dataclasses.field(default_factory=list)     # the bench's rules (exporting: as tests)
    variables: dict = dataclasses.field(default_factory=dict)      # the request's own (exporting)
    files: dict = dataclasses.field(default_factory=dict)          # multipart part name -> file name (exporting)


@dataclasses.dataclass
class ImportedEnvironment:
    name: str
    variables: dict = dataclasses.field(default_factory=dict)
    secret: set = dataclasses.field(default_factory=set)      # names of its variables that hold a credential


@dataclasses.dataclass
class ImportedCollection:
    format: str                                # 'Postman', 'Bruno', 'Insomnia', 'HAR'
    title: str
    requests: list[ImportedRequest] = dataclasses.field(default_factory=list)
    variables: dict = dataclasses.field(default_factory=dict)
    secret: set = dataclasses.field(default_factory=set)      # names of the collection's variables that are credentials
    environments: list[ImportedEnvironment] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)
    secrets_needed: dict = dataclasses.field(default_factory=dict)   # name -> where its value is in the original
    description: str = ''                                            # its documentation, in Markdown (WB-18)
    folder_docs: dict = dataclasses.field(default_factory=dict)      # folder path -> its documentation

    def warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)

    def credential(self, value: str, *fallback: str) -> str:
        """The NAME of the secret that holds a credential written in the file: a {{variable}} becomes a secret of
        its own name (and that variable is never imported); a literal value, one named after what it authenticates.
        The value itself stays in the original file."""
        variable = only_variable(value or '')
        if variable:
            self.secret.add(variable)
            name = secret_name(variable)
            self.secrets_needed.setdefault(name, f'el valor de {{{{{variable}}}}} en el archivo original')
            return name
        name = secret_name(self.title, *fallback)
        if (value or '').strip():
            self.secrets_needed.setdefault(name, f'{" ".join(fallback)} de «{self.title}» en el archivo original')
        return name


class ImportError_(ValueError):
    """The file is not one of the formats, or is broken: said in words a person understands."""


def is_secret_name(name: str) -> bool:
    return bool(_SECRET_NAME.search(name or ''))


def secret_name(*parts: str) -> str:
    """A name for the credential store: UPPER_SNAKE, from the variable or what it authenticates."""
    text = unicodedata.normalize('NFKD', '_'.join(p for p in parts if p)).encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Za-z0-9]+', '_', text).strip('_').upper()[:64] or 'SECRETO'


def variables_in(text) -> list[str]:
    return [m.strip() for m in _VARIABLE.findall(text if isinstance(text, str) else '')]


def only_variable(text: str) -> str | None:
    """The variable when the text is exactly one {{variable}}."""
    match = re.fullmatch(r'\s*\{\{\s*([^{}]+?)\s*\}\}\s*', text or '')
    return match.group(1).strip() if match else None


def normalize_variables(text, collection: ImportedCollection):
    """{{$guid}} and friends as the bench writes them; any other dynamic one is reported and left as is."""
    if not isinstance(text, str) or '{{' not in text:
        return text

    def one(match):
        name = match.group(1).strip()
        if name.startswith('$'):
            if name in DYNAMIC:
                return '{{' + DYNAMIC[name] + '}}'
            collection.warn(f'La variable dinámica {{{{{name}}}}} no existe en el banco: queda como está')
        return '{{' + name + '}}'
    return _VARIABLE.sub(one, text)
