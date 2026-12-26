"""`Model` (CR-25): an AI model the installation can talk to. It is a connector (P12) of kind MODEL: how to reach it, how it
is spoken to and the NAME of its key. A local one needs no authorization; an external one is used only while the
installation lets data out towards it."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.errors import InvalidValue

from .connectivity import BASE_URL, SECRET_NAME, Connector, ConnectorKind

PROTOCOLS = ('openai', 'anthropic')
NO_AUTH = 'none'
AUTH_STYLES = (NO_AUTH, 'bearer', 'api-key', 'x-api-key')
MIN_TIMEOUT, MAX_TIMEOUT = 5, 600


def own_secret(model_id: str) -> str:
    """The secret that keeps a model's key when it is not given another."""
    return f'LTW_LLM_PROFILE_{model_id}'


@dataclasses.dataclass(frozen=True)
class Model:
    connector: Connector
    authorized: bool               # the installation lets data out towards it (a local one needs no authorization)

    def __post_init__(self) -> None:
        c = self.connector
        if c.kind is not ConnectorKind.MODEL:
            raise InvalidValue('Ese conector no es un modelo de IA')
        if self.protocol not in PROTOCOLS or self.auth not in AUTH_STYLES:
            raise InvalidValue('Protocolo o tipo de autenticación no reconocido')
        if not BASE_URL.fullmatch(c.endpoint or ''):
            raise InvalidValue('La URL debe empezar por http:// o https://, sin usuario ni parámetros')
        if not self.model:
            raise InvalidValue('Indica el modelo (o el nombre del despliegue)')
        if not MIN_TIMEOUT <= self.timeout <= MAX_TIMEOUT:
            raise InvalidValue(f'El tiempo de espera debe estar entre {MIN_TIMEOUT} y {MAX_TIMEOUT} segundos')
        if not SECRET_NAME.fullmatch(c.secret_ref or ''):
            raise InvalidValue('Nombre de secreto inválido (letras, números, . _ -; hasta 64)')

    @property
    def id(self) -> str:
        return self.connector.id

    @property
    def name(self) -> str:
        return self.connector.name

    @property
    def is_local(self) -> bool:
        return self.connector.is_local

    @property
    def protocol(self) -> str:
        return self.connector.settings.get('protocol') or ''

    @property
    def model(self) -> str:
        return self.connector.settings.get('model') or ''

    @property
    def auth(self) -> str:
        return self.connector.settings.get('auth') or NO_AUTH

    @property
    def timeout(self) -> float:
        return float(self.connector.settings.get('timeout') or 0)

    @property
    def needs_key(self) -> bool:
        return self.auth != NO_AUTH

    @property
    def summary(self) -> str:
        return f'{self.model} · {"modelo local" if self.is_local else "servicio en la nube"}'

    def problem(self, has_key: bool) -> str | None:
        """Why it cannot be used now, if it cannot."""
        if self.needs_key and not has_key:
            return f'Falta la clave de acceso: guárdala en el modelo o define la variable de entorno «{self.connector.secret_ref}».'
        if not self.is_local and not self.authorized:
            return 'Este destino no es local: activa «Permitir enviar datos fuera de esta máquina» para usarlo.'
        return None

    def endpoint(self) -> dict:
        """How it is reached and spoken to."""
        return {'protocol': self.protocol, 'base_url': self.connector.endpoint, 'model': self.model, 'auth': self.auth,
                'timeout': self.timeout}
