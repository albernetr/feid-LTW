"""The configuration a team needs the same and cannot go to git (CR-25): its AI models with their keys and the Azure SQL
connection with its password, in one file sealed with a phrase. Handing out secrets is always a person's decision."""
from __future__ import annotations

import base64
import binascii

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.platform.secrets import envelope
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import DomainError, InvalidValue, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .models import ModelFields

FORMAT = 'ltw.team-config/2'
MIN_PHRASE = 8
MAX_FILE = 1_000_000
FILENAME = 'ltw-config-equipo.json'


class _Phrase(BaseModel):
    model_config = ConfigDict(extra='forbid')
    phrase: str = Field(..., max_length=255, repr=False, description='Cifra el archivo; va por otro canal')


class ExportInput(_Phrase):
    models: bool = True
    storage: bool = Field(True, description='La conexión a Azure SQL')


class FileOutput(BaseModel):
    filename: str
    content_base64: str


def _models(ctx: CapabilityContext) -> list[dict]:
    return [{'model_id': m.id, 'name': m.name, 'provider': m.connector.provider, **{k: v for k, v in m.endpoint().items()
                                                                                    if k != 'base_url'},
             'endpoint': m.connector.endpoint, 'allow_cloud': m.authorized, 'secret_ref': m.connector.secret_ref,
             'secret_value': governance.read_secret(m.connector.secret_ref) if m.needs_key else None}
            for m in governance.models(ctx.connection)]


def _export(ctx: CapabilityContext, data: ExportInput) -> FileOutput:
    if not data.models and not data.storage:
        raise InvalidValue('Elige al menos una sección para exportar (modelos de IA o base de datos)')
    if len(data.phrase.strip()) < MIN_PHRASE:
        raise InvalidValue(f'La frase de cifrado debe tener al menos {MIN_PHRASE} caracteres')
    payload: dict = {}
    if data.storage:
        payload['storage'] = governance.storage_config(governance.read_secret).azure_sql_connection()
        if payload['storage'] is None:
            raise PreconditionFailed('Todavía no hay una conexión de Azure SQL con su contraseña para exportar')
    if data.models:
        payload['models'] = _models(ctx)
        if not payload['models']:
            raise PreconditionFailed('Todavía no hay modelos de IA registrados para exportar')
    return FileOutput(filename=FILENAME, content_base64=base64.b64encode(
        envelope.seal(payload, data.phrase.strip(), format=FORMAT)).decode('ascii'))


class ImportInput(_Phrase):
    content_base64: str = Field(..., max_length=MAX_FILE * 4 // 3 + 4, repr=False)


class SkippedModel(BaseModel):
    name: str
    reason: str


class ImportOutput(BaseModel):
    storage: bool = Field(description='Se guardó la conexión a Azure SQL (sin activarla)')
    models: list[str] = Field(description='Los modelos que quedaron registrados')
    unauthorized: list[str] = Field(description='De esos, los de la nube que llegan sin autorizar')
    skipped: list[SkippedModel]


def _import(ctx: CapabilityContext, data: ImportInput) -> ImportOutput:
    """Nothing starts being used because of it: a model is chosen, and a service authorized, by whoever imports."""
    try:
        payload = envelope.unseal(base64.b64decode(data.content_base64, validate=True), data.phrase.strip(), format=FORMAT,
                                  unrecognized='El archivo no es una configuración de equipo reconocible.')
    except binascii.Error:
        raise InvalidValue('El contenido del archivo no es base64')
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    storage, models = payload.get('storage'), payload.get('models') or []
    if storage and not _complete(storage) or not isinstance(models, list):
        raise InvalidValue('El archivo está incompleto')
    out = ImportOutput(storage=False, models=[], unauthorized=[], skipped=[])
    for raw in models:
        _import_model(ctx, raw, out)
    if storage:
        _import_storage(ctx, storage)
        out.storage = True
    return out


def _complete(storage) -> bool:
    return isinstance(storage, dict) and isinstance(storage.get('port', 1433), int) and \
        all(isinstance(storage.get(k), str) and storage[k] for k in ('server', 'database', 'user', 'password'))


def _import_model(ctx: CapabilityContext, raw, out: ImportOutput) -> None:
    name = str(raw.get('name') if isinstance(raw, dict) else raw)[:80]
    try:
        fields = ModelFields.model_validate(raw)
        here = governance.find_model(ctx.connection, fields.model_id)
        fields.allow_cloud = bool(here and here.authorized and here.connector.endpoint == fields.endpoint)
        kept = here.connector.secret_ref if here else None
        if fields.secret_value and fields.secret_ref and fields.secret_ref not in (kept, governance.own_model_secret(fields.model_id or '')) \
                and governance.read_secret(fields.secret_ref) not in (None, '', fields.secret_value):
            fields.secret_ref = None      # that name is another secret here: the key goes to the model's own
        saved = governance.save_model(ctx.connection, model_id=fields.model_id, by=ctx.actor.id, at=utc_now(), **fields.fields())
        if fields.secret_value:
            governance.store_secret(ctx.connection, saved.connector.secret_ref, fields.secret_value, by=ctx.actor.id, at=utc_now())
    except DomainError as exc:
        out.skipped.append(SkippedModel(name=name, reason=exc.message))
        return
    except ValueError:
        out.skipped.append(SkippedModel(name=name, reason='datos inválidos'))
        return
    out.models.append(saved.name)
    if not saved.is_local and not saved.authorized:
        out.unauthorized.append(saved.name)


def _import_storage(ctx: CapabilityContext, raw: dict) -> None:
    def keep(name: str, value: str) -> None:
        governance.store_secret(ctx.connection, name, value, by=ctx.actor.id, at=utc_now())
    governance.storage_config(governance.read_secret, keep).set_azure_sql(
        raw['server'], raw['database'], raw['user'], raw['password'], port=raw.get('port', 1433), activate=False)


CAPABILITIES = [
    Capability('governance.team_config.export', 'La configuración del equipo (modelos de IA con su clave, conexión a Azure SQL) en '
               'un archivo cifrado con una frase.', EffectClass.APPROVE, ExportInput, FileOutput, _export),
    Capability('governance.team_config.import', 'Guarda la configuración de un archivo del equipo; no pone nada en uso.',
               EffectClass.APPROVE, ImportInput, ImportOutput, _import),
]
