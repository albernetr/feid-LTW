"""The AI models of the installation (CR-25): registering them, which one is in use, whether it may be used, one round
trip to it, and keeping every stored secret out of what is sent. The single place that decides it."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Callable, Protocol

from feid_quality.shared_kernel.errors import Conflict, InvalidValue, NotFound

from ..domain.connectivity import Connector, ConnectorKind, ConnectivityPolicy, PolicyScope
from ..domain.model import Model, own_secret

NOT_CONFIGURED = 'Sin configurar: registra un modelo y elige cuál usar.'
PING = ('Responde únicamente con la palabra OK.', 'ping')     # it carries nothing of the workspace
PING_TOKENS = 16
MIN_REDACTED = 4
ReadSecret = Callable[[str], 'str | None']


class ModelClient(Protocol):
    def is_local(self, base_url: str) -> bool: ...

    def complete(self, endpoint: dict, key: str | None, system: str, user: str, *, max_tokens: int,
                 image_b64: str | None = None, image_media_type: str = 'image/png') -> str: ...


class ModelUnavailable(RuntimeError):
    """The model cannot be used now (none in use, no key, cloud not allowed) or it failed to answer."""


def _policy(repository, connector_id: str) -> ConnectivityPolicy | None:
    return next(iter(repository.policies(connector_id=connector_id, scope=PolicyScope.INSTALLATION)), None)


def _model(repository, connector: Connector) -> Model:
    policy = _policy(repository, connector.id)
    return Model(connector, bool(policy and policy.allowed))


def find(repository, model_id: str | None) -> Model | None:
    found = repository.get(model_id) if model_id else None
    return _model(repository, found) if found is not None and found.kind is ConnectorKind.MODEL else None


def get(repository, model_id: str) -> Model:
    found = find(repository, model_id)
    if found is None:
        raise NotFound('Ese modelo ya no existe; actualiza la lista.', model_id=model_id)
    return found


def listed(repository) -> list[Model]:
    return sorted((_model(repository, c) for c in repository.find(ConnectorKind.MODEL)), key=lambda m: m.name.casefold())


def built(client: ModelClient, *, model_id: str, name: str, provider: str, endpoint: str, protocol: str, model: str, auth: str,
          timeout: float, allow_cloud: bool, secret_ref: str | None, by: str, at: dt.datetime) -> Model:
    """A model as it would be registered."""
    if not (name or '').strip():
        raise InvalidValue('Indica un nombre para identificar este modelo (p. ej. «Foundry — GPT-6-Astra»)')
    connector = Connector(
        id=model_id, kind=ConnectorKind.MODEL, provider=(provider or '').strip() or 'custom', name=name,
        is_local=client.is_local((endpoint or '').strip()), endpoint=endpoint, secret_ref=(secret_ref or '').strip() or own_secret(model_id),
        settings={'protocol': protocol, 'model': model, 'auth': auth, 'timeout': float(timeout)}, created_by=by,
        created_at=at, updated_by=by, updated_at=at).checked()
    return Model(connector, bool(allow_cloud))


def save(repository, client: ModelClient, *, model_id: str | None, by: str, at: dt.datetime, **fields) -> Model:
    """Registers it, or changes it. Its name tells it apart from the others."""
    current = find(repository, model_id)
    model = built(client, model_id=model_id or str(uuid.uuid4()), by=by, at=at, **fields)
    if current is None and repository.get(model.id) is not None:
        raise InvalidValue('Ese identificador ya es de otro conector')
    if any(m.id != model.id and m.name.casefold() == model.name.casefold() for m in listed(repository)):
        raise Conflict(f'Ya hay un modelo registrado llamado «{model.name}»')
    if current is None:
        repository.add(model.connector)
    else:
        model = Model(dataclasses.replace(model.connector, created_by=current.connector.created_by,
                                          created_at=current.connector.created_at), model.authorized)
        repository.update(model.connector)
    policy = _policy(repository, model.id) or ConnectivityPolicy(
        id=str(uuid.uuid4()), connector_id=model.id, scope=PolicyScope.INSTALLATION, allowed=model.authorized)
    repository.save_policy(dataclasses.replace(policy, allowed=model.authorized, updated_by=by, updated_at=at))
    return model


def delete(repository, model_id: str) -> Model:
    found = get(repository, model_id)
    repository.delete(found.id)
    return found


# --------------------------------------------------------------------------- using one

def status(model: Model | None, read_secret: ReadSecret) -> dict:
    """{ready, local, problem, summary} of the one in use."""
    if model is None:
        return {'ready': False, 'local': None, 'problem': NOT_CONFIGURED, 'summary': 'Asistente sin configurar'}
    problem = model.problem(bool(_key(model, read_secret)))
    return {'ready': problem is None, 'local': model.is_local, 'problem': problem, 'summary': model.summary}


def _key(model: Model, read_secret: ReadSecret) -> str | None:
    return read_secret(model.connector.secret_ref) if model.needs_key else None


def ask(model: Model | None, client: ModelClient, read_secret: ReadSecret, system: str, user: str, *, max_tokens: int,
        image_b64: str | None = None, image_media_type: str = 'image/png') -> str:
    state = status(model, read_secret)
    if not state['ready']:
        raise ModelUnavailable(state['problem'])
    return client.complete(model.endpoint(), _key(model, read_secret), system, user, max_tokens=max_tokens,
                           image_b64=image_b64, image_media_type=image_media_type)


def ping(model: Model, saved: Model | None, client: ModelClient, read_secret: ReadSecret, key: str | None) -> str:
    """Whether it answers, also before letting data out towards it. A stored key only goes where it is stored for:
    anywhere else, the key has to be given."""
    if model.needs_key and not key:
        kept = saved is not None and (saved.connector.endpoint, saved.connector.secret_ref) == (
            model.connector.endpoint, model.connector.secret_ref)
        key = _key(model, read_secret) if kept else None
        if not key:
            raise ModelUnavailable('Falta la clave de acceso.' if kept or saved is None else
                                   'Cambió a dónde va: escribe la clave para probarla.')
    return client.complete(model.endpoint(), key if model.needs_key else None, *PING, max_tokens=PING_TOKENS)


def redact(text: str, secret_names, read_secret: ReadSecret) -> str:
    """Every stored secret value (and the models' keys) replaced before the text leaves this machine."""
    for name in dict.fromkeys(secret_names):
        value = read_secret(name)
        if value and len(value) >= MIN_REDACTED:
            text = text.replace(value, '«secreto»')
    return text
