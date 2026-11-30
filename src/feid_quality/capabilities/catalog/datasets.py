"""The datasets of a project (CR-19): keep them, read them from a file, and know who uses each one. The rules of a
dataset live in `execution`; who uses it, in `materialization` (a flow draws from it by id; a test names it)."""
from __future__ import annotations

import base64
import binascii
import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability

DATASET = ArtifactType.DATASET.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class DatasetRef(_Input):
    dataset_id: str = Field(..., max_length=36)


class RowModel(_Input):
    id: str | None = Field(None, max_length=36, description='El que ya tenía, si es la misma fila')
    values: dict = Field(description='{columna: valor}')


class DatasetOut(BaseModel):
    id: str
    project_id: str
    name: str
    columns: list[str]
    row_count: int
    tokens: list[str] = Field(description='Cómo toma sus valores una petición')
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


class DatasetOutput(BaseModel):
    dataset: DatasetOut


def _out(d: execution.Dataset) -> DatasetOut:
    return DatasetOut(**{name: getattr(d, name) for name in DatasetOut.model_fields})


def _own(ctx: CapabilityContext, dataset_id: str) -> execution.Dataset:
    return execution.require_dataset(ctx.connection, dataset_id, project_id=ctx.project_id)


# --------------------------------------------------------------------------- reading

class ListOutput(BaseModel):
    datasets: list[DatasetOut] = Field(description='Los más recientes primero, sin sus filas')


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    return ListOutput(datasets=[_out(d) for d in execution.list_datasets(ctx.connection, ctx.project_id)])


class UsageOut(BaseModel):
    dataset_id: str
    flows: list[str] = Field(description='Los flujos que sortean de él')
    tests: list[str] = Field(description='Las pruebas y los flujos que lo nombran con {{random:…}}')


class UsageOutput(BaseModel):
    datasets: list[UsageOut]


def _usage(ctx: CapabilityContext, data: _Input) -> UsageOutput:
    flows = materialization.list_workflows(ctx.connection, ctx.project_id)
    datasets = execution.list_datasets(ctx.connection, ctx.project_id)
    named = {d.id: set() for d in datasets}
    known = {execution.dataset_name_key(d.name): d.id for d in datasets}
    texts = [(t.title, [s.technical for s in t.steps])
             for t in materialization.list_implementations(ctx.connection, ctx.project_id)]
    texts += [(w.title, [s.enrich for s in w.steps]) for w in flows]
    for title, written in texts:
        for name, _column in execution.random_names(written):
            if execution.dataset_name_key(name) in known:
                named[known[execution.dataset_name_key(name)]].add(title)
    return UsageOutput(datasets=[UsageOut(
        dataset_id=d.id, tests=sorted(named[d.id]),
        flows=sorted(w.title for w in flows if any(x.dataset_id == d.id for x in w.draws))) for d in datasets])


class GetOutput(BaseModel):
    dataset: DatasetOut
    rows: list[RowModel]


def _get(ctx: CapabilityContext, data: DatasetRef) -> GetOutput:
    found = _own(ctx, data.dataset_id)
    ctx.touch(DATASET, found.id, found.revision)
    return GetOutput(dataset=_out(found), rows=[RowModel(id=r.id, values=r.values)
                                                for r in execution.dataset_rows(ctx.connection, found.id)])


class SampleOutput(BaseModel):
    number: int = Field(description='Qué fila es, desde 1')
    values: dict


def _sample(ctx: CapabilityContext, data: DatasetRef) -> SampleOutput:
    row = execution.random_dataset_row(ctx.connection, _own(ctx, data.dataset_id))
    return SampleOutput(number=row.position + 1, values=row.values)


class FileInput(_Input):
    filename: str = Field(..., max_length=255)
    content_base64: str


class FileOutput(BaseModel):
    columns: list[str]
    rows: list[dict]
    max_bytes: int = Field(description='El tamaño máximo de un archivo de datos')


def _read_file(ctx: CapabilityContext, data: FileInput) -> FileOutput:
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except binascii.Error as exc:
        raise InvalidValue('El contenido del archivo no está en base64') from exc
    columns, rows = execution.parse_dataset_file(data.filename, content)
    return FileOutput(columns=columns, rows=rows, max_bytes=execution.MAX_DATASET_BYTES)


# --------------------------------------------------------------------------- writing

class CreateInput(_Input):
    id: str | None = Field(None, max_length=36)
    name: str = Field(..., max_length=255)
    columns: list[str]
    rows: list[RowModel]


def _done(ctx: CapabilityContext, found: execution.Dataset) -> DatasetOutput:
    ctx.touch(DATASET, found.id, found.revision)
    return DatasetOutput(dataset=_out(found))


def _create(ctx: CapabilityContext, data: CreateInput) -> DatasetOutput:
    return _done(ctx, execution.create_dataset(
        ctx.connection, project_id=ctx.project_id, dataset_id=data.id, name=data.name, columns=data.columns,
        rows=[r.model_dump() for r in data.rows], by=ctx.actor.id, at=utc_now()))


class UpdateInput(DatasetRef):
    name: str = Field(..., max_length=255)
    columns: list[str]
    rows: list[RowModel]


def _update(ctx: CapabilityContext, data: UpdateInput) -> DatasetOutput:
    return _done(ctx, execution.update_dataset(
        ctx.connection, data.dataset_id, project_id=ctx.project_id, name=data.name, columns=data.columns,
        rows=[r.model_dump() for r in data.rows], by=ctx.actor.id, at=utc_now()))


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: DatasetRef) -> DeleteOutput:
    found = _own(ctx, data.dataset_id)
    flows = [w.title for w in materialization.list_workflows(ctx.connection, ctx.project_id)
             if any(d.dataset_id == found.id for d in w.draws)]
    if flows:
        raise PreconditionFailed('No se puede eliminar: sortean de él los flujos '
                                 + ', '.join(f'«{f}»' for f in sorted(flows)) + '. Quita sus sorteos primero.')
    execution.delete_dataset(ctx.connection, found.id, project_id=ctx.project_id)
    ctx.touch(DATASET, found.id)
    return DeleteOutput(id=found.id)


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('execution.datasets.list', 'Los conjuntos de datos del proyecto, sin sus filas.', EffectClass.READ,
               _Input, ListOutput, _list, **_REF),
    Capability('execution.datasets.usage', 'Qué flujos y pruebas usan cada conjunto de datos del proyecto.',
               EffectClass.READ, _Input, UsageOutput, _usage, **_REF),
    Capability('execution.datasets.get', 'Un conjunto de datos con sus filas.', EffectClass.READ, DatasetRef, GetOutput,
               _get, **_REF),
    Capability('execution.datasets.sample', 'Una fila al azar de un conjunto de datos, como la tomaría una petición.',
               EffectClass.READ, DatasetRef, SampleOutput, _sample, **_REF),
    Capability('execution.datasets.read_file', 'Lee las columnas y filas de un archivo de datos (.txt, .csv, .json) '
               'sin guardarlo.', EffectClass.READ, FileInput, FileOutput, _read_file),
    Capability('execution.datasets.create', 'Crea un conjunto de datos del proyecto (nombre propio en el proyecto, al '
               'menos una columna y una fila).', EffectClass.WRITE, CreateInput, DatasetOutput, _create, **_REF),
    Capability('execution.datasets.update', 'Reemplaza el nombre, las columnas y las filas de un conjunto de datos.',
               EffectClass.WRITE, UpdateInput, DatasetOutput, _update, **_REF),
    Capability('execution.datasets.delete', 'Elimina un conjunto de datos del que ningún flujo sortea. Irreversible.',
               EffectClass.DESTRUCTIVE, DatasetRef, DeleteOutput, _delete, **_REF),
]
