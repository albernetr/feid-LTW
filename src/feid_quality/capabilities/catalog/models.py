"""The AI models of the installation (CR-25): registering them, choosing the one in use, trying one and whether the one in
use can be used now. A key goes to the operating system's credential store and no capability returns it."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import ApprovalRequired, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability

CONNECTOR = 'CONNECTOR'


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class StatusOutput(BaseModel):
    ready: bool
    local: bool | None
    problem: str | None
    summary: str


def _status(ctx: CapabilityContext, data: _Input) -> StatusOutput:
    return StatusOutput(**governance.model_status(ctx.connection))


class ModelOut(BaseModel):
    id: str
    name: str
    provider: str
    provider_label: str
    endpoint: str
    protocol: str
    model: str
    auth: str
    timeout: float
    secret_ref: str = Field(description='El NOMBRE de su clave, nunca su valor')
    secret_present: bool = Field(description='La clave existe en el almacén del sistema o como variable de entorno')
    is_local: bool
    allow_cloud: bool = Field(description='La instalación deja salir datos hacia él')
    active: bool = Field(description='Es el que está en uso')
    problem: str | None = Field(description='Por qué no se puede usar ahora')


def _out(ctx: CapabilityContext, m: governance.Model) -> ModelOut:
    present = bool(governance.read_secret(m.connector.secret_ref))
    return ModelOut(id=m.id, name=m.name, provider=m.connector.provider,
                    provider_label=governance.MODEL_PRESETS.get(m.connector.provider, {}).get('label', m.connector.provider),
                    endpoint=m.connector.endpoint, protocol=m.protocol, model=m.model, auth=m.auth, timeout=m.timeout,
                    secret_ref=m.connector.secret_ref, secret_present=present, is_local=m.is_local,
                    allow_cloud=m.authorized, active=m.id == governance.active_model_id(ctx.connection),
                    problem=m.problem(present))


class ListOutput(BaseModel):
    models: list[ModelOut] = Field(description='Por nombre')


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    return ListOutput(models=[_out(ctx, m) for m in governance.models(ctx.connection)])


class ModelRef(_Input):
    model_id: str = Field(..., max_length=36)


class ModelOutput(BaseModel):
    model: ModelOut


def _get(ctx: CapabilityContext, data: ModelRef) -> ModelOutput:
    return ModelOutput(model=_out(ctx, governance.get_model(ctx.connection, data.model_id)))


class OptionsOutput(BaseModel):
    providers: dict[str, dict] = Field(description='{proveedor: {label, protocol, base_url, model, auth}}')
    protocols: dict[str, str]
    auth_styles: dict[str, str]


def _options(ctx: CapabilityContext, data: _Input) -> OptionsOutput:
    return OptionsOutput(providers=governance.MODEL_PRESETS, protocols=governance.MODEL_PROTOCOLS,
                         auth_styles=governance.MODEL_AUTH_STYLES)


class ModelFields(_Input):
    model_id: str | None = Field(None, max_length=36, description='El que se cambia, o el id de uno nuevo')
    name: str = Field(..., max_length=250)
    provider: str = Field('custom', max_length=64)
    endpoint: str = Field(..., max_length=500, description='La URL base')
    protocol: str = 'openai'
    model: str = Field(..., max_length=250, description='El modelo, o el nombre del despliegue')
    auth: str = Field('none', description='none, bearer, api-key o x-api-key')
    timeout: float = Field(120, description='Segundos')
    allow_cloud: bool = Field(False, description='Deja salir datos fuera de esta máquina hacia él')
    secret_ref: str | None = Field(None, max_length=64, description='Otro nombre para su clave (p. ej. una variable de entorno)')
    secret_value: str | None = Field(None, repr=False, description='Para guardarla ahora: va al almacén de credenciales '
                                                                   'del sistema, nunca a la base')

    def fields(self) -> dict:
        return self.model_dump(exclude={'model_id', 'secret_value'})


def _save(ctx: CapabilityContext, data: ModelFields) -> ModelOutput:
    saved = governance.save_model(ctx.connection, model_id=data.model_id, by=ctx.actor.id, at=utc_now(), **data.fields())
    if not saved.is_local and saved.authorized and not ctx.actor.is_human:
        raise ApprovalRequired('Dejar salir datos hacia un servicio externo lo decide una persona')
    if data.secret_value:
        governance.store_secret(ctx.connection, saved.connector.secret_ref, data.secret_value, by=ctx.actor.id, at=utc_now())
    if governance.find_model(ctx.connection, governance.active_model_id(ctx.connection)) is None:
        # none in use (the first one, or the one in use was deleted): this one is, choosing among several is a person's
        governance.use_model(ctx.connection, saved.id, by=ctx.actor.id, at=utc_now())
    ctx.touch(CONNECTOR, saved.id)
    return ModelOutput(model=_out(ctx, saved))


class DeleteOutput(BaseModel):
    id: str
    name: str


def _delete(ctx: CapabilityContext, data: ModelRef) -> DeleteOutput:
    gone = governance.delete_model(ctx.connection, data.model_id, by=ctx.actor.id, at=utc_now())
    ctx.touch(CONNECTOR, gone.id)
    return DeleteOutput(id=gone.id, name=gone.name)


def _activate(ctx: CapabilityContext, data: ModelRef) -> StatusOutput:
    governance.use_model(ctx.connection, data.model_id, by=ctx.actor.id, at=utc_now())
    ctx.touch(CONNECTOR, data.model_id)
    return StatusOutput(**governance.model_status(ctx.connection))


class TestOutput(BaseModel):
    summary: str
    reply: str


def _test(ctx: CapabilityContext, data: ModelFields) -> TestOutput:
    try:
        model, reply = governance.ping_model(ctx.connection, model_id=data.model_id, key=data.secret_value, by=ctx.actor.id,
                                             at=utc_now(), **data.fields())
    except governance.ModelUnavailable as exc:
        raise PreconditionFailed(str(exc)) from exc
    return TestOutput(summary=model.summary, reply=reply[:80])


CAPABILITIES = [
    Capability('governance.models.list', 'Los modelos de IA registrados, cuál está en uso y si se pueden usar.',
               EffectClass.READ, _Input, ListOutput, _list),
    Capability('governance.models.get', 'Un modelo de IA registrado.', EffectClass.READ, ModelRef, ModelOutput, _get),
    Capability('governance.models.options', 'Los proveedores conocidos con sus datos de conexión, los protocolos y las formas '
               'de autenticarse.', EffectClass.READ, _Input, OptionsOutput, _options),
    Capability('governance.models.status', 'Si el modelo de IA en uso se puede usar ahora y, si no, por qué.',
               EffectClass.READ, _Input, StatusOutput, _status),
    Capability('governance.models.save', 'Registra un modelo de IA o lo cambia, con su clave si se indica.',
               EffectClass.WRITE, ModelFields, ModelOutput, _save),
    Capability('governance.models.activate', 'Pone en uso un modelo de IA registrado.', EffectClass.WRITE, ModelRef,
               StatusOutput, _activate),
    Capability('governance.models.test', 'Prueba que un modelo conteste, guardado o no; no le envía nada del workspace.',
               EffectClass.EXECUTE, ModelFields, TestOutput, _test),
    Capability('governance.models.delete', 'Elimina un modelo de IA y su propia clave. Irreversible.',
               EffectClass.DESTRUCTIVE, ModelRef, DeleteOutput, _delete),
]
