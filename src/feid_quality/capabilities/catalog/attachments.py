"""The files a multipart request sends (WB-5b) and the limits of the installation for them: how big a file may be,
and how much all the files of one request may weigh together. Both have a default and can be changed."""
from __future__ import annotations

import base64
import binascii
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection

from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue

from ..context import CapabilityContext
from ..descriptor import Capability

FILE_SETTING = 'limits.attachment_mb'
REQUEST_SETTING = 'limits.request_mb'
DEFAULT_FILE_MB = 5.0
DEFAULT_REQUEST_MB = 20.0
MAX_MB = 1024.0        # what one request may weigh at most, whatever is configured


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Limits(BaseModel):
    attachment_mb: float = Field(DEFAULT_FILE_MB, ge=0.1, le=MAX_MB, description='Lo que puede pesar un archivo adjunto')
    request_mb: float = Field(DEFAULT_REQUEST_MB, ge=0.1, le=MAX_MB,
                              description='Lo que pueden pesar juntos los archivos y campos de una petición multipart')


class LimitsInput(_Input, Limits):
    @model_validator(mode='after')
    def _fits(self) -> 'LimitsInput':
        if self.request_mb < self.attachment_mb:
            raise ValueError('el límite de la petición no puede ser menor que el de un archivo')
        return self


def limits(connection: Connection) -> Limits:
    """The ones in use: the configured ones or, if none, the defaults."""
    return Limits(attachment_mb=governance.get_setting(connection, FILE_SETTING) or DEFAULT_FILE_MB,
                  request_mb=governance.get_setting(connection, REQUEST_SETTING) or DEFAULT_REQUEST_MB)


def _get(ctx: CapabilityContext, data: _Input) -> Limits:
    return limits(ctx.connection)


def _set(ctx: CapabilityContext, data: LimitsInput) -> Limits:
    at = utc_now()
    for name, value, default in ((FILE_SETTING, data.attachment_mb, DEFAULT_FILE_MB),
                                 (REQUEST_SETTING, data.request_mb, DEFAULT_REQUEST_MB)):
        if value == default:      # the default is not written: a future default reaches whoever never changed it
            governance.forget_setting(ctx.connection, name)
        else:
            governance.put_setting(ctx.connection, name, value, by=ctx.actor.id, at=at)
    return limits(ctx.connection)


# --------------------------------------------------------------------------- one file

class UploadInput(_Input):
    filename: str = Field(..., min_length=1, max_length=255)
    content_type: str = Field('application/octet-stream', max_length=255)
    content_base64: str = Field(..., description='El contenido del archivo en base64')


class AttachmentOutput(BaseModel):
    attachment_id: str
    filename: str
    content_type: str
    size: int


def _upload(ctx: CapabilityContext, data: UploadInput) -> AttachmentOutput:
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidValue('El contenido del archivo no es base64 válido') from exc
    problem = materialization.too_big(len(content), limits(ctx.connection).attachment_mb)
    if problem:
        raise InvalidValue(f'«{data.filename}» {problem} por archivo (Configuraciones → Límites)')
    found = materialization.add_attachment(ctx.connection, materialization.Attachment(
        id=str(uuid.uuid4()), project_id=ctx.project_id, filename=data.filename,
        content_type=data.content_type or 'application/octet-stream', size=len(content), content=content,
        created_by=ctx.actor.id, created_at=utc_now()))
    return AttachmentOutput(**found.reference())


def resolver(connection: Connection):
    """What the HTTP engine asks for each file it sends: {filename, content_type, content} or None."""
    def find(attachment_id: str) -> dict | None:
        found = materialization.get_attachment(connection, attachment_id)
        return {'filename': found.filename, 'content_type': found.content_type, 'content': found.content} \
            if found else None
    return find


CAPABILITIES = [
    Capability('governance.limits.get', 'Lo que pueden pesar un archivo adjunto y una petición multipart.',
               EffectClass.READ, _Input, Limits, _get),
    Capability('governance.limits.set', 'Cambia lo que pueden pesar un archivo adjunto y una petición multipart.',
               EffectClass.APPROVE, LimitsInput, Limits, _set),
    Capability('materialization.attachments.upload', 'Guarda un archivo para enviarlo en una petición multipart; la '
               'prueba guarda solo su referencia.', EffectClass.WRITE, UploadInput, AttachmentOutput, _upload),
]
