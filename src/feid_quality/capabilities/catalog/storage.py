"""Base de datos (CR-26): where the installation keeps its data —a file of its own or an Azure SQL database the team
shares—, bringing one to the other, and the team's folder for evidence. Choosing it is always a person's decision and
takes effect on the next start."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.platform.files import evidence_folder
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.platform.persistence.storage_config import (
    AZURE_SQL, AZURE_SQL_SECRET_NAME, DEFAULT_PORT, SQLITE, AzureSqlConnection)
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from . import portable
from .history import TEAM_FOLDER_SETTING

Backend = Literal['sqlite', 'azure_sql']
FIXED = 'Lo fija la variable de entorno LTW_BACKEND: cambia esa variable y reinicia'


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- which one

class ConnectionOut(BaseModel):
    server: str
    database: str
    user: str
    port: int
    from_environment: bool = Field(description='La dan las variables LTW_AZURE_SQL_*')
    problem: str | None = Field(description='Por qué no se puede usar, si no se puede')


class StorageOutput(BaseModel):
    backend: Backend = Field(description='El elegido')
    running: Backend = Field(description='Aquel sobre el que corre ahora; si es otro, falta reiniciar')
    fixed_by_environment: bool
    azure_sql: ConnectionOut | None = Field(description='La conexión guardada, se use o no')


def _state(ctx: CapabilityContext, data: _Input) -> StorageOutput:
    config = governance.storage().config
    found = config.connection()
    return StorageOutput(
        backend=config.active_backend(), running=_running(ctx), fixed_by_environment=config.fixed_by_environment,
        azure_sql=found and ConnectionOut(server=found.server, database=found.database, user=found.user, port=found.port,
                                          from_environment=config.connection_from_environment, problem=config.missing()))


def _running(ctx: CapabilityContext) -> str:
    return SQLITE if ctx.connection.dialect.name == 'sqlite' else AZURE_SQL


class ConnectionInput(_Input):
    server: str = Field(..., max_length=255)
    database: str = Field(..., max_length=128)
    user: str = Field(..., max_length=128)
    port: int = Field(DEFAULT_PORT, ge=1, le=65535)
    secret_value: str | None = Field(None, max_length=255, repr=False,
                                     description='La contraseña; vacía, la guardada (si no cambió a dónde va)')


class TestInput(_Input):
    connection: ConnectionInput | None = Field(None, description='Sin ella, la guardada')


class DoneOutput(BaseModel):
    done: bool = True


def _given(data: ConnectionInput) -> AzureSqlConnection:
    given = AzureSqlConnection(server=data.server.strip(), database=data.database.strip(), user=data.user.strip(),
                               port=data.port, password=data.secret_value or None)
    labels = {'server': 'Servidor', 'database': 'Base de datos', 'user': 'Usuario', 'password': 'Contraseña'}
    if not given.password:
        saved = governance.storage().config.connection()
        if given.same_place(saved):
            given = saved
    missing = [label for name, label in labels.items() if not getattr(given, name)]
    if missing:
        raise InvalidValue('Completa: ' + ', '.join(missing))
    return given


def _saved() -> AzureSqlConnection:
    config = governance.storage().config
    if config.missing():
        raise PreconditionFailed(config.missing())
    return config.connection()


def _test(ctx: CapabilityContext, data: TestInput) -> DoneOutput:
    governance.storage().test(_given(data.connection) if data.connection else _saved())
    return DoneOutput()


class SaveInput(ConnectionInput):
    activate: bool = Field(False, description='Además, usarla desde el próximo arranque')


def keep_connection(ctx: CapabilityContext, connection: AzureSqlConnection) -> None:
    governance.store_secret(ctx.connection, AZURE_SQL_SECRET_NAME, connection.password, by=ctx.actor.id, at=utc_now())
    governance.storage().config.save_connection(connection)


def _save(ctx: CapabilityContext, data: SaveInput) -> StorageOutput:
    """Nothing is kept of a connection that does not work."""
    storage, connection = governance.storage(), _given(data)
    if storage.config.connection_from_environment:
        raise PreconditionFailed('La conexión la dan las variables de entorno LTW_AZURE_SQL_*: cámbiala ahí')
    if data.activate and storage.config.fixed_by_environment:
        raise PreconditionFailed(FIXED)
    storage.test(connection)
    if data.activate:
        storage.prepare(connection, only_empty=True)
    keep_connection(ctx, connection)
    if data.activate:
        storage.config.set_active(AZURE_SQL)
    return _state(ctx, _Input())


class BackendInput(_Input):
    backend: Backend


def _activate(ctx: CapabilityContext, data: BackendInput) -> StorageOutput:
    storage = governance.storage()
    if storage.config.fixed_by_environment:
        raise PreconditionFailed(FIXED)
    if data.backend == AZURE_SQL:
        storage.prepare(_saved(), only_empty=True)
    storage.config.set_active(data.backend)
    return _state(ctx, _Input())


class PrepareOutput(BaseModel):
    changed: bool = Field(description='False: ya estaba como la necesita esta versión')


def _prepare(ctx: CapabilityContext, data: _Input) -> PrepareOutput:
    return PrepareOutput(changed=governance.storage().prepare(_saved(), only_empty=False))


# --------------------------------------------------------------------------- bringing one to the other

class SyncInput(_Input):
    source: Backend = Field(description='De dónde salen los datos; van a la otra')
    strategy: Literal['merge', 'replace'] = Field('merge', description=(
        'merge: agrega lo que no está y deja lo que sí; replace: además cambia lo que está por lo del origen'))
    history: bool = Field(False, description='Con las ejecuciones, sin lo que se envió ni lo que se recibió')


def _sync(preview: bool):
    """The same package of Importar / Exportar, from one to the other: all or nothing, and the preview is the import
    itself, undone."""
    here = portable.preview if preview else portable.bring_in

    def run(ctx: CapabilityContext, data: SyncInput) -> portable.ImportOutput:
        running = _running(ctx)
        with governance.storage().other(AZURE_SQL if running == SQLITE else SQLITE) as other:
            if data.source == running:
                package = portable.export(ctx, portable.ExportInput(scope='workspace', history=data.history))
                return portable.ImportOutput.model_validate(other(
                    'portable.preview' if preview else 'portable.import',
                    {'content_base64': package.content_base64, 'strategy': data.strategy}, actor=ctx.actor))
            package = other('portable.export', {'scope': 'workspace', 'history': data.history}, actor=ctx.actor)
        return here(ctx, portable.ImportInput(content_base64=package['content_base64'], strategy=data.strategy))
    return run


# --------------------------------------------------------------------------- the team's folder for evidence

class FolderOutput(BaseModel):
    path: str | None


class FolderInput(_Input):
    path: str = Field(..., max_length=1000)


def _folder(ctx: CapabilityContext, data: _Input) -> FolderOutput:
    setting = governance.get_setting(ctx.connection, TEAM_FOLDER_SETTING)
    return FolderOutput(path=(setting.attributes.get('value') if setting else None) or None)


def _set_folder(ctx: CapabilityContext, data: FolderInput) -> FolderOutput:
    try:
        path = str(evidence_folder.usable(data.path))
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    governance.put_setting(ctx.connection, TEAM_FOLDER_SETTING, path, by=ctx.actor.id, at=utc_now())
    return FolderOutput(path=path)


CAPABILITIES = [
    Capability('governance.storage.get', 'Dónde guarda sus datos la instalación y la conexión a Azure SQL, sin contraseña.',
               EffectClass.READ, _Input, StorageOutput, _state),
    Capability('governance.storage.test', 'Comprueba que se puede entrar a la base de Azure SQL, sin tocar nada.',
               EffectClass.EXECUTE, TestInput, DoneOutput, _test),
    Capability('governance.storage.save', 'Guarda la conexión a Azure SQL, si funciona, y opcionalmente la pone en uso desde el '
               'próximo arranque (una base vacía queda preparada).', EffectClass.APPROVE, SaveInput, StorageOutput, _save),
    Capability('governance.storage.activate', 'Cambia la base que se usa desde el próximo arranque.', EffectClass.APPROVE,
               BackendInput, StorageOutput, _activate),
    Capability('governance.storage.prepare', 'Deja la base de Azure SQL como la necesita esta versión (la crea o la actualiza, '
               'para todo el equipo).', EffectClass.APPROVE, _Input, PrepareOutput, _prepare),
    Capability('governance.storage.sync_preview', 'Lo que haría llevar los datos de una base a la otra, sin cambiar nada.',
               EffectClass.READ, SyncInput, portable.ImportOutput, _sync(True)),
    Capability('governance.storage.sync', 'Lleva los datos de una base a la otra: todo o nada. No cambia cuál se usa.',
               EffectClass.APPROVE, SyncInput, portable.ImportOutput, _sync(False), events=(portable.IMPORTED,)),
    Capability('governance.evidence_folder.get', 'La carpeta donde el equipo guarda la evidencia.', EffectClass.READ, _Input,
               FolderOutput, _folder),
    Capability('governance.evidence_folder.set', 'Elige la carpeta donde el equipo guarda la evidencia.', EffectClass.APPROVE,
               FolderInput, FolderOutput, _set_folder),
]
